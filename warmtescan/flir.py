"""Lezer voor radiometrische FLIR-JPEG's (R-JPEG, FFF-formaat).

Leest zonder externe programma's (geen ExifTool nodig):
- de ruwe sensorwaarden (RawData-record, PNG/TIFF/ongecomprimeerd)
- de camera-instellingen en Planck-constanten (CameraInfo-record)
- de ingebedde gewone foto (EmbeddedImage-record)
- de uitlijning tussen warmtebeeld en foto (PiP-record)

Recordindeling en offsets volgen de documentatie van ExifTool (FLIR.pm,
Phil Harvey). De omrekening van ruwe waarde naar temperatuur volgt de
methode van FLIR zoals uitgewerkt in Thermimage::raw2temp (G. Tattersall),
inclusief atmosferische transmissie en IR-venster.
"""

from __future__ import annotations

import io
import math
import struct
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image

KELVIN = 273.15

REC_RAWDATA = 0x01
REC_EMBEDDED = 0x0E
REC_CAMERAINFO = 0x20
REC_PALETTE = 0x22
REC_PIP = 0x2A


class FlirFormatError(ValueError):
    """Bestand is geen (bruikbare) radiometrische FLIR-JPEG."""


@dataclass
class CameraParams:
    emissivity: float = 0.95
    object_distance: float = 1.0          # m
    reflected_temp: float = 20.0          # °C
    atmospheric_temp: float = 20.0        # °C
    ir_window_temp: float = 20.0          # °C
    ir_window_transmission: float = 1.0
    relative_humidity: float = 0.5        # fractie 0..1
    planck_r1: float = 0.0
    planck_b: float = 0.0
    planck_f: float = 1.0
    planck_o: float = 0.0
    planck_r2: float = 1.0
    ata1: float = 0.006569
    ata2: float = 0.01262
    atb1: float = -0.002276
    atb2: float = -0.00667
    atx: float = 1.9
    range_min: float = float("nan")       # °C, meetbereik camera
    range_max: float = float("nan")
    camera_model: str = ""
    camera_serial: str = ""
    camera_software: str = ""
    lens_model: str = ""
    field_of_view: float = float("nan")
    raw_value_median: int = 0
    raw_value_range: int = 0
    datetime_utc: datetime | None = None
    tz_offset_min: int = 0                # tijdzone zoals ingesteld op de camera


@dataclass
class PipParams:
    real2ir: float = 1.0
    offset_x: int = 0
    offset_y: int = 0
    x1: int = 0
    x2: int = 0
    y1: int = 0
    y2: int = 0


@dataclass
class FlirImage:
    path: Path
    raw: np.ndarray                       # uint16, (h, w)
    params: CameraParams
    raw_type: str                         # 'PNG', 'TIFF' of 'RAW'
    visual: Image.Image | None = None     # ingebedde gewone foto
    pip: PipParams | None = None
    palette_name: str = ""
    main_image_size: tuple[int, int] = (0, 0)
    warnings: list[str] = field(default_factory=list)

    @property
    def width(self) -> int:
        return int(self.raw.shape[1])

    @property
    def height(self) -> int:
        return int(self.raw.shape[0])

    def temperatures(self, emissivity: float | None = None,
                     reflected_temp: float | None = None,
                     atmospheric_temp: float | None = None,
                     relative_humidity: float | None = None,
                     object_distance: float | None = None) -> np.ndarray:
        """Temperatuur in °C per pixel. Parameters die None zijn, komen uit het bestand."""
        p = self.params
        return raw_to_celsius(
            self.raw.astype(np.float64),
            emissivity=p.emissivity if emissivity is None else emissivity,
            object_distance=p.object_distance if object_distance is None else object_distance,
            reflected_temp=p.reflected_temp if reflected_temp is None else reflected_temp,
            atmospheric_temp=p.atmospheric_temp if atmospheric_temp is None else atmospheric_temp,
            ir_window_temp=p.ir_window_temp,
            ir_window_transmission=p.ir_window_transmission,
            relative_humidity=p.relative_humidity if relative_humidity is None else relative_humidity,
            planck=(p.planck_r1, p.planck_b, p.planck_f, p.planck_o, p.planck_r2),
            atm=(p.ata1, p.ata2, p.atb1, p.atb2, p.atx),
        )


