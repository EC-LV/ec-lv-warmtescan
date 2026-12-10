"""Thermal Master / InfiRay telefooncamera's (bijv. Thermal Master P1): 'IJPEG'-bestanden lezen.

Opbouw, achterhaald uit bestanden van een Thermal Master P1 (Temp Master-app, december 2026):
  APP2  'IJPEG'           kop met o.a. twee datastromen van 160x120 x 16 bit
  APP3  (vele segmenten)  stroom 1: grijsbeeld (YUYV), stroom 2: schijnbare temperatuur per pixel
                          in 1/64 kelvin bij emissiviteit 1  ->  T(°C) = waarde/64 - 273,15
  APP5                    instellingen van de app (eerste waarde: gereflecteerde temperatuur)
  APP9  'Thermal Master'  type en serienummer
  JPEG zelf               het schermbeeld van de app (kleuren, meetpunten, tijdstempel), staand 1080x1440

Gecontroleerd: de temperaturen die de app op het scherm toont, komen tot op enkele tienden van een graad
overeen met stroom 2, omgerekend met de emissiviteit en gereflecteerde temperatuur die in de app stonden.
Andere modellen (P2, P3, InfiRay) gebruiken waarschijnlijk hetzelfde formaat, maar zijn niet getest.

De camera heeft geen gewone camera: er is dus geen foto naast het warmtebeeld.
"""

from __future__ import annotations

import io
import re
import struct
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image

from .flir import CameraParams, FlirFormatError, FlirImage

TZ_NL = ZoneInfo("Europe/Amsterdam")
_LAM = np.linspace(8e-6, 14e-6, 241)            # spectraal bereik ongekoelde microbolometer
_TK = np.linspace(200.0, 420.0, 4401)            # opzoektabel: temperatuur (K) -> bandstraling


def _band_radiance(t_k):
    h, c, k = 6.62607015e-34, 2.99792458e8, 1.380649e-23
    t = np.atleast_1d(np.asarray(t_k, dtype=np.float64))[:, None]
    spec = 2 * h * c ** 2 / _LAM ** 5 / np.expm1(h * c / (_LAM * k * t))
    return np.trapezoid(spec, _LAM, axis=1)


_LK = _band_radiance(_TK)


def apparent_to_object(t_app_c: np.ndarray, emissivity: float, reflected_c: float) -> np.ndarray:
    """Schijnbare temperatuur (emissiviteit 1) omrekenen naar objecttemperatuur, via straling in 8-14 µm."""
    if emissivity >= 0.999:
        return t_app_c
    l_app = np.interp(t_app_c + 273.15, _TK, _LK)
    l_ref = float(np.interp(reflected_c + 273.15, _TK, _LK))
    l_obj = (l_app - (1.0 - emissivity) * l_ref) / emissivity
    return np.interp(l_obj, _LK, _TK) - 273.15


class ApparentTempImage(FlirImage):
    """Warmtebeeld waarvan het bestand al (schijnbare) temperaturen bevat in plaats van ruwe sensorwaarden."""

    def temperatures(self, emissivity=None, reflected_temp=None, atmospheric_temp=None,
                     relative_humidity=None, object_distance=None) -> np.ndarray:
        t_app = self.raw.astype(np.float64) / 64.0 - 273.15
        e = 1.0 if emissivity is None else float(emissivity)
        r = self.params.reflected_temp if reflected_temp is None else float(reflected_temp)
        return apparent_to_object(t_app, e, r)        # afstand: binnen enkele meters verwaarloosbaar


def _segments(data: bytes) -> dict[int, list[bytes]]:
    if data[:2] != b"\xff\xd8":
        raise FlirFormatError("geen JPEG")
    segs: dict[int, list[bytes]] = {}
    i = 2
    while i < len(data) - 4:
        if data[i] != 0xFF:
            break
        m = data[i + 1]
        if m == 0xDA or m == 0xD9:
            break
        ln = struct.unpack(">H", data[i + 2:i + 4])[0]
        segs.setdefault(m, []).append(data[i + 4:i + 2 + ln])
        i += 2 + ln
    return segs


def is_ijpeg(path: str | Path) -> bool:
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
        return head[:2] == b"\xff\xd8" and b"IJPEG\x00" in head
    except OSError:
        return False


def _time_from_name(path: Path) -> datetime | None:
    m = re.search(r"(\d{6})_(\d{6})", path.stem)            # P1_261207_082012_821
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%y%m%d%H%M%S")
    except ValueError:
        return None


def _exif_time(data: bytes) -> datetime | None:
    try:
        with Image.open(io.BytesIO(data)) as im:
            ex = im.getexif()
            v = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)
        return datetime.strptime(str(v), "%Y:%m:%d %H:%M:%S") if v else None
    except Exception:
        return None


def _edges(a: np.ndarray) -> np.ndarray:
    a = a.astype(np.float64)
    gx = np.abs(np.diff(a, axis=1))[:-1, :]
    gy = np.abs(np.diff(a, axis=0))[:, :-1]
    g = gx + gy
    return (g - g.mean()) / (g.std() + 1e-9)


