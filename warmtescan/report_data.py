"""Gedeelde voorbereiding van de rapportinhoud voor PDF en Word.

Beide formaten krijgen exact dezelfde teksten, getallen en afbeeldingen uit deze module.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from PIL import Image

from . import checks as chk
from . import protocol, texts
from .project import TZ, Photo, Project
from .sun import sunrise_utc
from .thermalmaster import ApparentTempImage
from .thermal import (ImageCache, compass, figure, marker_temperature, process, visual_with_markers)
from . import weather as wx
from .version import APP_NAME, APP_VERSION

MONTHS = ["januari", "februari", "maart", "april", "mei", "juni", "juli", "augustus", "september",
          "oktober", "november", "december"]
DAYS = ["maandag", "dinsdag", "woensdag", "donderdag", "vrijdag", "zaterdag", "zondag"]


def fmt_num(v: float | None, dec: int = 1) -> str:
    if v is None:
        return "–"
    return f"{v:.{dec}f}".replace(".", ",")


def long_date(d: date) -> str:
    return f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]} {d.year}"


@dataclass
class PhotoBlock:
    number: int
    photo: Photo
    title: str
    subtitle: str
    figure_png: bytes
    figure_size: tuple[int, int]
    visual_jpg: bytes | None
    visual_size: tuple[int, int]
    markers: list[tuple[int, float, float | None, bool]]   # nr, temp, verschil t.o.v. ref, is referentie
    compass_png: bytes | None
    finding_name: str
    comment: str
    advice: str
    assessment: tuple[str, str, tuple[int, int, int]] | None
    checks: list[chk.Check]
    weather_notes: list[tuple[str, str]]   # (label, tekst), bv. ('Weer: ', ...)
    orientation: str
    scale: tuple[float, float]
    used: dict
    camera: dict


@dataclass
class ReportData:
    project: Project
    title: str
    address: str
    place: str
    date_text: str
    coaches: str
    resident: str
    conditions: list[tuple[str, str]]
    intro: list[str]
    how_to_read: list[tuple[str, str]]
    pitfalls: list[tuple[str, str]]
    limits: list[str]
    conclusion: str
    advice_summary: str
    blocks: list[PhotoBlock]
    counts: list[tuple[str, int, tuple[int, int, int]]]
    project_checks: list[chk.Check]
    footer: str
    generated: datetime
    palette: str
    scale_outdoor: tuple[float, float]
    scale_indoor: tuple[float, float]
    deviations: list[str] = field(default_factory=list)
    house_rows: list[tuple[str, str]] = field(default_factory=list)
    aerial_jpg: bytes | None = None
    weather: "wx.Assessment | None" = None
    weather_source: str = ""
    sources: list[str] = field(default_factory=list)
    cautions: list[str] = field(default_factory=list)   # 'Let op bij deze scan': alleen wat van toepassing is
    caution_level: str = ""                               # '', 'let op' of 'ongunstig'
    method_text: str = ""                                 # hoe de temperaturen zijn berekend (technische bijlage)


def _png(img: Image.Image) -> bytes:
    b = io.BytesIO()
    img.save(b, format="PNG", optimize=True)
    return b.getvalue()


def _jpg(img: Image.Image, quality: int = 88) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, format="JPEG", quality=quality)
    return b.getvalue()


def _scale_text(s) -> str:
    return f"{fmt_num(s[0], 0)} tot {fmt_num(s[1], 0)} °C"


def build(prj: Project, cache: ImageCache, progress: Callable[[int, int, str], None] | None = None) -> ReportData:
    photos = sorted(prj.selected_photos, key=lambda p: p.taken_utc or "")
    d = date.fromisoformat(prj.scan_date) if prj.scan_date else date.today()
    t0, t1 = prj.time_range()
    sr = sunrise_utc(d, protocol.LATITUDE, protocol.LONGITUDE)
    sr_local = sr.astimezone(TZ) if sr else None

    def ck(key):
        v = prj.checklist.get(key)
        if v in (None, ""):
            return "niet ingevuld"
        if v is True:
            return "ja"
        if v is False:
            return "nee"
        return str(v)

    conditions = [
        ("Datum", long_date(d)),
        ("Tijd van de opnames", f"{t0:%H:%M} – {t1:%H:%M} uur" if t0 else "–"),
        ("Zonsopkomst", f"{sr_local:%H:%M} uur" if sr_local else "–"),
        ("Buitentemperatuur", f"{fmt_num(prj.outdoor_temp)} °C"
                              + (" (weerbron)" if prj.outdoor_temp_source == "weerbron" else "")),
        ("Binnentemperatuur", f"{fmt_num(prj.indoor_temp)} °C"),
    ]
    if prj.outdoor_temp is not None and prj.indoor_temp is not None:
        conditions.append(("Verschil binnen – buiten", f"{fmt_num(prj.indoor_temp - prj.outdoor_temp)} °C"))
    for key, label, kind in protocol.CHECKLIST:
        val = ck(key)
        if key in prj.weather_filled and val != "niet ingevuld":
            val += " (weerbron)"
        conditions.append((label, val))

    intro = [p.format(datum=long_date(d)) for p in texts.INTRO]
    if prj.intro_extra.strip():
        intro.append(prj.intro_extra.strip())
    so, si = tuple(prj.scale_outdoor), tuple(prj.scale_indoor)
    how = [(h, b.format(schaal_buiten=_scale_text(so), schaal_binnen=_scale_text(si))) for h, b in texts.HOW_TO_READ]

    deviations = []
    if tuple(so) != tuple(protocol.SCALE_OUTDOOR):
        deviations.append(f"Schaal buiten {_scale_text(so)} (protocol {_scale_text(protocol.SCALE_OUTDOOR)}).")
    if tuple(si) != tuple(protocol.SCALE_INDOOR):
        deviations.append(f"Schaal binnen {_scale_text(si)} (protocol {_scale_text(protocol.SCALE_INDOOR)}).")
    if prj.palette != protocol.DEFAULT_PALETTE:
        deviations.append(f"Kleurenpalet {prj.palette} (protocol {protocol.DEFAULT_PALETTE}).")

    assessment = wx.assess(prj) if prj.weather else None
    blocks: list[PhotoBlock] = []
    late_photos: list[int] = []
    lowres_photos: list[int] = []
    cam_kinds: set[str] = set()
    for i, ph in enumerate(photos, start=1):
        if progress:
            progress(i - 1, len(photos), f"Beeld {i} van {len(photos)} voorbereiden")
        img = cache.get(prj.photo_path(ph))
        pr = process(img, ph.kind, prj.outdoor_temp, prj.indoor_temp, prj.relative_humidity)
        lo, hi = prj.scale_for(ph)
        factor = max(3, int(round(960 / max(pr.temps.shape))))     # kleine sensor: zelfde scherpte in het rapport
        fig = figure(pr.temps, lo, hi, prj.palette, ph.markers, factor=factor)
        if min(img.width, img.height) < 240:
            lowres_photos.append(i)
        cam_kinds.add("telefoon" if isinstance(img, ApparentTempImage) else "flir")
        vis = None
        vsize = (0, 0)
        v = visual_with_markers(img, ph.markers)
        if v is not None:
            v.thumbnail((960, 960))
            vis = _jpg(v)
            vsize = v.size
        temps = [marker_temperature(pr.temps, m[0], m[1]) for m in ph.markers]
        ref = ph.reference if 0 < ph.reference <= len(temps) else 0
        mk = [(n, t, (t - temps[ref - 1]) if ref and n != ref else None, n == ref)
              for n, t in enumerate(temps, start=1)]
        orient = [o for o in ph.orientation if o in protocol.DIRECTIONS]
        cpng = None
        if orient:
            show_wind = ph.kind == "buiten" and assessment and assessment.wind_from is not None
            cimg = compass(orient, assessment.wind_from if show_wind else None,
                           assessment.wind_ms if show_wind else None, size=300)
            cpng = _png(cimg)
        wnotes = [("Weer: ", n_) for n_ in
                  (wx.facade_notes(assessment, orient) if (assessment and ph.kind == "buiten") else [])]
        sr_note = _sunrise_note(ph, orient, assessment)
        if sr_note:
            wnotes.append(("Let op: ", sr_note))
            late_photos.append(i)
        fdef = texts.FINDINGS.get(ph.finding)
        ass = texts.ASSESSMENTS.get(ph.assessment)
        tl = ph.taken_local
        sub = []
        if tl:
            sub.append(f"{tl:%H:%M} uur")
        sub.append("binnen" if ph.kind == "binnen" else "buiten")
        sub.append(ph.name)
        if ph.orientation:
            sub.append("gevel " + ("n.v.t." if ph.orientation == ["nvt"] else "/".join(orient)))
        if ph.scale_override:
            sub.append(f"afwijkende schaal {_scale_text((lo, hi))}")
            deviations.append(f"Beeld {i}: schaal {_scale_text((lo, hi))}.")
        p = img.params
        blocks.append(PhotoBlock(
            number=i, photo=ph, title=ph.label.strip() or ("Binnen" if ph.kind == "binnen" else "Buiten"),
            subtitle=" · ".join(sub), figure_png=_jpg(fig, 92), figure_size=fig.size, visual_jpg=vis, visual_size=vsize,
            markers=mk if protocol.SHOW_MARKER_TEMPERATURES else [(n, float("nan"), None, r) for n, _, _, r in mk],
            compass_png=cpng, weather_notes=wnotes, orientation="/".join(orient),
            finding_name=fdef[0] if fdef and ph.finding != "overig" else "",
            comment=ph.comment.strip(), advice=ph.advice.strip(), assessment=ass,
            checks=[c for c in chk.photo_checks(prj, ph, cache) if c.level != "ok"],
            scale=(lo, hi),
            used={"emissivity": pr.emissivity, "reflected": pr.reflected_temp, "atmospheric": pr.atmospheric_temp,
                  "recalculated": pr.recalculated},
            camera={"model": p.camera_model, "serial": p.camera_serial, "emissivity": p.emissivity,
                    "reflected": p.reflected_temp, "distance": p.object_distance,
                    "rh": p.relative_humidity, "raw_type": img.raw_type,
                    "resolution": f"{img.width}×{img.height}"},
        ))
    if progress:
        progress(len(photos), len(photos), "Beelden klaar")

    counts = []
    for key in texts.ASSESSMENT_ORDER:
        n = sum(1 for b in blocks if b.photo.assessment == key)
        if n:
            label, _, color = texts.ASSESSMENTS[key]
            counts.append((label, n, color))

    house_rows = []
    hs = prj.house or {}
    bag = hs.get("bag") or {}
    if bag.get("bouwjaar"):
        house_rows.append(("Bouwjaar", f"{bag['bouwjaar']}"))
    hc = hs.get("huischeck") or {}
    if hc.get("energielabel"):
        dt = f" ({str(hc['label_datum'])[:10]})" if hc.get("label_datum") else ""
        house_rows.append(("Energielabel", f"{hc['energielabel']}{dt}"))
    if hc.get("monument") not in (None, ""):
        m = hc["monument"]
        house_rows.append(("Monument", "ja" if m is True else ("nee" if m is False else str(m))))
    if bag.get("gevels"):
        house_rows.append(("Buitengevels", ", ".join(g["dir"] for g in bag["gevels"])))
    aerial = None
    if hs.get("luchtfoto") and prj.path and (Path(prj.path) / hs["luchtfoto"]).exists():
        aerial = (Path(prj.path) / hs["luchtfoto"]).read_bytes()
    sources = list(hs.get("sources", []))
    if prj.weather:
        sources.append(prj.weather.get("source", wx.SOURCE_NAME))
    if assessment is None and not prj.weather:
        assessment = wx.assess(prj)    # geeft 'onbekend' plus eventueel de seizoensmelding
    n_out = sum(1 for ph in photos if ph.kind == "buiten")
    cautions, caution_level = _cautions(prj, assessment, late_photos, n_out)
    method = []
    if "flir" in cam_kinds or not cam_kinds:
        method.append("De temperatuur wordt berekend volgens de methode van FLIR (Planck-constanten uit de camera, met correctie voor emissiviteit, gereflecteerde temperatuur en atmosfeer).")
    if "telefoon" in cam_kinds:
        method.append("Bij de telefooncamera bevat het bestand de schijnbare temperatuur per beeldpunt; die is omgerekend "
                      "naar de werkelijke oppervlaktetemperatuur via de warmtestraling in het golflengtegebied "
                      "8–14 µm, met de emissiviteit en gereflecteerde temperatuur van het protocol.")
    method_text = " ".join(method)
    if lowres_photos:
        if len(lowres_photos) == len(photos):
            wie = "De beelden zijn"
        else:
            wie = f"Beeld {_ranges(lowres_photos)} {'is' if len(lowres_photos) == 1 else 'zijn'}"
        cautions.append(f"{wie} gemaakt met een kleine warmtecamera voor de telefoon (160 × 120 beeldpunten). "
                        "Grote vlakken zijn goed te beoordelen; smalle details, zoals een kier of latei, zijn "
                        "minder scherp te zien dan met een gewone warmtecamera.")
    footer = (f"{APP_NAME} {APP_VERSION} · protocol {protocol.PROTOCOL_VERSION} · "
              f"{prj.folder_name()}")
    return ReportData(
        project=prj, title=texts.REPORT_TITLE, address=prj.address.strip(), place=prj.place.strip(),
        date_text=long_date(d), coaches=", ".join(c.strip() for c in prj.coaches if c.strip()),
        resident=prj.resident.strip(), conditions=conditions, intro=intro, how_to_read=how,
        pitfalls=list(texts.PITFALLS), limits=list(texts.LIMITS), conclusion=prj.conclusion.strip(),
        advice_summary=prj.advice_summary.strip(), blocks=blocks, counts=counts,
        project_checks=[c for c in chk.project_checks(prj) if c.level in ("warn", "error")],
        footer=footer, generated=datetime.now(TZ), palette=prj.palette, scale_outdoor=so, scale_indoor=si,
        deviations=deviations, house_rows=house_rows, aerial_jpg=aerial, weather=assessment,
        weather_source=(prj.weather or {}).get("source", ""), sources=sources,
        cautions=cautions, caution_level=caution_level, method_text=method_text)


EAST = ("NO", "O", "ZO")


def _sunrise_note(ph: Photo, orient: list[str], a) -> str:
    """Kanttekening voor een buitenbeeld dat na zonsopkomst is gemaakt."""
    if ph.kind != "buiten" or not ph.taken_utc:
        return ""
    taken = datetime.fromisoformat(ph.taken_utc)
    sr = sunrise_utc(taken.astimezone(TZ).date(), protocol.LATITUDE, protocol.LONGITUDE)
    if not sr or (taken - sr).total_seconds() / 60 <= protocol.SUNRISE_MARGIN_MIN:
        return ""
    sr_t = sr.astimezone(TZ).strftime("%H:%M")
    clear = a is not None and a.cloud_pct is not None and a.cloud_pct < protocol.WEATHER_CLEAR_SKY_PCT
    if clear and any(o in EAST for o in orient):
        return (f"dit beeld is na zonsopkomst ({sr_t}) gemaakt bij een heldere lucht, op een gevel naar het oosten. "
                "De zon kan de gevel al hebben opgewarmd; verschillen op dit beeld zijn onbetrouwbaar.")
    return (f"dit beeld is na zonsopkomst ({sr_t}) gemaakt. Daglicht kan de gevel al iets opwarmen; "
            "kleine verschillen zijn op dit beeld minder betrouwbaar.")


def _ranges(nrs: list[int]) -> str:
    """[1,2,3,5,7,8] -> '1–3, 5, 7 en 8'"""
    parts, start = [], None
    for i, n in enumerate(nrs):
        if start is None:
            start = n
        if i + 1 == len(nrs) or nrs[i + 1] != n + 1:
            if start == n:
                parts.append(str(n))
            elif n == start + 1:
                parts += [str(start), str(n)]
            else:
                parts.append(f"{start}–{n}")
            start = None
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " en " + parts[-1]


def _cautions(prj: Project, a, late_photos: list[int], n_out: int = 0) -> tuple[list[str], str]:
    """Kanttekeningen voor de bewoner die alleen voor deze scan gelden (weer, stoken, tijdstip).

    Bedoeld om te voorkomen dat een bewoner meer waarde aan de scan hecht dan de omstandigheden toelaten."""
    out: list[str] = []
    level = ""
    if a is None or a.verdict == "onbekend":
        out.append("Bij deze scan zijn geen weergegevens opgehaald. We kunnen daardoor niet controleren of de "
                   "omstandigheden goed waren.")
        level = "let op"
    elif a.verdict == "ongunstig":
        out.append("De weersomstandigheden waren ongunstig (zie Meetomstandigheden). Afwijkingen kunnen daardoor "
                   "veel kleiner lijken dan ze zijn, of helemaal niet te zien zijn. Ziet u op een beeld geen afwijking, "
                   "dan betekent dat niet dat daar niets aan de hand is.")
        level = "ongunstig"
    elif a.verdict == "redelijk":
        out.append("De weersomstandigheden waren niet ideaal (zie Meetomstandigheden). Kleine verschillen, van "
                   "1 à 2 graden, zijn daardoor minder betrouwbaar.")
        level = "let op"
    if a is not None and a.wind_ms is not None and a.wind_ms >= protocol.WEATHER_WIND_FACADE_NOTE_MS \
            and a.wind_ms < protocol.WEATHER_WIND_MAX_MS:
        richting = f" uit het {wx.deg_to_dir(a.wind_from)}" if a.wind_from is not None else ""
        out.append(f"Er stond wind ({fmt_num(a.wind_ms)} m/s{richting}). Wind koelt de buitenkant van de gevel af, "
                   "waardoor warmteverlies er kleiner uitziet dan het is. Dat geldt vooral voor gevels aan de windkant; "
                   "bij die beelden staat een aparte kanttekening.")
        level = level or "let op"
    elif a is not None and a.wind_obs in ("matig", "krachtig") \
            and (a.wind_ms is None or a.wind_ms < protocol.WEATHER_WIND_FACADE_NOTE_MS):
        out.append("Bij de woning stond volgens de coaches merkbare wind, ook al gaf het weermodel weinig wind. "
                   "Tussen huizen kan het flink harder waaien. Wind koelt de buitenkant van de gevel af, waardoor "
                   "warmteverlies er kleiner uitziet dan het is.")
        level = level or "let op"
    stook = str(prj.checklist.get("stook") or "")
    if stook == "nee":
        out.append("De woning was voor de scan niet de hele nacht op 20 °C gestookt. Verschillen zijn daardoor "
                   "kleiner en minder betrouwbaar dan bij een goed opgewarmde woning.")
        level = level or "let op"
    elif stook == "kort voor de scan":
        out.append("De woning was pas kort voor de scan op 20 °C. Muren en vloeren waren mogelijk nog niet "
                   "opgewarmd; verschillen kunnen daardoor kleiner zijn dan ze werkelijk zijn.")
        level = level or "let op"
    if prj.outdoor_temp is not None and prj.indoor_temp is not None \
            and prj.indoor_temp - prj.outdoor_temp < protocol.MIN_DELTA_T_K:
        out.append(f"Het verschil tussen binnen en buiten was {fmt_num(prj.indoor_temp - prj.outdoor_temp)} °C; "
                   f"wij streven naar minimaal {fmt_num(protocol.MIN_DELTA_T_K, 0)} °C. Afwijkingen zijn daardoor "
                   "minder goed te zien.")
        level = level or "let op"
    if late_photos:
        if len(late_photos) == n_out and n_out > 1:
            wie = "Alle buitenbeelden zijn"
        elif len(late_photos) == 1:
            wie = f"Beeld {late_photos[0]} is"
        else:
            wie = f"Beeld {_ranges(late_photos)} zijn"
        out.append(f"{wie} na zonsopkomst gemaakt. Daglicht en zon kunnen een gevel dan al opwarmen; "
                   "bij die beelden staat een kanttekening.")
        level = level or "let op"
    return out, level


def output_paths(prj: Project, folder: Path | None = None) -> tuple[Path, Path]:
    folder = Path(folder) if folder else Path(prj.path) / "rapport"
    folder.mkdir(parents=True, exist_ok=True)
    base = prj.folder_name()
    return folder / f"{base}.pdf", folder / f"{base}.docx"