# --------------------------------------------------------------------------- #
# Temperatuurberekening
# --------------------------------------------------------------------------- #

def _raw_from_temp(t_c: float, r1: float, b: float, f: float, o: float, r2: float) -> float:
    return r1 / (r2 * (math.exp(b / (t_c + KELVIN)) - f)) - o


def atmospheric_transmission(distance: float, atmospheric_temp: float, relative_humidity: float,
                             atm: tuple[float, float, float, float, float]) -> float:
    a1, a2, b1, b2, x = atm
    t = atmospheric_temp
    h2o = relative_humidity * math.exp(1.5587 + 0.06939 * t - 0.00027816 * t ** 2 + 0.00000068455 * t ** 3)
    d = math.sqrt(max(distance, 0.0) / 2.0)
    return x * math.exp(-d * (a1 + b1 * math.sqrt(h2o))) + (1 - x) * math.exp(-d * (a2 + b2 * math.sqrt(h2o)))


def raw_to_celsius(raw, *, emissivity, object_distance, reflected_temp, atmospheric_temp,
                   ir_window_temp, ir_window_transmission, relative_humidity, planck, atm):
    """Ruwe sensorwaarde -> objecttemperatuur in °C (methode FLIR / Thermimage::raw2temp)."""
    r1, b, f, o, r2 = planck
    e = float(emissivity)
    irt = float(ir_window_transmission) if ir_window_transmission > 0 else 1.0
    tau1 = atmospheric_transmission(object_distance, atmospheric_temp, relative_humidity, atm)
    tau2 = tau1
    emiss_wind = 1.0 - irt
    refl_wind = 0.0

    raw_refl = _raw_from_temp(reflected_temp, r1, b, f, o, r2)
    raw_atm = _raw_from_temp(atmospheric_temp, r1, b, f, o, r2)
    raw_wind = _raw_from_temp(ir_window_temp, r1, b, f, o, r2)

    raw_refl1_attn = (1 - e) / e * raw_refl
    raw_atm1_attn = (1 - tau1) / e / tau1 * raw_atm
    raw_wind_attn = emiss_wind / e / tau1 / irt * raw_wind
    raw_refl2_attn = refl_wind / e / tau1 / irt * raw_refl
    raw_atm2_attn = (1 - tau2) / e / tau1 / irt / tau2 * raw_atm

    raw_obj = (np.asarray(raw, dtype=np.float64) / e / tau1 / irt / tau2
               - raw_atm1_attn - raw_atm2_attn - raw_wind_attn - raw_refl1_attn - raw_refl2_attn)
    with np.errstate(invalid="ignore", divide="ignore"):
        t = b / np.log(r1 / (r2 * (raw_obj + o)) + f) - KELVIN
    return t


# --------------------------------------------------------------------------- #
# Uitlezen van het bestand
# --------------------------------------------------------------------------- #

def _flir_segments(data: bytes) -> bytes:
    """Voeg alle APP1-segmenten met 'FLIR\\0' samen tot één FFF-blok."""
    if data[:2] != b"\xff\xd8":
        raise FlirFormatError("geen JPEG-bestand")
    pos = 2
    parts: dict[int, bytes] = {}
    n = len(data)
    while pos + 4 <= n:
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker == 0xDA or marker == 0xD9:   # start of scan / einde: geen metadata meer
            break
        seglen = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        seg = data[pos + 4:pos + 2 + seglen]
        if marker == 0xE1 and seg[:5] == b"FLIR\x00" and len(seg) >= 8:
            idx = seg[6]
            parts[idx] = seg[8:]
        pos += 2 + seglen
    if not parts:
        raise FlirFormatError("geen FLIR-meetgegevens in dit bestand (niet radiometrisch)")
    return b"".join(parts[i] for i in sorted(parts))