def _orientation(temps: np.ndarray, screen: Image.Image | None) -> int:
    """Aantal kwartslagen (np.rot90) zodat het beeld rechtop staat zoals de gebruiker het zag.

    1) vergelijk de randen met het schermbeeld van de app (staand) -> 1 of 3 kwartslagen;
    2) staat de tijdstempel verticaal langs de rand, dan hield de gebruiker de telefoon dwars.
    """
    k = 1
    if screen is None:
        return k
    small = np.asarray(screen.convert("L").resize((temps.shape[0], temps.shape[1])), dtype=np.float64)
    se = _edges(small)
    scores = {kk: float((_edges(np.rot90(temps, kk)) * se).mean()) for kk in (1, 3)}
    k = max(scores, key=scores.get)
    rgb = np.asarray(screen.convert("RGB"), dtype=np.int16)
    h, w = rgb.shape[:2]
    white = (rgb.min(axis=2) > 225)

    def frac(x0, x1, y0, y1):
        return float(white[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)].mean())

    top_left = frac(0.0, 0.45, 0.0, 0.05)
    right_top = frac(0.95, 1.0, 0.0, 0.45)
    left_bottom = frac(0.0, 0.05, 0.55, 1.0)
    best = max(top_left, right_top, left_bottom)
    if best > 0.01:
        if best == right_top:
            k += 1          # tekst met de bovenkant naar rechts: telefoon was rechtsom gekanteld
        elif best == left_bottom:
            k -= 1
    return k % 4


def read_ijpeg(path: str | Path, load_visual: bool = True) -> ApparentTempImage:
    path = Path(path)
    data = path.read_bytes()
    segs = _segments(data)
    hdr = (segs.get(0xE2) or [b""])[0]
    if b"IJPEG" not in hdr[:16]:
        raise FlirFormatError("geen IJPEG-kop (Thermal Master/InfiRay)")
    payload = b"".join(segs.get(0xE3, []))
    # kop: per datastroom o.a. breedte en hoogte (16 bit, little endian), zie het commentaar bovenaan
    w, h = 160, 120
    m = re.search(rb"\x00\xa0\x00\x78\x00\x10", hdr)
    if m is None:
        dims = re.findall(rb"([\x40-\xff][\x00-\x02])([\x30-\xff][\x00-\x02])\x10\x00", hdr)
        if dims:
            w = int.from_bytes(dims[0][0], "little")
            h = int.from_bytes(dims[0][1], "little")
    n = w * h
    if len(payload) < 4 * n:
        raise FlirFormatError("te weinig meetgegevens in dit bestand")
    arr = np.frombuffer(payload[:4 * n], dtype="<u2")
    raw = arr[n:2 * n].reshape(h, w)
    t = raw / 64.0 - 273.15
    if not (-60 < float(np.median(t)) < 200):
        raise FlirFormatError("meetgegevens niet herkend (onverwacht bereik)")

    screen = None
    try:
        screen = Image.open(io.BytesIO(data))
        screen.load()
    except Exception:
        screen = None
    k = _orientation(t, screen)
    raw = np.ascontiguousarray(np.rot90(raw, k)).astype(np.uint16)

    p = CameraParams(emissivity=1.0, object_distance=1.0)
    app5 = (segs.get(0xE5) or [b""])[0]
    if len(app5) >= 4:
        refl = struct.unpack("<f", app5[:4])[0]
        if -40 < refl < 80:
            p.reflected_temp = float(refl)
    info = (segs.get(0xE9) or [b""])[0]
    strings = [s.decode("ascii", "replace") for s in re.findall(rb"[ -~]{6,}", info)]
    p.camera_model = "Thermal Master " + (path.stem.split("_")[0] if path.stem[:1].isalpha() else "")
    p.camera_model = p.camera_model.strip()
    serial = next((s for s in strings if re.fullmatch(r"[A-Z0-9]{12,24}", s.strip())), "")
    p.camera_serial = serial.strip()
    p.camera_software = next((s.split("=")[-1].strip() for s in strings if "=" in s), "")
    p.field_of_view = float("nan")
    p.raw_value_median = int(np.median(raw))
    p.raw_value_range = int(raw.max()) - int(raw.min())
    local = _time_from_name(path) or _exif_time(data)
    if local is not None:                                    # telefoontijd = Nederlandse tijd
        aware = local.replace(tzinfo=TZ_NL)
        off = int(aware.utcoffset().total_seconds() // 60)
        p.datetime_utc = (local - (aware.utcoffset())).replace(tzinfo=None)
        p.tz_offset_min = off
    img = ApparentTempImage(path=path, raw=raw, params=p, raw_type="IJPEG", visual=None, pip=None,
                            palette_name="", main_image_size=screen.size if screen else (0, 0))
    img.warnings.append("telefooncamera zonder gewone foto")
    return img


def is_phone_camera(model: str) -> bool:
    """Telefooncamera's lopen op de telefoonklok (Nederlandse tijd, met zomertijd)."""
    return (model or "").startswith("Thermal Master")


def read_thermal(path: str | Path, load_visual: bool = True) -> FlirImage:
    """Lees een warmtebeeld: FLIR (R-JPEG) of Thermal Master/InfiRay (IJPEG)."""
    from .flir import is_flir_jpeg, read_flir
    if is_flir_jpeg(path):
        return read_flir(path, load_visual=load_visual)
    if is_ijpeg(path):
        return read_ijpeg(path, load_visual=load_visual)
    raise FlirFormatError("geen warmtebeeld (FLIR of Thermal Master)")


def is_thermal_jpeg(path: str | Path) -> bool:
    from .flir import is_flir_jpeg
    return is_flir_jpeg(path) or is_ijpeg(path)
