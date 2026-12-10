"""Weer rond het scanmoment en een oordeel over de meetomstandigheden.

Bron: Open-Meteo (historisch weer, modeldata op basis van ERA5/ECMWF, CC BY 4.0, geen sleutel).
Alleen datum/tijd en vaste coördinaten van de gemeente worden verstuurd, geen adres.
De opgehaalde uurwaarden worden in het project bewaard, zodat het rapport later
hetzelfde blijft en ook zonder internet te maken is.
"""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import protocol
from .project import TZ, Project

SOURCE_NAME = "Open-Meteo.com (historisch weer, CC BY 4.0)"
DIR_DEG = {"N": 0, "NO": 45, "O": 90, "ZO": 135, "Z": 180, "ZW": 225, "W": 270, "NW": 315}


class WeatherError(RuntimeError):
    pass


def deg_to_dir(deg: float) -> str:
    names = list(DIR_DEG)
    return names[int(((deg % 360) + 22.5) // 45) % 8]


def fetch(prj: Project, timeout: float = 15) -> dict:
    """Haal uurwaarden op van de dag voor de scan 00 UTC tot en met de scandag."""
    if not prj.scan_date:
        raise WeatherError("geen scandatum")
    d = date.fromisoformat(prj.scan_date)
    params = {
        "latitude": f"{protocol.LATITUDE:.3f}", "longitude": f"{protocol.LONGITUDE:.3f}",
        "start_date": (d - timedelta(days=1)).isoformat(), "end_date": d.isoformat(),
        "hourly": "temperature_2m,precipitation,cloud_cover,wind_speed_10m,wind_direction_10m,sunshine_duration",
        "wind_speed_unit": "ms", "timezone": "GMT",
    }
    url = protocol.OPEN_METEO_URL + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as exc:  # netwerk of server
        raise WeatherError(f"weergegevens niet op te halen: {exc}") from exc
    return parse_open_meteo(data)


def parse_open_meteo(data: dict) -> dict:
    h = data.get("hourly") or {}
    times = h.get("time") or []
    if not times:
        raise WeatherError("geen uurwaarden ontvangen")
    out = {"source": SOURCE_NAME, "fetched": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "time": [t if t.endswith("Z") else t + "Z" for t in times],
           "t": h.get("temperature_2m"), "wind": h.get("wind_speed_10m"), "wdir": h.get("wind_direction_10m"),
           "cloud": h.get("cloud_cover"), "precip": h.get("precipitation"), "sun_s": h.get("sunshine_duration")}
    # sommige uren kunnen leeg zijn (vertraging van de bron)
    if all(v is None for v in out["t"] or []):
        raise WeatherError("de bron heeft nog geen gegevens voor deze datum (meestal enkele dagen vertraging)")
    return out


@dataclass
class Assessment:
    verdict: str                     # 'gunstig', 'redelijk', 'ongunstig', 'onbekend'
    reasons: list[str] = field(default_factory=list)
    summary: list[tuple[str, str]] = field(default_factory=list)
    wind_ms: float | None = None
    wind_from: float | None = None
    cloud_pct: float | None = None
    sun_prev_h: float | None = None
    in_season: bool = True
    wind_obs: str = ""               # eigen waarneming van de coach bij de woning ('' = niet / uit weerbron)


def _series(w: dict):
    rows = []
    for i, t in enumerate(w.get("time", [])):
        ts = datetime.fromisoformat(t.replace("Z", "+00:00"))
        def g(k):
            arr = w.get(k) or []
            return arr[i] if i < len(arr) else None
        rows.append((ts, g("t"), g("wind"), g("wdir"), g("cloud"), g("precip"), g("sun_s")))
    return rows


def _f(v, dec=1):
    return f"{v:.{dec}f}".replace(".", ",")


OBS_LEVEL = {"matig": 1, "krachtig": 2}


def observed_wind(prj: Project) -> str:
    """Wind zoals de coach die bij de woning waarnam; leeg als het veld uit de weerbron komt."""
    v = str(prj.checklist.get("wind") or "")
    return "" if (not v or "wind" in prj.weather_filled) else v


def assess(prj: Project) -> Assessment:
    a = _assess(prj)
    obs = observed_wind(prj)
    a.wind_obs = obs
    lvl = OBS_LEVEL.get(obs, 0)
    if not lvl:
        return a
    w = a.wind_ms
    model_lvl = 0 if w is None else (2 if w >= protocol.WEATHER_WIND_FACADE_STRONG_MS
                                     else 1 if w >= protocol.WEATHER_WIND_FACADE_NOTE_MS else 0)
    if lvl > model_lvl:
        if lvl == 2:
            a.reasons.append("Bij de woning stond volgens de coaches krachtige wind, bijvoorbeeld door een windtunnel "
                             "tussen de huizen: afwijkingen zijn daar nauwelijks te zien.")
        else:
            a.reasons.append("Bij de woning stond volgens de coaches merkbare wind. Tussen huizen kan het harder waaien "
                             "dan het weermodel aangeeft; afwijkingen lijken dan kleiner dan ze zijn.")
        if a.verdict == "gunstig":
            a.reasons = [r for r in a.reasons if not r.startswith("Het was droog, er stond weinig wind")]
        new = "ongunstig" if lvl == 2 else "redelijk"
        order = ["onbekend", "gunstig", "redelijk", "ongunstig"]
        if order.index(new) > order.index(a.verdict) and a.verdict != "onbekend":
            a.verdict = new
    return a


def _assess(prj: Project) -> Assessment:
    d = date.fromisoformat(prj.scan_date) if prj.scan_date else None
    in_season = bool(d and d.month in protocol.SEASON_MONTHS)
    t0, t1 = prj.time_range()
    if not prj.weather or not t0:
        a = Assessment("onbekend", ["Geen weergegevens beschikbaar."], in_season=in_season)
        if not in_season and d:
            a.reasons.append("Scan buiten het scanseizoen (december tot en met februari).")
        return a
    rows = [r for r in _series(prj.weather) if r[1] is not None]
    s0 = t0.astimezone(timezone.utc) - timedelta(hours=1)
    s1 = t1.astimezone(timezone.utc) + timedelta(minutes=59)
    scan = [r for r in rows if s0 <= r[0] <= s1]
    if not scan:
        return Assessment("onbekend", ["Geen weergegevens voor het tijdstip van de scan."], in_season=in_season)
    day = [r for r in rows if t0.astimezone(timezone.utc) - timedelta(hours=24) <= r[0] <= s1]
    before = [r for r in rows if t0.astimezone(timezone.utc) - timedelta(hours=protocol.WEATHER_PRECIP_HOURS_BEFORE)
              <= r[0] <= s1]

    def mean(vals):
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else None

    t_scan = mean([r[1] for r in scan])
    wind = mean([r[2] for r in scan])
    # windrichting: vectorgemiddelde
    xs = [math.sin(math.radians(r[3])) * (r[2] or 0) for r in scan if r[3] is not None]
    ys = [math.cos(math.radians(r[3])) * (r[2] or 0) for r in scan if r[3] is not None]
    wdir = (math.degrees(math.atan2(sum(xs), sum(ys))) % 360) if xs else None
    cloud = mean([r[4] for r in scan])
    night_cloud = mean([r[4] for r in rows if t0.astimezone(timezone.utc) - timedelta(hours=8) <= r[0] < s0])
    precip_before = sum((r[5] or 0) for r in before)
    precip_scan = sum((r[5] or 0) for r in scan)
    tdev_24 = max(abs(r[1] - t_scan) for r in day) if day else None
    tdev_scan = max(abs(r[1] - t_scan) for r in scan)
    t_max_24 = max(r[1] for r in day) if day else None
    prev = d - timedelta(days=1)
    sun_prev = sum((r[6] or 0) for r in rows
                   if r[0].astimezone(TZ).date() == prev and 12 <= r[0].astimezone(TZ).hour <= 17) / 3600

    reasons, bad, mid = [], False, False
    if precip_scan >= protocol.WEATHER_PRECIP_MIN_MM:
        reasons.append(f"Neerslag tijdens de scan ({_f(precip_scan)} mm).")
        bad = True
    elif precip_before >= protocol.WEATHER_PRECIP_MIN_MM:
        reasons.append(f"Neerslag in de {protocol.WEATHER_PRECIP_HOURS_BEFORE} uur ervoor ({_f(precip_before)} mm): "
                       "gevels kunnen nat zijn geweest en daardoor kouder lijken.")
        mid = True
    wtxt = f"{_f(wind)} m/s uit het {deg_to_dir(wdir)}" if (wind is not None and wdir is not None) else f"{_f(wind)} m/s"
    if wind is not None and wind >= protocol.WEATHER_WIND_MAX_MS:
        reasons.append(f"Er stond harde wind ({wtxt}): afwijkingen zijn daardoor nauwelijks te zien.")
        bad = True
    elif wind is not None and wind >= protocol.WEATHER_WIND_FACADE_STRONG_MS:
        reasons.append(f"Er stond een stevige wind ({wtxt}): de wind koelt de gevels sterk af, waardoor afwijkingen "
                       "veel kleiner lijken dan ze zijn. Vooral gevels aan de windkant zijn nauwelijks te beoordelen.")
        bad = True
    elif wind is not None and wind >= protocol.WEATHER_WIND_FACADE_NOTE_MS:
        reasons.append(f"Er stond wind ({wtxt}): de wind koelt de gevels af, waardoor afwijkingen kleiner lijken dan "
                       "ze zijn, vooral aan de windkant.")
        mid = True
    if prj.indoor_temp is not None and t_max_24 is not None and prj.indoor_temp - t_max_24 < protocol.MIN_DELTA_T_K:
        reasons.append(f"Het was buiten in het afgelopen etmaal tot {_f(t_max_24)} °C: het verschil met binnen was "
                       f"niet steeds {_f(protocol.MIN_DELTA_T_K, 0)} °C of meer.")
        mid = True
    if tdev_24 is not None and tdev_24 > protocol.WEATHER_TEMP_STABLE_24H_K:
        reasons.append(f"De buitentemperatuur veranderde in het afgelopen etmaal sterk (tot {_f(tdev_24)} °C verschil).")
        mid = True
    if tdev_scan > protocol.WEATHER_TEMP_STABLE_SCAN_K:
        reasons.append(f"De buitentemperatuur veranderde tijdens de scan met {_f(tdev_scan)} °C.")
        mid = True
    if cloud is not None and cloud < protocol.WEATHER_CLEAR_SKY_PCT:
        reasons.append(f"De lucht was helder ({_f(cloud, 0)}% bewolking): gevels en vooral daken koelen dan extra af en "
                       "weerspiegelen de koude lucht. Daken en schuine vlakken zijn daardoor minder goed te beoordelen.")
        mid = True
    elif night_cloud is not None and night_cloud < protocol.WEATHER_CLEAR_SKY_PCT:
        reasons.append("De nacht was helder: de oppervlakken van uw woning kunnen daardoor extra zijn afgekoeld.")
    if not in_season:
        reasons.append("De scan is buiten het scanseizoen (december tot en met februari) gemaakt. De nachten zijn dan "
                       "korter, er is meer zon en het temperatuurverschil is meestal kleiner. We zijn daarom extra "
                       "voorzichtig met conclusies.")
        mid = True
        if sun_prev >= protocol.WEATHER_SUN_PREVIOUS_DAY_H:
            reasons.append(f"De vorige middag scheen de zon {_f(sun_prev)} uur: gevels op het zuiden en westen "
                           "kunnen nog warmte vasthouden.")
    verdict = "ongunstig" if bad else ("redelijk" if mid else "gunstig")
    if verdict == "gunstig":
        reasons.insert(0, "Het was droog, er stond weinig wind en het temperatuurverschil was stabiel: goede omstandigheden.")

    summary = [
        ("Buitentemperatuur (weerbron)", f"{_f(t_scan)} °C"),
        ("Wind (weermodel, 10 m hoogte)", f"{_f(wind)} m/s uit het {deg_to_dir(wdir)}" if wind is not None and wdir is not None else "–"),
        ("Bewolking", f"{_f(cloud, 0)}%" if cloud is not None else "–"),
        (f"Neerslag {protocol.WEATHER_PRECIP_HOURS_BEFORE} uur voor en tijdens de scan", f"{_f(precip_before)} mm"),
    ]
    return Assessment(verdict, reasons, summary, wind, wdir, cloud, sun_prev, in_season)


def facade_notes(a: Assessment, orientation: list[str]) -> list[str]:
    """Kanttekeningen voor één gevel, op basis van wind en (buiten het seizoen) zon de vorige middag."""
    notes = []
    dirs = [o for o in orientation or [] if o in DIR_DEG]
    if not dirs or a.verdict == "onbekend":
        return notes
    if a.wind_ms is not None and a.wind_from is not None:
        hit = any(abs(((a.wind_from - DIR_DEG[o]) + 180) % 360 - 180) <= 45 for o in dirs)
        if hit and a.wind_ms >= protocol.WEATHER_WIND_FACADE_STRONG_MS:
            notes.append(f"De wind ({_f(a.wind_ms)} m/s) stond recht op deze gevel: afwijkingen zijn hier "
                         "duidelijk minder goed te zien.")
        elif hit and a.wind_ms >= protocol.WEATHER_WIND_FACADE_NOTE_MS:
            notes.append(f"De wind ({_f(a.wind_ms)} m/s) stond op deze gevel: kleine afwijkingen kunnen "
                         "daardoor minder goed te zien zijn.")
    if not a.in_season and a.sun_prev_h and a.sun_prev_h >= protocol.WEATHER_SUN_PREVIOUS_DAY_H \
            and any(o in protocol.SUN_FACING for o in dirs):
        notes.append("Deze gevel kreeg de vorige middag zon en kan nog warmte vasthouden.")
    return notes


def wind_class(ms: float) -> str:
    """Beaufort-indeling: 0-1 windstil, 2-3 zwak, 4-5 matig, 6+ krachtig."""
    if ms < 1.6:
        return "windstil"
    if ms < 5.5:
        return "zwak"
    if ms < 10.8:
        return "matig"
    return "krachtig"


def cloud_class(pct: float) -> str:
    if pct < protocol.WEATHER_CLEAR_SKY_PCT:
        return "onbewolkt"
    if pct < 70:
        return "half bewolkt"
    return "bewolkt"


def fill_from_weather(prj: Project) -> list[str]:
    """Vul lege velden in met waarden uit de weerbron. Wat de coach al heeft ingevuld, blijft staan."""
    a = assess(prj)
    if a.verdict == "onbekend":
        return []
    done = []
    t = next((v for k, v in a.summary if k.startswith("Buitentemperatuur")), None)
    if prj.outdoor_temp is None and t:
        prj.outdoor_temp = round(float(t.split()[0].replace(",", ".")), 1)
        prj.outdoor_temp_source = "weerbron"
        done.append("buitentemperatuur")
    if not prj.checklist.get("wind") and a.wind_ms is not None:
        prj.checklist["wind"] = wind_class(a.wind_ms)
        prj.weather_filled = sorted(set(prj.weather_filled) | {"wind"})
        done.append("wind")
    if not prj.checklist.get("bewolking") and a.cloud_pct is not None:
        prj.checklist["bewolking"] = cloud_class(a.cloud_pct)
        prj.weather_filled = sorted(set(prj.weather_filled) | {"bewolking"})
        done.append("bewolking")
    return done
