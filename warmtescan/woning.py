"""Woninggegevens uit open bronnen: PDOK (BAG en luchtfoto) en optioneel de Huischeck van duurzame.tools.

- PDOK Locatieserver: adres -> coördinaten en postcode
- BAG (WFS): pandcontour en bouwjaar; uit de contour volgen de gevelrichtingen
- Luchtfoto (WMS, Beeldmateriaal Nederland): bovenaanzicht voor het voorblad
- Huischeck (optioneel, met sleutel): energielabel, monumentstatus

Alles wordt in het project bewaard; het rapport is daarna zonder internet te maken.
"""

from __future__ import annotations

import io
import json
import math
import re
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

from . import protocol
from .project import Project
from .thermal import font

DIRS = protocol.DIRECTIONS
BAG_SOURCE = "BAG (Kadaster), via PDOK"
LUCHTFOTO_SOURCE = "Luchtfoto: Beeldmateriaal Nederland, via PDOK (CC BY 4.0)"
HUISCHECK_SOURCE = "Huischeck van duurzame.tools (o.a. EP-Online/RVO en Rijksmonumentenregister)"


class WoningError(RuntimeError):
    pass


def _get(url: str, params: dict | None = None, headers: dict | None = None, timeout: float = 15) -> bytes:
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "EC-LV-Warmtescan", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ----------------------------------------------------------------------------- adres
def lookup_address(address: str, place: str) -> dict:
    q = f"{address} {place}".strip()
    data = json.loads(_get(protocol.PDOK_LOCATIE_URL, {"q": q, "fq": "type:adres", "rows": 1, "fl": "*"}))
    docs = (data.get("response") or {}).get("docs") or []
    if not docs:
        raise WoningError(f"adres niet gevonden: {q}")
    d = docs[0]
    m = re.match(r"POINT\(([-\d.]+) ([-\d.]+)\)", d.get("centroide_rd", ""))
    if not m:
        raise WoningError("geen coördinaten bij dit adres")
    return {"weergavenaam": d.get("weergavenaam", q), "x": float(m.group(1)), "y": float(m.group(2)),
            "postcode": d.get("postcode", ""), "huisnummer": d.get("huisnummer", ""),
            "huisletter": d.get("huisletter", "") or "", "toevoeging": d.get("huisnummertoevoeging", "") or ""}


# ----------------------------------------------------------------------------- BAG
def fetch_panden(x: float, y: float, r: float = 35.0) -> list[dict]:
    params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": "bag:pand",
              "outputFormat": "application/json", "srsName": "EPSG:28992", "count": 100,
              "bbox": f"{x - r},{y - r},{x + r},{y + r},urn:ogc:def:crs:EPSG::28992"}
    data = json.loads(_get(protocol.PDOK_BAG_WFS_URL, params))
    out = []
    for f in data.get("features", []):
        g = f.get("geometry") or {}
        rings = []
        if g.get("type") == "Polygon":
            rings = [g["coordinates"][0]]
        elif g.get("type") == "MultiPolygon":
            rings = [p[0] for p in g["coordinates"]]
        props = f.get("properties") or {}
        for ring in rings:
            out.append({"id": props.get("identificatie", ""), "bouwjaar": props.get("bouwjaar"),
                        "status": props.get("status", ""), "ring": [(float(a), float(b)) for a, b, *_ in ring]})
    return out


def _point_in_ring(x, y, ring) -> bool:
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside


