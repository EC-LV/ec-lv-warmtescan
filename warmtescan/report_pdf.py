"""Rapport als PDF (reportlab), met ingebed lettertype zodat het overal hetzelfde oogt."""

from __future__ import annotations

import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, Image, KeepTogether,
                                NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

from . import texts
from .palettes import palette
from .report_data import ReportData, fmt_num
from . import branding
from .thermal import ASSETS

GREEN = colors.HexColor("#349C44")
INK = colors.HexColor("#1F2A30")
MUTED = colors.HexColor("#5F6B73")
RULE = colors.HexColor("#D3DBD6")
TINT = colors.HexColor("#EEF5EF")
WARN = colors.HexColor("#9A6400")

VERDICTS = {"gunstig": ("Gunstige omstandigheden", (46, 125, 50)),
            "redelijk": ("Redelijke omstandigheden", (198, 135, 0)),
            "ongunstig": ("Ongunstige omstandigheden", (179, 38, 30))}

PAGE_W, PAGE_H = A4
MARGIN_X = 18 * mm
TOP = 30 * mm
BOTTOM = 20 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

_fonts_done = False


def _register_fonts():
    global _fonts_done
    if _fonts_done:
        return
    f = ASSETS / "fonts"
    pdfmetrics.registerFont(TTFont("Carlito", str(f / "Carlito-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("Carlito-Bold", str(f / "Carlito-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Carlito-Italic", str(f / "Carlito-Italic.ttf")))
    pdfmetrics.registerFont(TTFont("Carlito-BoldItalic", str(f / "Carlito-BoldItalic.ttf")))
    pdfmetrics.registerFontFamily("Carlito", normal="Carlito", bold="Carlito-Bold", italic="Carlito-Italic",
                                  boldItalic="Carlito-BoldItalic")
    _fonts_done = True


def _styles(k: float = 1.0):
    s = {}
    s["body"] = ParagraphStyle("body", fontName="Carlito", fontSize=10.5 * k, leading=14.5 * k, textColor=INK, spaceAfter=6)
    s["body_s"] = ParagraphStyle("body_s", parent=s["body"], fontSize=10 * k, leading=12.8 * k, spaceAfter=3)
    s["body_i"] = ParagraphStyle("body_i", parent=s["body"], fontSize=10 * k, leading=13 * k, spaceAfter=3, leftIndent=4 * mm)
    s["small_i"] = ParagraphStyle("small_i", parent=s["body"], fontSize=8.5 * k, leading=11 * k, spaceAfter=1,
                                  textColor=MUTED, leftIndent=4 * mm)
    s["body_t"] = ParagraphStyle("body_t", parent=s["body"], fontSize=10 * k, leading=13 * k, spaceAfter=3)
    s["small"] = ParagraphStyle("small", parent=s["body"], fontSize=8.5 * k, leading=11 * k, spaceAfter=0, textColor=MUTED)
    s["tiny"] = ParagraphStyle("tiny", parent=s["body"], fontSize=7.5 * k, leading=9.5 * k, spaceAfter=0)
    s["h1"] = ParagraphStyle("h1", parent=s["body"], fontName="Carlito-Bold", fontSize=20 * k, leading=24 * k,
                             spaceBefore=0, spaceAfter=10, textColor=INK)
    s["h2"] = ParagraphStyle("h2", parent=s["body"], fontName="Carlito-Bold", fontSize=13.5 * k, leading=17 * k,
                             spaceBefore=10, spaceAfter=4, textColor=GREEN)
    s["h3"] = ParagraphStyle("h3", parent=s["body"], fontName="Carlito-Bold", fontSize=10.5 * k, leading=14 * k,
                             spaceBefore=4, spaceAfter=1)
    s["cover_title"] = ParagraphStyle("ct", parent=s["body"], fontName="Carlito-Bold", fontSize=38 * k, leading=42 * k,
                                      textColor=INK, spaceAfter=6)
    s["cover_addr"] = ParagraphStyle("ca", parent=s["body"], fontName="Carlito-Bold", fontSize=19 * k, leading=23 * k,
                                     spaceAfter=2)
    s["cover_meta"] = ParagraphStyle("cm", parent=s["body"], fontSize=12 * k, leading=16 * k, textColor=MUTED, spaceAfter=0)
    s["block_title"] = ParagraphStyle("bt", parent=s["body"], fontName="Carlito-Bold", fontSize=12.5 * k, leading=15 * k,
                                      spaceAfter=0)
    s["cell"] = ParagraphStyle("cell", parent=s["body"], fontSize=9.5 * k, leading=12.5 * k, spaceAfter=0)
    s["cell_b"] = ParagraphStyle("cellb", parent=s["cell"], fontName="Carlito-Bold")
    s["label"] = ParagraphStyle("label", parent=s["body"], fontName="Carlito-Bold", fontSize=8.5 * k, leading=10 * k,
                                textColor=GREEN, spaceAfter=1.5)
    s["right"] = ParagraphStyle("right", parent=s["small"], alignment=TA_RIGHT)
    s["left"] = ParagraphStyle("left", parent=s["small"], alignment=TA_LEFT)
    return s


def _esc(t: str) -> str:
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


LARGE_SCALE = 1.25     # 'grote letter': alle tekst 25% groter, één beeld per pagina
_K = 1.0


class Chip(Flowable):
    """Gekleurd label voor een beoordeling."""

    def __init__(self, text, rgb, font_size=8.5):
        super().__init__()
        self.text = text
        self.color = colors.Color(*[c / 255 for c in rgb])
        self.fs = font_size * _K
        self.w = pdfmetrics.stringWidth(text, "Carlito-Bold", self.fs) + 10
        self.h = self.fs + 6

    def wrap(self, aw, ah):
        return self.w, self.h

    def drawOn(self, canv, x, y, _sW=0):
        # rechts uitlijnen binnen beschikbare breedte
        return super().drawOn(canv, x, y, _sW)

    def draw(self):
        c = self.canv
        c.setFillColor(self.color)
        c.roundRect(0, 0, self.w, self.h, 3, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Carlito-Bold", self.fs)
        c.drawString(5, 3.2 + 0.05 * self.fs, self.text)


class PaletteStrip(Flowable):
    """Dunne kleurstrook in het rapportpalet (koud -> warm)."""

    def __init__(self, palette_name, width, height=3.2 * mm):
        super().__init__()
        self.lut = palette(palette_name)
        self.width = width
        self.height = height

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        c = self.canv
        n = len(self.lut)
        step = self.width / n
        for i, (r, g, b) in enumerate(self.lut):
            c.setFillColorRGB(r / 255, g / 255, b / 255)
            c.rect(i * step, 0, step + 0.3, self.height, stroke=0, fill=1)


class _NumberedCanvas(rl_canvas.Canvas):
    """Twee keer tekenen zodat 'pagina x van y' klopt."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont("Carlito", 8)
            self.setFillColor(MUTED)
            self.drawRightString(PAGE_W - MARGIN_X, 11 * mm, f"pagina {self._pageNumber} van {total}")
            super().showPage()
        super().save()


def _header_footer(data: ReportData, cover: bool):
    lg = branding.logo()
    logo = str(lg) if lg else None

    def draw(c, doc):
        c.saveState()
        if not cover:
            if logo:
                c.drawImage(logo, MARGIN_X, PAGE_H - 19 * mm, width=38 * mm, height=38 * mm * 64 / 282, mask="auto")
            else:
                c.setFont("Carlito-Bold", 9.5)
                c.setFillColor(INK)
                c.drawString(MARGIN_X, PAGE_H - 13.2 * mm, branding.ORG_NAME)
            c.setFont("Carlito-Bold", 9.5)
            c.setFillColor(INK)
            c.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 13.2 * mm, f"Warmtescan {data.address}")
            c.setFont("Carlito", 9)
            c.setFillColor(MUTED)
            c.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 17.6 * mm, data.date_text)
            c.setStrokeColor(GREEN)
            c.setLineWidth(1.2)
            c.line(MARGIN_X, PAGE_H - 22 * mm, PAGE_W - MARGIN_X, PAGE_H - 22 * mm)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        c.line(MARGIN_X, 15 * mm, PAGE_W - MARGIN_X, 15 * mm)
        c.setFont("Carlito", 8)
        c.setFillColor(MUTED)
        c.drawString(MARGIN_X, 11 * mm, data.footer)
        c.restoreState()

    return draw


def _cond_table(data: ReportData, st) -> Table:
    rows = [[Paragraph(_esc(k), st["cell"]), Paragraph(_esc(v), st["cell_b"])] for k, v in data.conditions]
    t = Table(rows, colWidths=[62 * mm, CONTENT_W - 62 * mm])
    t.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


def _counts_row(data: ReportData, st):
    if not data.counts:
        return None
    cells = []
    for label, n, rgb in data.counts:
        cells.append(Table([[Chip(f"{n}×", rgb, 10), Paragraph(_esc(label), st["cell"])]],
                           colWidths=[13 * mm, None],
                           style=[("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    return Table([cells], colWidths=[CONTENT_W / len(cells)] * len(cells),
                 style=[("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")])


CAUTION_BG = colors.HexColor("#FFF4E0")
CAUTION_LINE = colors.HexColor("#E0A030")


def _caution_box(lines: list[str], st, title: str | None = "Let op bij deze scan") -> Table:
    """Opvallend kader met kanttekeningen die alleen voor deze scan gelden."""
    cell = []
    if title:
        cell.append(Paragraph(f"<b>{_esc(title.upper())}</b>", st["label"].clone("label_warn", textColor=WARN)))
    if len(lines) == 1 and not title:
        cell.append(Paragraph(f"<b>Let op:</b> {_esc(lines[0])}", st["body"]))
    else:
        cell += [Paragraph("• " + _esc(t), st["body"]) for t in lines]
    t = Table([[cell]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), CAUTION_BG),
                           ("LINEBEFORE", (0, 0), (0, -1), 3, CAUTION_LINE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 4 * mm),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.5 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5 * mm)]))
    return t


def _overview_table(data: ReportData, st) -> Table:
    head = [Paragraph("<b>Nr</b>", st["cell"]), Paragraph("<b>Plek</b>", st["cell"]),
            Paragraph("<b>Bevinding</b>", st["cell"]), Paragraph("<b>Beoordeling</b>", st["cell"])]
    rows = [head]
    for b in data.blocks:
        chip = Chip(b.assessment[0], b.assessment[2]) if b.assessment else Paragraph("–", st["cell"])
        rows.append([Paragraph(str(b.number), st["cell"]), Paragraph(_esc(b.title), st["cell"]),
                     Paragraph(_esc(b.finding_name or "–"), st["cell"]), chip])
    t = Table(rows, colWidths=[10 * mm, 62 * mm, 58 * mm, CONTENT_W - 130 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


BLOCK_PAD = 3.5 * mm
INNER_W = CONTENT_W - 2 * BLOCK_PAD


BODY_H = PAGE_H - TOP - BOTTOM
PAIR_GAP = 4 * mm
FIG_MAX_RATIO = 0.80                      # hoogte/breedte; staande beelden worden smaller in plaats van hoger
FIG_WIDTHS = (90 * mm, 84 * mm, 78 * mm, 72 * mm)   # zo nodig iets kleiner, zodat twee beelden op een pagina passen


def _height(fl) -> float:
    """Hoogte van een flowable (ook KeepTogether) bij de volle tekstbreedte."""
    parts = getattr(fl, "_content", None) or [fl]
    return sum(c.wrap(CONTENT_W, BODY_H)[1] for c in parts)


def _photo_block(b, st, fig_w=None):
    large = _K > 1
    fig_w = 150 * mm if large else (fig_w or FIG_WIDTHS[0])
    fig_h = fig_w * b.figure_size[1] / b.figure_size[0]
    img_w = fig_w
    if fig_h > fig_w * FIG_MAX_RATIO:          # staand beeld (telefooncamera): niet hoger dan een liggend beeld
        fig_h = fig_w * FIG_MAX_RATIO
        img_w = fig_h * b.figure_size[0] / b.figure_size[1]
    right_w = INNER_W if large else INNER_W - fig_w - 5 * mm
    fig = Image(io.BytesIO(b.figure_png), width=img_w, height=fig_h)
    right = []
    if b.visual_jpg:
        vw = 68 * mm if large else min(right_w, 62 * mm * fig_w / FIG_WIDTHS[0])
        vh = vw * b.visual_size[1] / b.visual_size[0]
        right.append(Image(io.BytesIO(b.visual_jpg), width=vw, height=vh, hAlign="LEFT"))
        right.append(Spacer(1, 2 * mm))
    has_ref = any(m[2] is not None for m in b.markers)
    comp_w = 16 * mm if b.compass_png else 0
    comp_w = 26 * mm if (large and b.compass_png) else comp_w
    tab_w = (INNER_W - 68 * mm - 5 * mm if large else min(right_w, 62 * mm)) - comp_w - (2 * mm if comp_w else 0)
    lower = []
    if b.markers:
        hdr = [Paragraph("<b>Punt</b>", st["small"]), Paragraph("<b>Temp.</b>", st["right"])]
        if has_ref:
            hdr.append(Paragraph("<b>t.o.v. ref.</b>", st["right"]))
        rows = [hdr]
        for n, t, delta, is_ref in b.markers:
            row = [Paragraph(f"{n}" + (" (ref.)" if is_ref else ""), st["small"]),
                   Paragraph("" if t != t else f"{fmt_num(t)} °C", st["right"])]
            if has_ref:
                row.append(Paragraph("" if delta is None else f"{'+' if delta >= 0 else '−'}{fmt_num(abs(delta))} °C",
                                     st["right"]))
            rows.append(row)
        cw = [tab_w * 0.4, tab_w * 0.3, tab_w * 0.3] if has_ref else [tab_w * 0.55, tab_w * 0.45]
        mt = Table(rows, colWidths=cw)
        mt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.5, MUTED),
                                ("LINEBELOW", (0, 1), (-1, -1), 0.3, RULE),
                                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 0.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 0.6)]))
        lower.append(mt)
    if b.compass_png or lower:
        cimg = Image(io.BytesIO(b.compass_png), width=comp_w, height=comp_w * _png_ratio(b.compass_png)) \
            if b.compass_png else ""
        lt = Table([[lower or "", cimg]], colWidths=[tab_w + (2 * mm if comp_w else 0), comp_w or 0.1])
        lt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
        right.append(lt)
    if large:
        # grote letter: warmtebeeld over de volle breedte, daaronder foto naast meetpunten en kompas
        vis = right[0] if b.visual_jpg else ""
        rest = right[2:] if b.visual_jpg else right
        row2 = Table([[vis, rest]], colWidths=[68 * mm, INNER_W - 68 * mm])
        row2.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("LEFTPADDING", (1, 0), (1, 0), 5 * mm)]))
        imgs = Table([[fig], [Spacer(1, 3 * mm)], [row2]], colWidths=[INNER_W])
        imgs.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                  ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    else:
        imgs = Table([[fig, right]], colWidths=[fig_w + 5 * mm, right_w])
        imgs.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))

    chip = Chip(b.assessment[0], b.assessment[2], 9) if b.assessment else Spacer(1, 1)
    head = Table([[Paragraph(f"<font color='#349C44'>Beeld {b.number}</font>&nbsp;&nbsp;{_esc(b.title)}",
                             st["block_title"]), chip]],
                 colWidths=[INNER_W - 50 * mm, 50 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                              ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    top = [head, Paragraph(_esc(b.subtitle), st["small"]), Spacer(1, 2 * mm), imgs]
    txt = [Paragraph("TOELICHTING", st["label"])]
    if b.finding_name:
        txt.append(Paragraph(f"<b>Bevinding:</b> {_esc(b.finding_name)}", st["body_i"]))
    if b.comment:
        txt.append(Paragraph(_esc(b.comment), st["body_i"]))
    if b.advice:
        txt.append(Paragraph(f"<b>Advies:</b> {_esc(b.advice)}", st["body_i"]))
    for lab, note in b.weather_notes:
        txt.append(Paragraph(f"<i>{_esc(lab)}{_esc(note)}</i>", st["small_i"]))
    if len(txt) == 1:
        txt.append(Paragraph("–", st["body_i"]))
    tbox = Table([[txt]], colWidths=[INNER_W])
    tbox.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("LEFTPADDING", (0, 0), (-1, -1), 3 * mm),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm), ("TOPPADDING", (0, 0), (-1, -1), 2.5 * mm),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 0.5 * mm)]))
    frame = Table([[top], [tbox]], colWidths=[CONTENT_W])
    frame.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, RULE),
                               ("LEFTPADDING", (0, 0), (-1, -1), BLOCK_PAD), ("RIGHTPADDING", (0, 0), (-1, -1), BLOCK_PAD),
                               ("TOPPADDING", (0, 0), (-1, 0), BLOCK_PAD), ("BOTTOMPADDING", (0, 0), (-1, 0), 2.5 * mm),
                               ("TOPPADDING", (0, 1), (-1, 1), 0), ("BOTTOMPADDING", (0, 1), (-1, 1), BLOCK_PAD)]))
    return KeepTogether([frame])


def _png_ratio(png: bytes) -> float:
    from PIL import Image as PILImage
    with PILImage.open(io.BytesIO(png)) as im:
        return im.height / im.width


def _appendix(data: ReportData, st):
    out = [Paragraph("Technische bijlage", st["h1"]),
           Paragraph("Deze gegevens zijn bedoeld voor de energiecoaches en voor wie het rapport later wil "
                     "nagaan. Alle temperaturen in dit rapport zijn door het programma opnieuw berekend uit de "
                     "ruwe meetwaarden van de camera, met de instellingen uit het protocol.", st["body"])]
    first = data.blocks[0] if data.blocks else None
    if first:
        cam = first.camera
        out.append(Paragraph(
            f"Camera: {_esc(cam['model'])} (serienummer {_esc(cam['serial'] or '–')}), warmtebeeld "
            f"{cam['resolution']} pixels. Kleurenpalet: {_esc(data.palette)}, temperatuur-lineair. "
            f"Kleurschaal buiten {fmt_num(data.scale_outdoor[0], 0)}–{fmt_num(data.scale_outdoor[1], 0)} °C, "
            f"binnen {fmt_num(data.scale_indoor[0], 0)}–{fmt_num(data.scale_indoor[1], 0)} °C.", st["body"]))
    if data.deviations:
        out.append(Paragraph("<b>Afwijkingen van het protocol:</b> " + _esc(" ".join(data.deviations)), st["body"]))
    head = ["Nr", "Bestand", "Tijd", "Camera ε / T<sub>refl</sub>", "Gebruikt ε / T<sub>refl</sub>", "Opmerkingen"]
    rows = [[Paragraph(f"<b>{h}</b>", st["tiny"]) for h in head]]
    for b in data.blocks:
        u, c = b.used, b.camera
        notes = " ".join(ch.text for ch in b.checks) or "–"
        tl = b.photo.taken_local
        rows.append([Paragraph(str(b.number), st["tiny"]), Paragraph(_esc(b.photo.name), st["tiny"]),
                     Paragraph(f"{tl:%H:%M:%S}" if tl else "–", st["tiny"]),
                     Paragraph(f"{fmt_num(c['emissivity'], 2)} / {fmt_num(c['reflected'])} °C", st["tiny"]),
                     Paragraph(f"{fmt_num(u['emissivity'], 2)} / {fmt_num(u['reflected'])} °C", st["tiny"]),
                     Paragraph(_esc(notes), st["tiny"])])
    t = Table(rows, colWidths=[8 * mm, 24 * mm, 15 * mm, 27 * mm, 27 * mm, CONTENT_W - 101 * mm], repeatRows=1)
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.8, INK), ("LINEBELOW", (0, 1), (-1, -1), 0.3, RULE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                           ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    out.append(t)
    if data.project_checks:
        out.append(Spacer(1, 4 * mm))
        out.append(Paragraph("<b>Opmerkingen bij de meting</b>", st["body"]))
        for ch in data.project_checks:
            out.append(Paragraph("• " + _esc(ch.text), st["small"]))
    if data.sources:
        out.append(Spacer(1, 4 * mm))
        out.append(Paragraph("<b>Bronnen</b>", st["body"]))
        for src in data.sources:
            out.append(Paragraph("• " + _esc(src), st["small"]))
    out.append(Spacer(1, 4 * mm))
    out.append(Paragraph(
        f"Rapport gemaakt op {data.generated:%d-%m-%Y om %H:%M} met {_esc(data.footer)}. " + _esc(data.method_text), st["small"]))
    return out


def write_pdf(data: ReportData, path: Path, progress=None) -> Path:
    _register_fonts()
    k = LARGE_SCALE if getattr(data.project, "large_print", False) else 1.0
    st = _styles(k)
    global _K
    _K = k
    path = Path(path)
    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=TOP,
                          bottomMargin=BOTTOM, title=f"Warmtescan {data.address}", author=data.coaches,
                          subject=f"Warmtescan {data.address}, {data.date_text}", creator=data.footer)
    cover_frame = Frame(MARGIN_X, BOTTOM, CONTENT_W, PAGE_H - BOTTOM - 18 * mm, id="cover", leftPadding=0,
                        rightPadding=0, topPadding=0, bottomPadding=0)
    body_frame = Frame(MARGIN_X, BOTTOM, CONTENT_W, PAGE_H - TOP - BOTTOM, id="body", leftPadding=0,
                       rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[cover_frame], onPage=_header_footer(data, cover=True)),
        PageTemplate(id="body", frames=[body_frame], onPage=_header_footer(data, cover=False)),
    ])

    story = []
    # ----- voorblad
    logo_w = 70 * mm
    lg = branding.logo()
    story += [Image(str(lg), width=logo_w, height=logo_w * 64 / 282, hAlign="LEFT") if lg
              else Paragraph(f"<b>{branding.ORG_NAME}</b>", st["h2"]),
              Spacer(1, 20 * mm),
              Paragraph(texts.REPORT_TITLE, st["cover_title"]),
              PaletteStrip(data.palette, CONTENT_W),
              Spacer(1, 7 * mm)]
    left = [Paragraph(_esc(data.address), st["cover_addr"]), Paragraph(_esc(data.place), st["cover_meta"]),
            Spacer(1, 3 * mm), Paragraph(_esc(data.date_text.capitalize()), st["cover_meta"])]
    if data.resident:
        left.append(Paragraph("Voor: " + _esc(data.resident), st["cover_meta"]))
    left.append(Paragraph("Energiecoaches: " + _esc(data.coaches), st["cover_meta"]))
    if data.house_rows:
        left.append(Spacer(1, 6 * mm))
        hr = Table([[Paragraph(_esc(k), st["cell"]), Paragraph(_esc(v), st["cell_b"])] for k, v in data.house_rows],
                   colWidths=[30 * mm, 60 * mm])
        hr.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]))
        left.append(hr)
    if data.aerial_jpg:
        aw = 72 * mm
        right_col = [Image(io.BytesIO(data.aerial_jpg), width=aw, height=aw),
                     Paragraph("Luchtfoto van uw woning met de buitengevels", st["small"])]
        cover = Table([[left, right_col]], colWidths=[CONTENT_W - aw - 6 * mm, aw + 6 * mm])
        cover.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("ALIGN", (1, 0), (1, 0), "RIGHT")]))
        story.append(cover)
    else:
        story += left
    cr = _counts_row(data, st)
    if cr is not None:
        story += [Spacer(1, 12 * mm), Paragraph(f"Beoordeling van {len(data.blocks)} warmtebeelden", st["h2"]),
                  Spacer(1, 1.5 * mm), cr]
    if data.caution_level:          # alleen bij omstandigheden, niet bij een opmerking over de camera
        msg = ("De omstandigheden tijdens deze scan waren ongunstig." if data.caution_level == "ongunstig"
               else "De omstandigheden tijdens deze scan waren niet overal ideaal.")
        story += [Spacer(1, 6 * mm), _caution_box([msg + " Lees de kanttekeningen bij de samenvatting."], st,
                                                  title=None)]
    story += [NextPageTemplate("body"), PageBreak()]

    # ----- meetomstandigheden en weer
    story += [Paragraph("Meetomstandigheden", st["h1"]), _cond_table(data, st)]
    w = data.weather
    if w is not None:
        story.append(Paragraph("Weer tijdens de scan", st["h2"]))
        if w.verdict != "onbekend":
            label, rgb = VERDICTS[w.verdict]
            story += [Chip(label, rgb, 10), Spacer(1, 2 * mm)]
            wt = Table([[Paragraph(_esc(k), st["cell"]), Paragraph(_esc(v), st["cell_b"])] for k, v in w.summary],
                       colWidths=[62 * mm, CONTENT_W - 62 * mm])
            wt.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.5, RULE), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
            story += [wt, Spacer(1, 2 * mm)]
        story += [Paragraph("• " + _esc(r), st["body"]) for r in w.reasons]
        if data.weather_source:
            story.append(Paragraph(f"Weergegevens: {_esc(data.weather_source)}, voor {_esc(data.place or 'de gemeente')} "
                                   "(modelwaarden, geen meting bij de woning).", st["small"]))
    story.append(PageBreak())

    # ----- inleiding, samenvatting, overzicht
    story.append(Paragraph("Inleiding", st["h1"]))
    story += [Paragraph(_esc(p), st["body"]) for p in data.intro]
    story.append(Paragraph("Samenvatting en advies", st["h2"]))
    if data.cautions:
        story += [_caution_box(data.cautions, st), Spacer(1, 3 * mm)]
    if data.conclusion:
        story += [Paragraph(_esc(p), st["body"]) for p in data.conclusion.split("\n\n")]
    if data.advice_summary:
        story.append(Paragraph("<b>Advies</b>", st["body"]))
        story += [Paragraph(_esc(p), st["body"]) for p in data.advice_summary.split("\n\n")]
    story += [CondPageBreak(60 * mm), Paragraph("Overzicht van de beelden", st["h2"]), _overview_table(data, st),
              PageBreak()]

    # ----- uitleg
    story.append(Paragraph(texts.HOW_TO_READ_TITLE, st["h1"]))
    for h, body in data.how_to_read:
        story += [Paragraph(_esc(h), st["h3"]), Paragraph(_esc(body), st["body_s"])]
    story.append(Paragraph(texts.PITFALLS_TITLE, st["h2"]))
    for h, body in data.pitfalls:
        story += [Paragraph(_esc(h), st["h3"]), Paragraph(_esc(body), st["body_s"])]
    story.append(Paragraph(texts.LIMITS_TITLE, st["h2"]))
    story += [Paragraph("• " + _esc(p), st["body_s"]) for p in data.limits]
    story.append(PageBreak())

    # ----- beelden, twee per pagina (één per pagina bij grote letter)
    blocks = data.blocks
    if _K > 1:
        for i, b in enumerate(blocks):
            if progress:
                progress(i, len(blocks), f"PDF: beeld {b.number}")
            story += [_photo_block(b, st), PageBreak()]
    else:
        for i in range(0, len(blocks), 2):
            if progress:
                progress(i, len(blocks), f"PDF: beeld {blocks[i].number}")
            pair = blocks[i:i + 2]
            chosen = None
            for fw in FIG_WIDTHS:
                flows = [_photo_block(b, st, fw) for b in pair]
                h = sum(_height(f) for f in flows) + PAIR_GAP * (len(flows) - 1)
                if h <= BODY_H - 2 * mm:
                    chosen = flows
                    break
            if chosen is None:                 # past echt niet: elk beeld op een eigen pagina
                for f in flows:
                    story += [f, PageBreak()]
                continue
            story.append(chosen[0])
            if len(chosen) == 2:
                story += [Spacer(1, PAIR_GAP), chosen[1]]
            story.append(PageBreak())
    story += _appendix(data, st)
    doc.build(story, canvasmaker=_NumberedCanvas)
    return path