def _records(fff: bytes) -> dict[int, tuple[int, int]]:
    if fff[:4] not in (b"FFF\x00", b"AFF\x00"):
        raise FlirFormatError("onbekend FLIR-formaat")
    order = ">"
    ver = struct.unpack(">I", fff[0x14:0x18])[0]
    if not 100 <= ver < 200:
        order = "<"
    dir_off, n_entries = struct.unpack(order + "II", fff[0x18:0x20])
    recs: dict[int, tuple[int, int]] = {}
    for i in range(n_entries):
        e = dir_off + 32 * i
        if e + 32 > len(fff):
            break
        rtype = struct.unpack(order + "H", fff[e:e + 2])[0]
        if rtype == 0:
            continue
        off, length = struct.unpack(order + "II", fff[e + 12:e + 20])
        if rtype not in recs and off + length <= len(fff):
            recs[rtype] = (off, length)
    return recs


def _record_order(rec: bytes) -> str:
    """Bytevolgorde per record: het eerste woord hoort 2 te zijn (ExifTool-conventie)."""
    first = struct.unpack("<H", rec[:2])[0]
    return "<" if first < 0x100 else ">"


def _cstr(b: bytes) -> str:
    return b.split(b"\x00", 1)[0].decode("latin-1", "replace").strip()


def _parse_camera_info(rec: bytes) -> CameraParams:
    o = _record_order(rec)

    def f32(off):
        return struct.unpack(o + "f", rec[off:off + 4])[0] if off + 4 <= len(rec) else float("nan")

    def i32(off):
        return struct.unpack(o + "i", rec[off:off + 4])[0] if off + 4 <= len(rec) else 0

    def u16(off):
        return struct.unpack(o + "H", rec[off:off + 2])[0] if off + 2 <= len(rec) else 0

    p = CameraParams()
    p.emissivity = f32(0x20)
    p.object_distance = f32(0x24)
    p.reflected_temp = f32(0x28) - KELVIN
    p.atmospheric_temp = f32(0x2C) - KELVIN
    p.ir_window_temp = f32(0x30) - KELVIN
    p.ir_window_transmission = f32(0x34)
    rh = f32(0x3C)
    p.relative_humidity = rh / 100.0 if rh > 2 else rh
    p.planck_r1 = f32(0x58)
    p.planck_b = f32(0x5C)
    p.planck_f = f32(0x60)
    p.ata1 = f32(0x70)
    p.ata2 = f32(0x74)
    p.atb1 = f32(0x78)
    p.atb2 = f32(0x7C)
    p.atx = f32(0x80)
    p.range_max = f32(0x90) - KELVIN
    p.range_min = f32(0x94) - KELVIN
    p.camera_model = _cstr(rec[0xD4:0xF4])
    p.camera_serial = _cstr(rec[0x104:0x114])
    p.camera_software = _cstr(rec[0x114:0x124])
    p.lens_model = _cstr(rec[0x170:0x190])
    p.field_of_view = f32(0x1B4)
    p.planck_o = float(i32(0x308))
    p.planck_r2 = f32(0x30C)
    p.raw_value_median = u16(0x338)
    p.raw_value_range = u16(0x33C)
    if len(rec) >= 0x384 + 10:
        tm = struct.unpack(o + "I", rec[0x384:0x388])[0]
        ms = struct.unpack(o + "I", rec[0x388:0x38C])[0] & 0xFFFF
        tz = struct.unpack(o + "h", rec[0x38C:0x38E])[0]
        if tm > 0:
            p.datetime_utc = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=tm, milliseconds=ms)
            p.tz_offset_min = -tz
    return p