def _dist_point_segment(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0 if L == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def facades(own: list, others: list[list], min_len: float = 1.5) -> list[dict]:
    """Buitengevels per windrichting (8 sectoren); gemene muren met buurpanden vallen weg."""
    ring = own[:-1] if own[0] == own[-1] else own
    area = sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
               for i in range(len(ring))) / 2
    per_dir: dict[str, float] = {}
    for i in range(len(ring)):
        (ax, ay), (bx, by) = ring[i], ring[(i + 1) % len(ring)]
        length = math.hypot(bx - ax, by - ay)
        if length < 0.3:
            continue
        mx, my = (ax + bx) / 2, (ay + by) / 2
        shared = False
        for o in others:
            oring = o[:-1] if o[0] == o[-1] else o
            for j in range(len(oring)):
                (cx, cy), (dx_, dy_) = oring[j], oring[(j + 1) % len(oring)]
                if _dist_point_segment(mx, my, cx, cy, dx_, dy_) < 0.6:
                    shared = True
                    break
            if shared:
                break
        if shared:
            continue
        ex, ey = bx - ax, by - ay
        nx, ny = (ey, -ex) if area > 0 else (-ey, ex)       # naar buiten gerichte normaal
        bearing = math.degrees(math.atan2(nx, ny)) % 360     # RD: y = noord (afwijking < 2 graden)
        name = DIRS[int((bearing + 22.5) // 45) % 8]
        per_dir[name] = per_dir.get(name, 0) + length
    return [{"dir": k, "length": round(v, 1)} for k, v in sorted(per_dir.items(), key=lambda kv: DIRS.index(kv[0]))
            if v >= min_len]


# ----------------------------------------------------------------------------- luchtfoto
def fetch_aerial(x: float, y: float, r: float = 30.0, px: int = 900) -> Image.Image:
    params = {"service": "WMS", "version": "1.3.0", "request": "GetMap", "layers": protocol.PDOK_LUCHTFOTO_LAYER,
              "styles": "", "crs": "EPSG:28992", "bbox": f"{x - r},{y - r},{x + r},{y + r}",
              "width": px, "height": px, "format": "image/jpeg"}
    data = _get(protocol.PDOK_LUCHTFOTO_WMS_URL, params, timeout=25)
    try:
        return Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as exc:
        raise WoningError(f"luchtfoto niet bruikbaar: {data[:200]!r}") from exc


def annotate_aerial(img: Image.Image, x: float, y: float, r: float, own: list, fac: list[dict]) -> Image.Image:
    img = img.copy()
    W, H = img.size
    d = ImageDraw.Draw(img)

    def to_px(px_, py_):
        return (px_ - (x - r)) / (2 * r) * W, ((y + r) - py_) / (2 * r) * H

    pts = [to_px(a, b) for a, b in own]
    d.line(pts + [pts[0]], fill=(255, 255, 255), width=7)
    d.line(pts + [pts[0]], fill=(52, 156, 68), width=4)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    f = font(int(W * 0.04), bold=True)
    for fc in fac:
        ang = math.radians({"N": 0, "NO": 45, "O": 90, "ZO": 135, "Z": 180, "ZW": 225, "W": 270, "NW": 315}[fc["dir"]])
        dist = max(max(abs(p[0] - cx) for p in pts), max(abs(p[1] - cy) for p in pts)) + W * 0.06
        tx, ty = cx + math.sin(ang) * dist, cy - math.cos(ang) * dist
        tb = d.textbbox((0, 0), fc["dir"], font=f)
        w_, h_ = tb[2] - tb[0], tb[3] - tb[1]
        d.rounded_rectangle([tx - w_ / 2 - 8, ty - h_ / 2 - 6, tx + w_ / 2 + 8, ty + h_ / 2 + 6], radius=6,
                            fill=(255, 255, 255))
        d.text((tx - w_ / 2 - tb[0], ty - h_ / 2 - tb[1]), fc["dir"], font=f, fill=(31, 42, 48))
    # noordpijl
    nx, ny = W - W * 0.07, H * 0.1
    d.polygon([(nx, ny - H * 0.05), (nx - W * 0.02, ny + H * 0.02), (nx + W * 0.02, ny + H * 0.02)],
              fill=(255, 255, 255), outline=(31, 42, 48))
    fn = font(int(W * 0.035), bold=True)
    d.text((nx - W * 0.012, ny + H * 0.025), "N", font=fn, fill=(255, 255, 255), stroke_width=2,
           stroke_fill=(31, 42, 48))
    return img


# ----------------------------------------------------------------------------- Huischeck
def _find(d, keys):
    """Zoek recursief naar de eerste waarde onder een van de sleutels."""
    if isinstance(d, dict):
        for k, v in d.items():
            if k.lower() in keys and v not in (None, "", [], {}):
                return v
        for v in d.values():
            r = _find(v, keys)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = _find(v, keys)
            if r is not None:
                return r
    return None


def fetch_huischeck(addr: dict, key: str) -> dict:
    params = {"postcode": addr["postcode"], "huisnummer": addr["huisnummer"]}
    tv = (addr.get("huisletter", "") + addr.get("toevoeging", "")).strip()
    if tv:
        params["toevoeging"] = tv
    data = json.loads(_get(protocol.HUISCHECK_URL, params, headers={"Authorization": f"Bearer {key}"}))
    label = _find(data, {"energielabel", "label", "labelklasse", "energieklasse"})
    if isinstance(label, dict):
        label = _find(label, {"label", "klasse", "labelklasse", "energieklasse"})
    return {
        "energielabel": label if isinstance(label, str) else None,
        "label_datum": _find(data, {"peildatum", "registratiedatum", "opnamedatum"}),
        "monument": _find(data, {"monument", "monumentstatus", "rijksmonument", "is_monument"}),
        "beschermd_gezicht": _find(data, {"beschermd_gezicht", "beschermdgezicht", "beschermd_stads_dorpsgezicht"}),
        "bouwlagen": _find(data, {"aantal_bouwlagen", "bouwlagen"}),
        "daktype": _find(data, {"daktype"}),
    }


# ----------------------------------------------------------------------------- alles samen
def fetch_all(prj: Project, huischeck_key: str = "", progress=None) -> list[str]:
    """Vult prj.house; geeft een lijst met meldingen terug (wat wel/niet lukte)."""
    msgs = []
    house = {"sources": []}

    def step(i, msg):
        if progress:
            progress(i, 4, msg)

    step(0, "Adres opzoeken (PDOK)")
    addr = lookup_address(prj.address, prj.place)
    house["adres"] = addr
    step(1, "Pand en bouwjaar ophalen (BAG)")
    try:
        panden = fetch_panden(addr["x"], addr["y"])
        own = next((p for p in panden if _point_in_ring(addr["x"], addr["y"], p["ring"])), None)
        if own is None and panden:
            own = min(panden, key=lambda p: min(math.hypot(a - addr["x"], b - addr["y"]) for a, b in p["ring"]))
        if own:
            others = [p["ring"] for p in panden if p is not own]
            house["bag"] = {"pand_id": own["id"], "bouwjaar": own["bouwjaar"], "status": own["status"],
                            "ring": own["ring"], "gevels": facades(own["ring"], others)}
            house["sources"].append(BAG_SOURCE)
            msgs.append(f"BAG: bouwjaar {own['bouwjaar']}, gevels "
                        + ", ".join(f"{g['dir']} ({g['length']:.0f} m)" for g in house['bag']['gevels']))
        else:
            msgs.append("BAG: geen pand gevonden op dit adres.")
    except Exception as exc:
        msgs.append(f"BAG niet bereikbaar: {exc}")
    step(2, "Luchtfoto ophalen (PDOK)")
    try:
        if house.get("bag"):
            r = 30.0
            img = fetch_aerial(addr["x"], addr["y"], r)
            img = annotate_aerial(img, addr["x"], addr["y"], r, house["bag"]["ring"], house["bag"]["gevels"])
            path = Path(prj.path) / "luchtfoto.jpg"
            img.save(path, quality=88)
            house["luchtfoto"] = path.name
            house["sources"].append(LUCHTFOTO_SOURCE)
            msgs.append("Luchtfoto opgehaald.")
    except Exception as exc:
        msgs.append(f"Luchtfoto niet bereikbaar: {exc}")
    step(3, "Huischeck (duurzame.tools)")
    if prj.use_huischeck:
        if not huischeck_key:
            msgs.append("Huischeck: geen sleutel ingesteld (Instellingen).")
        else:
            try:
                house["huischeck"] = fetch_huischeck(addr, huischeck_key)
                house["sources"].append(HUISCHECK_SOURCE)
                hc = house["huischeck"]
                msgs.append(f"Huischeck: label {hc.get('energielabel') or 'onbekend'}, "
                            f"monument {hc.get('monument') if hc.get('monument') is not None else 'onbekend'}")
            except Exception as exc:
                msgs.append(f"Huischeck niet bereikbaar: {exc}")
    prj.house = house
    step(4, "Klaar")
    return msgs


def era_note(bouwjaar) -> str:
    """Korte context bij het bouwjaar (indicatief, voor de coach)."""
    try:
        j = int(bouwjaar)
    except (TypeError, ValueError):
        return ""
    if j < 1920:
        return "Woningen uit deze tijd hebben vaak massieve muren zonder spouw."
    if j < 1975:
        return "Woningen uit deze tijd hebben meestal een spouwmuur die oorspronkelijk niet geïsoleerd is."
    if j < 1992:
        return "Woningen uit deze tijd hebben vaak een spouwmuur met dunne isolatie, niet altijd goed aangebracht."
    return "Gebouwd onder het Bouwbesluit met isolatie-eisen; afwijkingen wijzen eerder op kieren of uitvoeringsfouten."
