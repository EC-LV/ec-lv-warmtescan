"""Controles op het protocol, per beeld en per project.

Niveaus: 'ok', 'info', 'warn' (let op, rapport mag wel), 'error' (rapport kan niet worden gemaakt).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import protocol
from .project import TZ, Photo, Project
from .sun import sunrise_utc
from .thermal import ImageCache, out_of_scale_fraction, process, visual_brightness


@dataclass
class Check:
    level: str
    code: str
    text: str


def _fmt(v: float, dec: int = 1) -> str:
    return f"{v:.{dec}f}".replace(".", ",")


def photo_checks(prj: Project, ph: Photo, cache: ImageCache) -> list[Check]:
    out: list[Check] = []
    if not ph.radiometric:
        return [Check("error", "radiometrisch", f"Geen bruikbare meetgegevens: {ph.read_error}")]
    try:
        img = cache.get(prj.photo_path(ph))
    except Exception as exc:
        return [Check("error", "lezen", f"Bestand niet te lezen: {exc}")]
    p = img.params
    from .thermalmaster import ApparentTempImage
    phone = isinstance(img, ApparentTempImage)
    if phone:
        out.append(Check("info", "telefooncamera",
                         f"Telefooncamera ({img.width}×{img.height}, geen gewone foto). Herberekend met emissiviteit "
                         f"{_fmt(protocol.EMISSIVITY, 2)} en de gemeten temperatuur; de instellingen in de app tellen niet mee."))

    # emissiviteit op de camera (bij een telefooncamera staat in het bestand altijd 1: niet zinvol om te melden)
    if not phone and abs(p.emissivity - protocol.EMISSIVITY) > protocol.EMISSIVITY_TOLERANCE:
        lvl = "info" if protocol.RECALCULATE_WITH_PROTOCOL else "warn"
        extra = f"; herberekend met {_fmt(protocol.EMISSIVITY, 2)}" if protocol.RECALCULATE_WITH_PROTOCOL else ""
        out.append(Check(lvl, "emissiviteit",
                         f"Emissiviteit op camera {_fmt(p.emissivity, 2)}, protocol {_fmt(protocol.EMISSIVITY, 2)}{extra}."))

    # gereflecteerde temperatuur op de camera
    ref = prj.indoor_temp if ph.kind == "binnen" else prj.outdoor_temp
    if not phone and ref is not None and abs(p.reflected_temp - ref) > protocol.REFLECTED_TEMP_TOLERANCE_K:
        lvl = "info" if protocol.RECALCULATE_WITH_PROTOCOL else "warn"
        extra = f"; herberekend met {_fmt(ref)} °C" if protocol.RECALCULATE_WITH_PROTOCOL else ""
        out.append(Check(lvl, "reflectie",
                         f"Gereflecteerde temperatuur op camera {_fmt(p.reflected_temp)} °C, gemeten "
                         f"{'binnen' if ph.kind == 'binnen' else 'buiten'} {_fmt(ref)} °C{extra}."))

    # tijd t.o.v. zonsopkomst (alleen buitenbeelden), met de tijd volgens de klokwijze van het project
    taken = datetime.fromisoformat(ph.taken_utc) if ph.taken_utc else None
    if taken and ph.kind == "buiten":
        local = taken.astimezone(TZ)
        sr = sunrise_utc(local.date(), protocol.LATITUDE, protocol.LONGITUDE)
        if sr:
            diff = (taken - sr).total_seconds() / 60
            sr_local = sr.astimezone(TZ).strftime("%H:%M")
            if diff > protocol.SUNRISE_MARGIN_MIN:
                out.append(Check("warn", "zon", f"Gemaakt {diff:.0f} min na zonsopkomst ({sr_local})."))
            else:
                out.append(Check("ok", "zon", f"Gemaakt {-diff:.0f} min voor zonsopkomst ({sr_local})."))
    # daglicht in de gewone foto (indicatief: automatische belichting)
    if taken and ph.kind == "buiten":
        sr = sunrise_utc(taken.astimezone(TZ).date(), protocol.LATITUDE, protocol.LONGITUDE)
        br = visual_brightness(img)
        if sr and br is not None and br >= protocol.DAYLIGHT_BRIGHT_LEVEL \
                and (sr - taken).total_seconds() / 60 >= protocol.DAYLIGHT_EARLY_MIN:
            out.append(Check("info", "daglicht", "De gewone foto is helder terwijl de opname volgens de klok ruim voor "
                                                 "zonsopkomst is gemaakt. Controleer de cameraklok."))
    if not ph.orientation and ph.kind == "buiten":
        out.append(Check("warn", "richting", "Gevelrichting niet ingevuld (stap 3, 'Gevel kijkt naar'). Zonder richting "
                                             "komt er geen kompasroos bij dit beeld en geen kanttekening over wind of zon "
                                             "op deze gevel."))
    bag_dirs = [g["dir"] for g in ((prj.house or {}).get("bag") or {}).get("gevels", [])]
    real = [o for o in (ph.orientation or []) if o in protocol.DIRECTIONS]
    if bag_dirs and real and ph.kind == "buiten":
        order = list(protocol.DIRECTIONS)
        def near(a, b):
            d = abs(order.index(a) - order.index(b)) % 8
            return min(d, 8 - d) <= 1
        if not any(near(o, g) for o in real for g in bag_dirs):
            out.append(Check("warn", "richting_bag",
                             f"Gevelrichting {', '.join(real)} komt niet overeen met de buitengevels volgens de BAG "
                             f"({', '.join(bag_dirs)}). Klopt de richting? (Een schuur, uitbouw of tuinmuur kan een "
                             "andere richting hebben.)"))
    if taken and ph.camera_time:
        cam = datetime.fromisoformat(ph.camera_time).strftime("%H:%M")
        nl = taken.astimezone(TZ).strftime("%H:%M")
        if cam != nl:
            out.append(Check("info", "klok", f"Camera toont {cam}; Nederlandse tijd {nl} "
                                             f"(klok: {protocol.CAMERA_CLOCK_OPTIONS.get(prj.camera_clock, prj.camera_clock).lower()})."))

    # deel van het beeld buiten de schaal
    pr = process(img, ph.kind, prj.outdoor_temp, prj.indoor_temp, prj.relative_humidity)
    lo, hi = prj.scale_for(ph)
    below, above = out_of_scale_fraction(pr.temps, lo, hi)
    if below + above > protocol.OUT_OF_SCALE_WARN_FRACTION:
        out.append(Check("warn", "schaal",
                         f"{(below + above) * 100:.0f}% van het beeld valt buiten de schaal "
                         f"({_fmt(lo, 0)}–{_fmt(hi, 0)} °C): {below * 100:.0f}% kouder, {above * 100:.0f}% warmer."))
    return out


def project_checks(prj: Project) -> list[Check]:
    out: list[Check] = []
    if not prj.address.strip():
        out.append(Check("error", "adres", "Vul het adres in."))
    if not [c for c in prj.coaches if c.strip()]:
        out.append(Check("error", "coach", "Vul de naam van de coach(es) in."))
    if prj.outdoor_temp is None:
        out.append(Check("error", "buitentemp", "Vul de gemeten buitentemperatuur in; die is nodig voor de berekening."))
    if prj.indoor_temp is None:
        out.append(Check("warn", "binnentemp", "Vul de binnentemperatuur in."))
    if prj.outdoor_temp is not None and prj.indoor_temp is not None:
        dt = prj.indoor_temp - prj.outdoor_temp
        if dt < protocol.MIN_DELTA_T_K:
            out.append(Check("warn", "deltat",
                             f"Verschil binnen–buiten is {_fmt(dt)} K; het protocol vraagt minimaal "
                             f"{_fmt(protocol.MIN_DELTA_T_K, 0)} K. Verschillen zijn dan minder goed zichtbaar."))
    if not prj.selected_photos:
        out.append(Check("error", "selectie", "Selecteer minstens één beeld voor het rapport."))
    stook = str(prj.checklist.get("stook") or "")
    if stook in ("nee", "kort voor de scan"):
        out.append(Check("warn", "stook", f"Woning vooraf op 20 °C: {stook}. Het temperatuurverschil was mogelijk "
                                          "nog niet stabiel; afwijkingen kunnen kleiner lijken."))
    if prj.outdoor_temp_source == "weerbron":
        out.append(Check("info", "buitentemp_bron", "Buitentemperatuur komt uit de weerbron, niet uit een eigen meting."))
    missing = [label for key, label, _ in protocol.CHECKLIST if prj.checklist.get(key) in (None, "")]
    if missing:
        out.append(Check("warn", "checklist", "Checklist niet volledig: " + ", ".join(missing) + "."))
    days = {p.taken_local.date() for p in prj.selected_photos if p.taken_local}
    if len(days) > 1:
        out.append(Check("warn", "datum", "De geselecteerde beelden zijn op verschillende dagen gemaakt."))
    serials = {p.camera_serial for p in prj.selected_photos if p.camera_serial}
    if len(serials) > 1:
        out.append(Check("info", "camera", "De beelden komen van meer dan één camera."))
    no_text = [p.name for p in prj.selected_photos if not (p.comment.strip() or p.finding)]
    if no_text:
        out.append(Check("warn", "toelichting", f"{len(no_text)} beeld(en) zonder toelichting of bevinding."))
    if prj.scan_date and date.fromisoformat(prj.scan_date).month not in protocol.SEASON_MONTHS:
        out.append(Check("warn", "seizoen", "Scan buiten het scanseizoen (december tot en met februari)."))
    if prj.weather:
        from .weather import assess, deg_to_dir
        a = assess(prj)
        if a.wind_ms is not None and a.wind_ms >= protocol.WEATHER_WIND_FACADE_NOTE_MS:
            richting = f" uit het {deg_to_dir(a.wind_from)}" if a.wind_from is not None else ""
            out.append(Check("warn", "wind",
                             f"Wind tijdens de scan {_fmt(a.wind_ms)} m/s{richting} (weermodel, 10 m hoogte; "
                             f"aandachtsgrens {_fmt(protocol.WEATHER_WIND_FACADE_NOTE_MS, 0)} m/s). Afwijkingen lijken "
                             "kleiner dan ze zijn, vooral aan de windkant. Wees terughoudend met 'geen bijzonderheden' "
                             "en vul bij elk buitenbeeld de gevelrichting in, dan komt de kanttekening bij het juiste beeld."))
        if a.verdict == "ongunstig":
            out.append(Check("warn", "weer", "Ongunstige weersomstandigheden: " + " ".join(a.reasons)))
        elif a.verdict == "redelijk":
            out.append(Check("warn", "weer", "Weersomstandigheden niet ideaal: " + " ".join(a.reasons)))
    else:
        out.append(Check("info", "weer", "Nog geen weergegevens opgehaald (stap 1)."))
    if not prj.conclusion.strip():
        out.append(Check("warn", "conclusie", "De conclusie is nog leeg."))
    return out


def worst(checks: list[Check]) -> str:
    order = {"ok": 0, "info": 1, "warn": 2, "error": 3}
    return max((c.level for c in checks), key=lambda lv: order[lv], default="ok")
