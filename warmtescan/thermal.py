"""Doorrekenen en weergeven van warmtebeelden met een vaste schaal."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import protocol
from .flir import FlirImage
from .thermalmaster import read_thermal
from .palettes import palette

ASSETS = Path(__file__).resolve().parent / "assets"
FONT_REGULAR = ASSETS / "fonts" / "Carlito-Regular.ttf"
FONT_BOLD = ASSETS / "fonts" / "Carlito-Bold.ttf"


@lru_cache(maxsize=32)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_BOLD if bold else FONT_REGULAR), size)


@dataclass
class Processed:
    """Een doorgerekend beeld: temperaturen met de gebruikte parameters."""
    temps: np.ndarray            # °C, (h, w)
    emissivity: float
    reflected_temp: float
    atmospheric_temp: float
    recalculated: bool

    @property
    def median(self) -> float:
        return float(np.nanmedian(self.temps))


def process(img: FlirImage, kind: str, outdoor_temp: float | None, indoor_temp: float | None,
            relative_humidity: float | None = None) -> Processed:
    """Rekent het beeld door. Met RECALCULATE_WITH_PROTOCOL gebruikt het programma de protocol-
    emissiviteit en de gemeten buiten-/binnentemperatuur als gereflecteerde en luchttemperatuur."""
    p = img.params
    if protocol.RECALCULATE_WITH_PROTOCOL:
        ref = indoor_temp if kind == "binnen" else outdoor_temp
        if ref is not None:
            e = protocol.EMISSIVITY
            temps = img.temperatures(emissivity=e, reflected_temp=ref, atmospheric_temp=ref,
                                     relative_humidity=relative_humidity)
            return Processed(temps, e, ref, ref, True)
    temps = img.temperatures()
    return Processed(temps, p.emissivity, p.reflected_temp, p.atmospheric_temp, False)


def guess_kind(img: FlirImage) -> str:
    """Binnen of buiten, op basis van de mediane temperatuur met de camera-instellingen."""
    med = float(np.nanmedian(img.temperatures()))
    return "binnen" if med > protocol.INDOOR_MEDIAN_THRESHOLD else "buiten"


def out_of_scale_fraction(temps: np.ndarray, lo: float, hi: float) -> tuple[float, float]:
    t = temps[np.isfinite(temps)]
    if t.size == 0:
        return 0.0, 0.0
    return float((t < lo).mean()), float((t > hi).mean())


def colorize(temps: np.ndarray, lo: float, hi: float, palette_name: str) -> np.ndarray:
    lut = palette(palette_name)
    n = len(lut)
    x = (temps - lo) / max(hi - lo, 1e-6)
    idx = np.clip(np.nan_to_num(x, nan=0.0) * (n - 1) + 0.5, 0, n - 1).astype(np.int32)
    return lut[idx]


def upscale_temps(temps: np.ndarray, factor: int) -> np.ndarray:
    h, w = temps.shape
    im = Image.fromarray(np.nan_to_num(temps.astype(np.float32), nan=float(np.nanmedian(temps))), mode="F")
    return np.asarray(im.resize((w * factor, h * factor), Image.BICUBIC))


def render(temps: np.ndarray, lo: float, hi: float, palette_name: str, factor: int = 3,
           markers=None, marker_values: bool = False) -> Image.Image:
    """Warmtebeeld als RGB-afbeelding, temperatuur-lineair op een vaste schaal."""
    big = upscale_temps(temps, factor) if factor > 1 else temps
    rgb = Image.fromarray(colorize(big, lo, hi, palette_name), "RGB")
    if markers:
        draw_markers(rgb, markers, temps if marker_values else None)
    return rgb


def marker_temperature(temps: np.ndarray, x: float, y: float, radius: int = 1) -> float:
    """Gemiddelde over een klein vierkant (3x3 pixels) rond een relatieve positie (0..1)."""
    h, w = temps.shape
    cx = int(round(x * (w - 1)))
    cy = int(round(y * (h - 1)))
    sl = temps[max(cy - radius, 0):cy + radius + 1, max(cx - radius, 0):cx + radius + 1]
    return float(np.nanmean(sl))


def draw_markers(img: Image.Image, markers, temps: np.ndarray | None = None) -> None:
    """Genummerde meetpunten: kruis met wit/zwart contour en een nummerlabel."""
    d = ImageDraw.Draw(img)
    W, H = img.size
    s = max(6, int(min(W, H) * 0.028))
    f = font(max(12, int(s * 1.5)), bold=True)
    for i, m in enumerate(markers, start=1):
        x, y = m[0] * (W - 1), m[1] * (H - 1)
        for col, wdt in (((0, 0, 0), 5), ((255, 255, 255), 2)):
            d.line([(x - s, y), (x + s, y)], fill=col, width=wdt)
            d.line([(x, y - s), (x, y + s)], fill=col, width=wdt)
        label = str(i)
        tb = d.textbbox((0, 0), label, font=f)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad = max(3, s // 3)
        bx = x + s * 0.6
        by = y - s * 0.6 - th - 2 * pad
        if bx + tw + 2 * pad > W:
            bx = x - s * 0.6 - tw - 2 * pad
        if by < 0:
            by = y + s * 0.6
        d.rounded_rectangle([bx, by, bx + tw + 2 * pad, by + th + 2 * pad], radius=pad, fill=(20, 24, 28),
                            outline=(255, 255, 255), width=1)
        d.text((bx + pad - tb[0], by + pad - tb[1]), label, font=f, fill=(255, 255, 255))


def colorbar(lo: float, hi: float, palette_name: str, height: int, width: int = 34,
             label_width: int = 64, font_size: int = 22, ticks: int | None = None) -> Image.Image:
    """Verticale kleurschaal met labels in °C (warm boven)."""
    lut = palette(palette_name)
    bar = np.repeat(lut[::-1][:, None, :], width, axis=1)
    bar_img = Image.fromarray(bar, "RGB").resize((width, height), Image.NEAREST)
    out = Image.new("RGB", (width + label_width, height + font_size), (255, 255, 255))
    top = font_size // 2
    out.paste(bar_img, (0, top))
    d = ImageDraw.Draw(out)
    d.rectangle([0, top, width - 1, top + height - 1], outline=(60, 60, 60), width=1)
    f = font(font_size)
    span = hi - lo
    if ticks is None:
        step = 1.0 if span <= 12 else (2.0 if span <= 24 else 5.0)
        if span <= 12 and height < 300:
            step = 2.0
        vals = np.arange(np.ceil(lo / step) * step, hi + 1e-6, step)
    else:
        vals = np.linspace(lo, hi, ticks)
    for v in vals:
        yy = top + (hi - v) / span * (height - 1)
        d.line([(width - 8, yy), (width + 4, yy)], fill=(40, 40, 40), width=2)
        txt = f"{v:.0f}" if abs(v - round(v)) < 1e-6 else f"{v:.1f}"
        txt = txt.replace(".", ",")
        tb = d.textbbox((0, 0), txt, font=f)
        d.text((width + 8, yy - (tb[3] + tb[1]) / 2), txt, font=f, fill=(30, 30, 30))
    return out


def figure(temps: np.ndarray, lo: float, hi: float, palette_name: str, markers, factor: int = 3) -> Image.Image:
    """Warmtebeeld met kleurschaal en eenheid, klaar voor het rapport."""
    ir = render(temps, lo, hi, palette_name, factor=factor, markers=markers)
    fs = max(18, ir.height // 26)
    cb = colorbar(lo, hi, palette_name, height=ir.height - fs, width=max(18, ir.width // 28),
                  label_width=int(fs * 2.6), font_size=fs)
    gap = max(10, ir.width // 60)
    out = Image.new("RGB", (ir.width + gap + cb.width, ir.height + fs), (255, 255, 255))
    out.paste(ir, (0, fs))
    out.paste(cb, (ir.width + gap, fs // 2 + 0))
    d = ImageDraw.Draw(out)
    f = font(fs)
    d.text((ir.width + gap, 0), "°C", font=f, fill=(30, 30, 30))
    return out


class ImageCache:
    """Houdt ingelezen FLIR-beelden in het geheugen (klein: ~150 kB per beeld)."""

    def __init__(self, maxsize: int = 400):
        self._d: dict[str, FlirImage] = {}
        self.maxsize = maxsize

    def get(self, path: Path) -> FlirImage:
        key = str(path)
        if key not in self._d:
            if len(self._d) >= self.maxsize:
                self._d.pop(next(iter(self._d)))
            self._d[key] = read_thermal(path)
        return self._d[key]


# --------------------------------------------------------------------------- #
# Gewone foto met meetpunten (uitlijning via de PiP-gegevens van FLIR)
# --------------------------------------------------------------------------- #

def ir_to_visual(img: FlirImage, x: float, y: float) -> tuple[float, float] | None:
    """Relatieve IR-positie (0..1) -> pixel in de gewone foto.

    Het warmtebeeld beslaat een uitsnede van de gewone foto: breedte = fotobreedte / Real2IR,
    gecentreerd op het fotocentrum plus (OffsetX, OffsetY) fotopixels. Gecontroleerd op vier
    E8xt-bestanden tegen het door de camera/FLIR Tools uitgelijnde beeld (correlatie 0,93-0,99).
    De uitlijning geldt voor de afstand waarop de camera gekalibreerd is (parallax dichtbij)."""
    if img.visual is None or img.pip is None or img.pip.real2ir <= 0:
        return None
    W, H = img.visual.size
    r = img.pip.real2ir
    cx = W / 2 + img.pip.offset_x
    cy = H / 2 + img.pip.offset_y
    return cx + (x - 0.5) * W / r, cy + (y - 0.5) * H / r


def visual_with_markers(img: FlirImage, markers, show_fov: bool = True) -> Image.Image | None:
    if img.visual is None:
        return None
    vis = img.visual.convert("RGB").copy()
    if img.pip is None:
        return vis
    d = ImageDraw.Draw(vis)
    if show_fov:
        a = ir_to_visual(img, 0, 0)
        b = ir_to_visual(img, 1, 1)
        if a and b:
            _dashed_rect(d, a, b, (255, 255, 255), max(1, vis.width // 400))
    rel = []
    for m in markers or []:
        p = ir_to_visual(img, m[0], m[1])
        if p and 0 <= p[0] < vis.width and 0 <= p[1] < vis.height:
            rel.append([p[0] / (vis.width - 1), p[1] / (vis.height - 1)])
        else:
            rel.append(None)
    # nummering behouden: punten buiten de foto overslaan
    W, H = vis.size
    tmp = [(i, r) for i, r in enumerate(rel, start=1) if r is not None]
    _draw_numbered(vis, tmp)
    return vis


def _dashed_rect(d, a, b, color, width):
    x0, y0 = a
    x1, y1 = b
    dash = 10
    for (sx, sy, ex, ey) in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        length = max(abs(ex - sx), abs(ey - sy))
        n = int(length // dash)
        for k in range(0, n, 2):
            t0, t1 = k / max(n, 1), min((k + 1) / max(n, 1), 1)
            d.line([(sx + (ex - sx) * t0, sy + (ey - sy) * t0), (sx + (ex - sx) * t1, sy + (ey - sy) * t1)],
                   fill=color, width=width)


def _draw_numbered(img: Image.Image, numbered):
    """Zoals draw_markers, maar met vaste nummers (sommige punten kunnen ontbreken)."""
    if not numbered:
        return
    # draw_markers nummert 1..n; teken hier per punt met het juiste nummer
    d = ImageDraw.Draw(img)
    W, H = img.size
    s = max(6, int(min(W, H) * 0.028))
    f = font(max(12, int(s * 1.5)), bold=True)
    for num, (rx, ry) in numbered:
        x, y = rx * (W - 1), ry * (H - 1)
        for col, wdt in (((0, 0, 0), 5), ((255, 255, 255), 2)):
            d.line([(x - s, y), (x + s, y)], fill=col, width=wdt)
            d.line([(x, y - s), (x, y + s)], fill=col, width=wdt)
        label = str(num)
        tb = d.textbbox((0, 0), label, font=f)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pad = max(3, s // 3)
        bx = x + s * 0.6
        by = y - s * 0.6 - th - 2 * pad
        if bx + tw + 2 * pad > W:
            bx = x - s * 0.6 - tw - 2 * pad
        if by < 0:
            by = y + s * 0.6
        d.rounded_rectangle([bx, by, bx + tw + 2 * pad, by + th + 2 * pad], radius=pad, fill=(20, 24, 28),
                            outline=(255, 255, 255), width=1)
        d.text((bx + pad - tb[0], by + pad - tb[1]), label, font=f, fill=(255, 255, 255))


def visual_brightness(img: FlirImage) -> float | None:
    if img.visual is None:
        return None
    return float(np.asarray(img.visual.convert("L"), dtype=np.float32).mean())


# --------------------------------------------------------------------------- #
# Kompasroos
# --------------------------------------------------------------------------- #

DIR_DEG = {"N": 0, "NO": 45, "O": 90, "ZO": 135, "Z": 180, "ZW": 225, "W": 270, "NW": 315}


def compass(facing, wind_from_deg: float | None = None, wind_ms: float | None = None,
            size: int = 240, accent=(52, 156, 68)) -> Image.Image:
    """Kompasroos: gemarkeerde gevelrichting(en) en optioneel een windpijl (waar de wind vandaan komt)."""
    import math
    extra = int(size * 0.16) if wind_ms is not None else 0
    img = Image.new("RGB", (size, size + extra), (255, 255, 255))
    d = ImageDraw.Draw(img)
    c = size / 2
    R = size * 0.36
    f = font(int(size * 0.085), bold=True)
    fs = font(int(size * 0.065))
    d.ellipse([c - R, c - R, c + R, c + R], outline=(160, 168, 172), width=2)
    for name, deg in DIR_DEG.items():
        a = math.radians(deg)
        on = name in (facing or [])
        # sector van 45 graden
        if on:
            d.pieslice([c - R, c - R, c + R, c + R], start=deg - 90 - 22.5, end=deg - 90 + 22.5,
                       fill=accent + (0,) if False else accent)
        x = c + math.sin(a) * (R + size * 0.085)
        y = c - math.cos(a) * (R + size * 0.085)
        tb = d.textbbox((0, 0), name, font=f if len(name) == 1 else fs)
        d.text((x - (tb[2] - tb[0]) / 2 - tb[0], y - (tb[3] - tb[1]) / 2 - tb[1]), name,
               font=f if len(name) == 1 else fs, fill=(30, 30, 30) if on or len(name) == 1 else (110, 117, 125))
    d.ellipse([c - R, c - R, c + R, c + R], outline=(110, 117, 125), width=2)
    if wind_from_deg is not None:
        a = math.radians(wind_from_deg)
        # pijl van buiten naar het midden: wind komt uit wind_from_deg
        x0, y0 = c + math.sin(a) * R * 0.95, c - math.cos(a) * R * 0.95
        x1, y1 = c + math.sin(a) * R * 0.15, c - math.cos(a) * R * 0.15
        d.line([(x0, y0), (x1, y1)], fill=(31, 42, 48), width=max(3, size // 45))
        ah = size * 0.07
        for side in (-1, 1):
            b = a + side * math.radians(25)
            d.line([(x1, y1), (x1 + math.sin(b) * ah, y1 - math.cos(b) * ah)], fill=(31, 42, 48),
                   width=max(3, size // 45))
        if wind_ms is not None:
            txt = f"wind {wind_ms:.0f} m/s".replace(".", ",")
            tb = d.textbbox((0, 0), txt, font=fs)
            d.text((c - (tb[2] - tb[0]) / 2 - tb[0], size + extra - (tb[3] - tb[1]) - tb[1] - 6), txt, font=fs,
                   fill=(31, 42, 48))
    return img