def _parse_image_record(rec: bytes, swap_png: bool) -> tuple[np.ndarray | Image.Image, str, int, int]:
    o = _record_order(rec)
    w, h = struct.unpack(o + "HH", rec[2:6])
    payload = rec[0x20:]
    if payload[:8] == b"\x89PNG\r\n\x1a\n":
        img = Image.open(io.BytesIO(payload))
        img.load()
        if swap_png and img.mode.startswith("I"):
            arr = np.array(img).astype(np.uint16)
            arr = arr.byteswap()          # FLIR slaat 16-bit PNG in omgekeerde bytevolgorde op
            return arr, "PNG", w, h
        return img, "PNG", w, h
    if payload[:2] in (b"II", b"MM"):
        img = Image.open(io.BytesIO(payload))
        img.load()
        return np.array(img).astype(np.uint16), "TIFF", w, h
    if payload[:2] == b"\xff\xd8":
        img = Image.open(io.BytesIO(payload))
        img.load()
        return img, "JPG", w, h
    # ongecomprimeerd 16-bit
    if len(payload) >= w * h * 2:
        dt = np.dtype(np.uint16).newbyteorder(o)
        arr = np.frombuffer(payload[:w * h * 2], dtype=dt).reshape(h, w).astype(np.uint16)
        return arr, "RAW", w, h
    raise FlirFormatError("onbekend formaat van het warmtebeeld")


def _parse_pip(rec: bytes) -> PipParams | None:
    for o in ("<", ">"):
        if len(rec) < 16:
            return None
        real2ir = struct.unpack(o + "f", rec[0:4])[0]
        if 0.2 < real2ir < 20:
            ox, oy, x1, x2, y1, y2 = struct.unpack(o + "6h", rec[4:16])
            return PipParams(real2ir, ox, oy, x1, x2, y1, y2)
    return None


def _palette_name(rec: bytes) -> str:
    return _cstr(rec[0x50:0x70]) if len(rec) >= 0x70 else ""


def read_flir(path: str | Path, load_visual: bool = True) -> FlirImage:
    path = Path(path)
    data = path.read_bytes()
    fff = _flir_segments(data)
    recs = _records(fff)
    if REC_RAWDATA not in recs:
        raise FlirFormatError("geen ruwe meetwaarden in dit bestand (niet radiometrisch)")
    if REC_CAMERAINFO not in recs:
        raise FlirFormatError("geen camera-instellingen in dit bestand")

    off, ln = recs[REC_CAMERAINFO]
    params = _parse_camera_info(fff[off:off + ln])

    off, ln = recs[REC_RAWDATA]
    raw, raw_type, w, h = _parse_image_record(fff[off:off + ln], swap_png=True)
    if not isinstance(raw, np.ndarray):
        raw = np.array(raw).astype(np.uint16)
    warnings = []
    if raw.shape != (h, w):
        warnings.append(f"afmeting warmtebeeld {raw.shape[1]}x{raw.shape[0]} wijkt af van header {w}x{h}")

    visual = None
    if load_visual and REC_EMBEDDED in recs:
        off, ln = recs[REC_EMBEDDED]
        try:
            v, _, _, _ = _parse_image_record(fff[off:off + ln], swap_png=False)
            if isinstance(v, Image.Image):
                visual = v.convert("RGB")
        except Exception as exc:  # foto is bijzaak; meetdata blijft bruikbaar
            warnings.append(f"gewone foto niet leesbaar: {exc}")

    pip = None
    if REC_PIP in recs:
        off, ln = recs[REC_PIP]
        pip = _parse_pip(fff[off:off + ln])

    pal = ""
    if REC_PALETTE in recs:
        off, ln = recs[REC_PALETTE]
        pal = _palette_name(fff[off:off + ln])

    try:
        with Image.open(io.BytesIO(data)) as im:
            main_size = im.size
    except Exception:
        main_size = (0, 0)

    if not (params.planck_r1 > 0 and params.planck_b > 0):
        raise FlirFormatError("Planck-constanten ontbreken; temperatuur niet te berekenen")

    return FlirImage(path=path, raw=raw, params=params, raw_type=raw_type, visual=visual,
                     pip=pip, palette_name=pal, main_image_size=main_size, warnings=warnings)


def is_flir_jpeg(path: str | Path) -> bool:
    """Snelle check: bevat de JPEG een FLIR-segment?"""
    try:
        with open(path, "rb") as fh:
            head = fh.read(65536 * 2)
        return head[:2] == b"\xff\xd8" and b"FLIR\x00" in head
    except OSError:
        return False
