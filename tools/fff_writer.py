"""Schrijft synthetische radiometrische FLIR-JPEG's (alleen voor tests en het demorapport).

Records: RawData (16-bit PNG, FLIR-bytevolgorde), CameraInfo, EmbeddedImage (JPEG), PiP.
"""
import io
import math
import struct
from datetime import datetime, timezone

import numpy as np
from PIL import Image

K = 273.15
# Planck-constanten van een FLIR E-serie-achtige camera (uit een openbaar voorbeeldbestand)
PLANCK = dict(r1=17837.531, b=1450.4, f=1.0, o=-1143.0, r2=0.012332781)
ATM = dict(ata1=0.006569, ata2=0.012620, atb1=-0.002276, atb2=-0.006670, atx=1.9)


def _raw_from_temp(t, p=PLANCK):
    return p["r1"] / (p["r2"] * (np.exp(p["b"] / (np.asarray(t) + K)) - p["f"])) - p["o"]


def _tau(dist, tatm, rh):
    h2o = rh * math.exp(1.5587 + 0.06939 * tatm - 0.00027816 * tatm ** 2 + 0.00000068455 * tatm ** 3)
    d = math.sqrt(dist / 2)
    return ATM["atx"] * math.exp(-d * (ATM["ata1"] + ATM["atb1"] * math.sqrt(h2o))) + \
        (1 - ATM["atx"]) * math.exp(-d * (ATM["ata2"] + ATM["atb2"] * math.sqrt(h2o)))


def temps_to_raw(temps, emissivity, refl, tatm, dist, rh):
    """Voorwaarts model: objecttemperatuur -> ruwe sensorwaarde (inverse van raw2temp, IR-venster = 1)."""
    e = emissivity
    t1 = t2 = _tau(dist, tatm, rh)
    r_obj = _raw_from_temp(temps)
    r_refl = float(_raw_from_temp(refl))
    r_atm = float(_raw_from_temp(tatm))
    raw = e * t1 * t2 * (r_obj + (1 - e) / e * r_refl + (1 - t1) / e / t1 * r_atm + (1 - t2) / e / t1 / t2 * r_atm)
    return np.clip(np.round(raw), 0, 65535).astype(np.uint16)


def _camera_info(emissivity, dist, refl, tatm, rh, model, serial, dt_utc, tz_min, raw_med, raw_rng):
    rec = bytearray(0x480)
    struct.pack_into("<H", rec, 0, 2)
    for off, v in [(0x20, emissivity), (0x24, dist), (0x28, refl + K), (0x2C, tatm + K), (0x30, tatm + K),
                   (0x34, 1.0), (0x3C, rh), (0x58, PLANCK["r1"]), (0x5C, PLANCK["b"]), (0x60, PLANCK["f"]),
                   (0x70, ATM["ata1"]), (0x74, ATM["ata2"]), (0x78, ATM["atb1"]), (0x7C, ATM["atb2"]),
                   (0x80, ATM["atx"]), (0x90, 120 + K), (0x94, -20 + K), (0x1B4, 45.0), (0x30C, PLANCK["r2"])]:
        struct.pack_into("<f", rec, off, v)
    struct.pack_into("<i", rec, 0x308, int(PLANCK["o"]))
    rec[0xD4:0xD4 + len(model)] = model.encode()
    rec[0x104:0x104 + len(serial)] = serial.encode()
    rec[0x114:0x114 + 8] = b"demo-0.1"
    struct.pack_into("<HH", rec, 0x338, raw_med, 0)
    struct.pack_into("<H", rec, 0x33C, raw_rng)
    ts = int(dt_utc.timestamp())
    struct.pack_into("<IIh", rec, 0x384, ts, 0, -tz_min)
    assert len(rec) == 0x480
    return bytes(rec)


def _image_record(width, height, payload):
    hdr = bytearray(0x20)
    struct.pack_into("<HHH", hdr, 0, 2, width, height)
    return bytes(hdr) + payload


def _pip(real2ir=1.0):
    return struct.pack("<f6h", real2ir, 0, 0, 0, 319, 0, 239)


def build_fff(records):
    """records: lijst van (type, bytes). Header en directory big-endian zoals FLIR."""
    n = len(records)
    hdr_len = 0x40
    dir_off = hdr_len
    data_off = dir_off + 32 * n
    out = bytearray(b"FFF\x00" + b"demo".ljust(16, b"\x00"))
    out += struct.pack(">IIII", 100, dir_off, n, n + 1)
    out += b"\x00" * (hdr_len - len(out))
    body = bytearray()
    entries = bytearray()
    off = data_off
    for i, (rtype, data) in enumerate(records):
        entries += struct.pack(">HHIIIIIII", rtype, 1 if rtype != 1 else 3, 100, i + 1, off, len(data), 0, 0, 0)
        body += data
        off += len(data)
    return bytes(out + entries + body)


def write_flir_jpeg(path, temps, visual: Image.Image, main: Image.Image, *, emissivity, refl, tatm=20.0,
                    dist=1.0, rh=0.5, model="FLIR E8xt (demo)", serial="DEMO", dt_utc: datetime, tz_min=60):
    raw = temps_to_raw(temps, emissivity, refl, tatm, dist, rh)
    h, w = raw.shape
    png = io.BytesIO()
    Image.fromarray(raw.byteswap()).save(png, format="PNG")      # FLIR-bytevolgorde
    vis = io.BytesIO()
    visual.convert("RGB").save(vis, format="JPEG", quality=90)
    med = int(np.median(raw))
    rng = int(np.percentile(raw, 99) - np.percentile(raw, 1))
    fff = build_fff([
        (0x01, _image_record(w, h, png.getvalue())),
        (0x20, _camera_info(emissivity, dist, refl, tatm, rh, model, serial, dt_utc, tz_min, med, rng)),
        (0x0E, _image_record(visual.width, visual.height, vis.getvalue())),
        (0x2A, _pip()),
    ])
    chunk = 65000
    parts = [fff[i:i + chunk] for i in range(0, len(fff), chunk)]
    app1 = b""
    for i, part in enumerate(parts):
        payload = b"FLIR\x00\x01" + bytes([i, len(parts) - 1]) + part
        app1 += b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    mj = io.BytesIO()
    main.convert("RGB").save(mj, format="JPEG", quality=90)
    jpg = mj.getvalue()
    with open(path, "wb") as fh:
        fh.write(jpg[:2] + app1 + jpg[2:])
    return raw
