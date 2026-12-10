"""Rapport als Word-bestand (python-docx), zelfde inhoud en volgorde als de PDF.

Lettertype Calibri: op Windows aanwezig en maatvast gelijk aan Carlito in de PDF.
"""

from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from . import texts
from .palettes import palette
from .report_data import ReportData, fmt_num
from . import branding
from .thermal import ASSETS

def _patch_docx_templates():
    """In een PyInstaller-exe bestaat de map docx/parts niet op schijf, waardoor python-docx
    'docx/parts/../templates' niet vindt. Lees de sjablonen daarom direct uit docx/templates."""
    import os

    import docx
    from docx.parts import hdrftr
    tdir = os.path.join(os.path.dirname(docx.__file__), "templates")

    def reader(name):
        def f(cls):
            with open(os.path.join(tdir, name), "rb") as fh:
                return fh.read()
        return classmethod(f)

    hdrftr.HeaderPart._default_header_xml = reader("default-header.xml")
    hdrftr.FooterPart._default_footer_xml = reader("default-footer.xml")


_patch_docx_templates()

GREEN = RGBColor(0x34, 0x9C, 0x44)
INK = RGBColor(0x1F, 0x2A, 0x30)
MUTED = RGBColor(0x5F, 0x6B, 0x73)
WARN = RGBColor(0x9A, 0x64, 0x00)
FONT = "Calibri"
CONTENT_W = 174  # mm


def _shade(cell, hex_color):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def _borders(table, bottom_only=True, color="D3DBD6", size=4):
    tbl = table._tbl
    tblPr = tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        on = edge in ("insideH", "bottom") if bottom_only else True
        el.set(qn("w:val"), "single" if on else "nil")
        el.set(qn("w:sz"), str(size))
        el.set(qn("w:color"), color)
        b.append(el)
    tblPr.append(b)


def _widths(table, widths_mm):
    """Vaste kolombreedtes (Word en LibreOffice negeren anders de celbreedtes)."""
    table.autofit = False
    tblPr = table._tbl.tblPr
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    tblPr.append(lay)
    grid = table._tbl.tblGrid
    for gc, w in zip(grid.findall(qn("w:gridCol")), widths_mm):
        gc.set(qn("w:w"), str(int(w * 56.7)))
    for row in table.rows:
        for c, w in zip(row.cells, widths_mm):
            c.width = Mm(w)


def _fig_mm(b, width_mm: float) -> float:
    """Breedte van het warmtebeeld: staande beelden (telefooncamera) niet hoger dan 0,8 x de kolombreedte."""
    w, h = b.figure_size
    return min(width_mm, width_mm * 0.80 * w / h) if h > 0 else width_mm


def _caution_box(doc, lines, title="Let op bij deze scan"):
    """Opvallend kader (oranje lijn links, lichte achtergrond) met kanttekeningen voor deze scan."""
    t = doc.add_table(rows=1, cols=1)
    cell = t.cell(0, 0)
    _shade(cell, "FFF4E0")
    tblPr = t._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        if edge == "left":
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), "24")
            el.set(qn("w:color"), "E0A030")
        else:
            el.set(qn("w:val"), "nil")
        b.append(el)
    tblPr.append(b)
    _cell_margins(t, 2.5, 1.5)
    _widths(t, [CONTENT_W])
    first = cell.paragraphs[0]
    if title:
        _run(first, title.upper(), 8.5, True, WARN)
        first.paragraph_format.space_after = Pt(2)
        for line in lines:
            par = cell.add_paragraph()
            par.paragraph_format.space_after = Pt(3)
            _run(par, "• " + line, 10.5)
    else:
        _run(first, "Let op: ", 10.5, True)
        _run(first, lines[0], 10.5)
    _para(doc, "", space_after=4)
    return t


def _box(table, color="D3DBD6", size=6):
    """Alleen een kader rondom de tabel."""
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        on = edge in ("top", "left", "bottom", "right")
        el.set(qn("w:val"), "single" if on else "nil")
        if on:
            el.set(qn("w:sz"), str(size))
            el.set(qn("w:color"), color)
        b.append(el)
    tblPr.append(b)


def _no_borders(table):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        b.append(el)
    tblPr.append(b)


def _cell_margins(table, mm_lr=0.8, mm_tb=0.6):
    tblPr = table._tbl.tblPr
    m = OxmlElement("w:tblCellMar")
    for side, v in (("left", mm_lr), ("right", mm_lr), ("top", mm_tb), ("bottom", mm_tb)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(int(v * 56.7)))
        el.set(qn("w:type"), "dxa")
        m.append(el)
    tblPr.append(m)


def _field(paragraph, instr):
    r = paragraph.add_run()
    f1 = OxmlElement("w:fldChar")
    f1.set(qn("w:fldCharType"), "begin")
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = instr
    f2 = OxmlElement("w:fldChar")
    f2.set(qn("w:fldCharType"), "end")
    r._r.append(f1)
    r._r.append(it)
    r._r.append(f2)
    return r


_K = 1.0          # schaalfactor voor 'grote letter'


def _para(doc_or_cell, text="", size=10.5, bold=False, color=INK, italic=False, space_after=4, align=None):
    p = doc_or_cell.add_paragraph()
    if text:
        r = p.add_run(text)
        r.font.size = Pt(size * _K)
        r.font.bold = bold
        r.font.italic = italic
        r.font.color.rgb = color
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    if align:
        p.alignment = align
    return p


def _run(p, text, size=10.5, bold=False, color=INK):
    r = p.add_run(text)
    r.font.size = Pt(size * _K)
    r.font.bold = bold
    r.font.color.rgb = color
    return r


def _heading(doc, text, level):
    sizes = {1: 20, 2: 13.5, 3: 10.5}
    colors = {1: INK, 2: GREEN, 3: INK}
    p = _para(doc, text, size=sizes[level], bold=True, color=colors[level],
              space_after=6 if level == 1 else 2)
    p.paragraph_format.space_before = Pt(10 if level == 2 else 4 if level == 3 else 0)
    p.paragraph_format.keep_with_next = True
    return p


def _chip(cell, label, rgb, size=8.5):
    _shade(cell, "%02X%02X%02X" % rgb)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run(label)
    r.font.bold = True
    r.font.size = Pt(size)
    r.font.color.rgb = RGBColor(255, 255, 255)


def _palette_png(name, w=1400, h=24):
    from PIL import Image
    import numpy as np
    lut = palette(name)
    arr = np.repeat(lut[None, :, :], h, axis=0)
    img = Image.fromarray(arr, "RGB").resize((w, h), Image.BILINEAR)
    b = io.BytesIO()
    img.save(b, format="PNG")
    b.seek(0)
    return b


def write_docx(data: ReportData, path: Path, progress=None) -> Path:
    global _K
    _K = 1.25 if getattr(data.project, "large_print", False) else 1.0
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = FONT
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    st.font.size = Pt(10.5)
    st.font.color.rgb = INK
    st.paragraph_format.space_after = Pt(0)
    st.paragraph_format.space_before = Pt(0)
    st.paragraph_format.line_spacing = 1.0

    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(18)
    sec.top_margin, sec.bottom_margin = Mm(28), Mm(20)
    sec.header_distance, sec.footer_distance = Mm(9), Mm(9)
    sec.different_first_page_header_footer = True

    # kop- en voettekst (niet op voorblad)
    hdr = sec.header
    ht = hdr.add_table(rows=1, cols=2, width=Mm(CONTENT_W))
    _no_borders(ht)
    _widths(ht, [70, CONTENT_W - 70])
    lg = branding.logo()
    if lg:
        ht.cell(0, 0).paragraphs[0].add_run().add_picture(str(lg), width=Mm(38))
    else:
        _run(ht.cell(0, 0).paragraphs[0], branding.ORG_NAME, 9.5, True)
    hp = ht.cell(0, 1).paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _run(hp, f"Warmtescan {data.address}\n", 9.5, True)
    _run(hp, data.date_text, 9, False, MUTED)
    if hdr.paragraphs and not hdr.paragraphs[0].text:
        line = hdr.paragraphs[0]
    else:
        line = hdr.add_paragraph()
    pPr = line._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bot = OxmlElement("w:bottom")
    bot.set(qn("w:val"), "single")
    bot.set(qn("w:sz"), "10")
    bot.set(qn("w:color"), "349C44")
    bdr.append(bot)
    pPr.append(bdr)
    # zet de lijn ná de tabel
    hdr._element.remove(line._p)
    hdr._element.append(line._p)

    for footer in (sec.footer, sec.first_page_footer):
        fp = footer.paragraphs[0]
        ft = fp.add_run(data.footer + "\t")
        ft.font.size = Pt(8)
        ft.font.color.rgb = MUTED
        fp.paragraph_format.tab_stops.add_tab_stop(Mm(CONTENT_W), alignment=2)
        r = fp.add_run("pagina ")
        r.font.size = Pt(8)
        r.font.color.rgb = MUTED
        for instr, after in (("PAGE", " van "), ("NUMPAGES", "")):
            fr = _field(fp, instr)
            fr.font.size = Pt(8)
            if after:
                a = fp.add_run(after)
                a.font.size = Pt(8)
                a.font.color.rgb = MUTED

    # ----- voorblad
    first = doc.paragraphs[0] if doc.paragraphs else doc.add_paragraph()
    lg = branding.logo()
    if lg:
        first.add_run().add_picture(str(lg), width=Mm(70))
    else:
        _run(first, branding.ORG_NAME, 16, True)
    _para(doc, "", space_after=60)
    _para(doc, texts.REPORT_TITLE, 38, True, space_after=4)
    doc.add_paragraph().add_run().add_picture(_palette_png(data.palette), width=Mm(CONTENT_W), height=Mm(3.2))
    _para(doc, data.address, 19, True, space_after=0).paragraph_format.space_before = Pt(10)
    _para(doc, data.place, 12, color=MUTED, space_after=8)
    _para(doc, data.date_text.capitalize(), 12, color=MUTED, space_after=0)
    if data.resident:
        _para(doc, "Voor: " + data.resident, 12, color=MUTED, space_after=0)
    _para(doc, "Energiecoaches: " + data.coaches, 12, color=MUTED, space_after=12)
    if data.house_rows:
        t = doc.add_table(rows=0, cols=2)
        _borders(t)
        _cell_margins(t, 0, 0.4)
        for k, v in data.house_rows:
            row = t.add_row().cells
            _run(row[0].paragraphs[0], k, 9.5)
            _run(row[1].paragraphs[0], v, 9.5, True)
        _widths(t, [40, 70])
    if data.aerial_jpg:
        pa = doc.add_paragraph()
        pa.paragraph_format.space_before = Pt(8)
        pa.add_run().add_picture(io.BytesIO(data.aerial_jpg), width=Mm(70))
        _para(doc, "Luchtfoto van uw woning met de buitengevels", 8.5, color=MUTED)
    if data.counts:
        _heading(doc, f"Beoordeling van {len(data.blocks)} warmtebeelden", 2)
        ct = doc.add_table(rows=1, cols=2 * len(data.counts))
        _no_borders(ct)
        for i, (label, n, rgb) in enumerate(data.counts):
            c0, c1 = ct.cell(0, 2 * i), ct.cell(0, 2 * i + 1)
            _chip(c0, f"{n}×", rgb, 10)
            _run(c1.paragraphs[0], " " + label, 9.5)
        _widths(ct, [w for _ in data.counts for w in (11, CONTENT_W / len(data.counts) - 11)])
    if data.caution_level:          # alleen bij omstandigheden, niet bij een opmerking over de camera
        msg = ("De omstandigheden tijdens deze scan waren ongunstig." if data.caution_level == "ongunstig"
               else "De omstandigheden tijdens deze scan waren niet overal ideaal.")
        _para(doc, "", space_after=4)
        _caution_box(doc, [msg + " Lees de kanttekeningen bij de samenvatting."], title=None)

    pending_break = [False]

    def page_break():
        pending_break[0] = True

    _orig_heading = _heading

    def heading(d, text, level):
        p = _orig_heading(d, text, level)
        if pending_break[0]:
            p.paragraph_format.page_break_before = True
            pending_break[0] = False
        return p

    page_break()
    # ----- meetomstandigheden en weer
    heading(doc, "Meetomstandigheden", 1)
    t = doc.add_table(rows=0, cols=2)
    _borders(t)
    _cell_margins(t, 0, 0.4)
    for k, v in data.conditions:
        row = t.add_row().cells
        _run(row[0].paragraphs[0], k, 9.5)
        _run(row[1].paragraphs[0], v, 9.5, True)
    _widths(t, [62, CONTENT_W - 62])
    w = data.weather
    if w is not None:
        _heading(doc, "Weer tijdens de scan", 2)
        if w.verdict != "onbekend":
            label, rgb = {"gunstig": ("Gunstige omstandigheden", (46, 125, 50)),
                          "redelijk": ("Redelijke omstandigheden", (198, 135, 0)),
                          "ongunstig": ("Ongunstige omstandigheden", (179, 38, 30))}[w.verdict]
            p = _para(doc, "", space_after=4)
            _run(p, label, 11, True, RGBColor(*rgb))
            wt = doc.add_table(rows=0, cols=2)
            _borders(wt)
            _cell_margins(wt, 0, 0.4)
            for k, v in w.summary:
                row = wt.add_row().cells
                _run(row[0].paragraphs[0], k, 9.5)
                _run(row[1].paragraphs[0], v, 9.5, True)
            _widths(wt, [62, CONTENT_W - 62])
        for r in w.reasons:
            _para(doc, "• " + r, space_after=3)
        if data.weather_source:
            _para(doc, f"Weergegevens: {data.weather_source}, voor {data.place or 'de gemeente'} "
                       "(modelwaarden, geen meting bij de woning).", 8.5, color=MUTED)
    page_break()
    # ----- inleiding, samenvatting, overzicht
    heading(doc, "Inleiding", 1)
    for p in data.intro:
        _para(doc, p, space_after=6)
    _heading(doc, "Samenvatting en advies", 2)
    if data.cautions:
        _caution_box(doc, data.cautions)
    for p in data.conclusion.split("\n\n") if data.conclusion else []:
        _para(doc, p, space_after=6)
    if data.advice_summary:
        _para(doc, "Advies", bold=True, space_after=2)
        for p in data.advice_summary.split("\n\n"):
            _para(doc, p, space_after=6)
    _heading(doc, "Overzicht van de beelden", 2)
    ot = doc.add_table(rows=1, cols=4)
    _borders(ot)
    _cell_margins(ot, 0.8, 0.2)
    widths = [10, 62, 58, CONTENT_W - 130]
    for c, h, w in zip(ot.rows[0].cells, ["Nr", "Plek", "Bevinding", "Beoordeling"], widths):
        c.width = Mm(w)
        _run(c.paragraphs[0], h, 9.5, True)
    for b in data.blocks:
        cells = ot.add_row().cells
        for c, w in zip(cells, widths):
            c.width = Mm(w)
        _run(cells[0].paragraphs[0], str(b.number), 9.5)
        _run(cells[1].paragraphs[0], b.title, 9.5)
        _run(cells[2].paragraphs[0], b.finding_name or "–", 9.5)
        if b.assessment:
            r = cells[3].paragraphs[0].add_run(b.assessment[0])
            r.font.size, r.font.bold = Pt(9), True
            r.font.color.rgb = RGBColor(*b.assessment[2])
    _widths(ot, widths)
    page_break()

    # ----- uitleg
    heading(doc, texts.HOW_TO_READ_TITLE, 1)
    for h, body in data.how_to_read:
        _heading(doc, h, 3)
        _para(doc, body, 9.5, space_after=3)
    _heading(doc, texts.PITFALLS_TITLE, 2)
    for h, body in data.pitfalls:
        _heading(doc, h, 3)
        _para(doc, body, 9.5, space_after=3)
    _heading(doc, texts.LIMITS_TITLE, 2)
    for p in data.limits:
        _para(doc, "• " + p, 9.5, space_after=3)
    page_break()

    # ----- beelden: elk beeld is één cel (één rij die niet over pagina's breekt), met kader
    PAD = 3                      # mm binnenmarge van het kader
    inner = CONTENT_W - 2 * PAD
    fig_w = 78
    right_w = inner - fig_w - 4
    vis_w = min(right_w, 58)

    base = (fig_w, right_w, vis_w)
    for i, b in enumerate(data.blocks):
        fig_w, right_w, vis_w = base
        if progress:
            progress(i, len(data.blocks), f"Word: beeld {b.number}")
        if i == 0 or pending_break[0]:
            brk = _para(doc, "", 2, space_after=0)
            brk.paragraph_format.page_break_before = True
            pending_break[0] = False
        outer = doc.add_table(rows=1, cols=1)
        _box(outer)
        _cell_margins(outer, PAD, 2)
        _widths(outer, [CONTENT_W])
        outer.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        cell = outer.cell(0, 0)
        cell._tc.remove(cell.paragraphs[0]._p)       # lege beginregel weg; de cel eindigt met 'last'

        # kop: titel en beoordeling
        ht = cell.add_table(rows=1, cols=2)
        _no_borders(ht)
        _cell_margins(ht, 0, 0)
        hp = ht.cell(0, 0).paragraphs[0]
        _run(hp, f"Beeld {b.number}  ", 12.5, True, GREEN)
        _run(hp, b.title, 12.5, True)
        if b.assessment:
            cp = ht.cell(0, 1).paragraphs[0]
            cp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = cp.add_run(b.assessment[0])
            r.font.bold, r.font.size = True, Pt(9.5)
            r.font.color.rgb = RGBColor(*b.assessment[2])
        _widths(ht, [inner - 45, 45])
        sp = cell.add_paragraph()
        sp.paragraph_format.space_after = Pt(3)
        _run(sp, b.subtitle, 8.5, False, MUTED)

        # beelden (grote letter: warmtebeeld over de volle breedte, daaronder foto + meetpunten)
        large = _K > 1
        if large:
            fp_ = cell.add_paragraph()
            fp_.add_run().add_picture(io.BytesIO(b.figure_png), width=Mm(_fig_mm(b, 150)))
            fp_.paragraph_format.space_after = Pt(4)
            fig_w, right_w, vis_w = 66, inner - 66 - 4, 66
        it = cell.add_table(rows=1, cols=2)
        _no_borders(it)
        _cell_margins(it, 0, 0)
        c0, c1 = it.cell(0, 0), it.cell(0, 1)
        if large:
            c0.paragraphs[0].add_run().add_picture(io.BytesIO(b.visual_jpg), width=Mm(vis_w)) if b.visual_jpg else None
        else:
            c0.paragraphs[0].add_run().add_picture(io.BytesIO(b.figure_png), width=Mm(_fig_mm(b, fig_w)))
        if b.visual_jpg and not large:
            c1.paragraphs[0].add_run().add_picture(io.BytesIO(b.visual_jpg), width=Mm(vis_w))
        has_ref = any(m[2] is not None for m in b.markers)
        comp_mm = (24 if large else 14) if b.compass_png else 0
        tab_w = (right_w if large else vis_w) - comp_mm - 2
        sub = c1.add_table(rows=1, cols=2)
        _no_borders(sub)
        _cell_margins(sub, 0, 0)
        lc, cc = sub.cell(0, 0), sub.cell(0, 1)
        if b.markers:
            stops = [Mm(tab_w * 0.58), Mm(tab_w - 1)] if has_ref else [Mm(tab_w - 1)]
            first_line = True
            for row in [("Punt", "Temp.", "t.o.v. ref.", True)] + [
                    (f"{n}{' (ref.)' if is_ref else ''}", "" if t != t else f"{fmt_num(t)} °C",
                     "" if d is None else f"{'+' if d >= 0 else '−'}{fmt_num(abs(d))} °C", False)
                    for n, t, d, is_ref in b.markers]:
                mp = lc.paragraphs[0] if first_line else lc.add_paragraph()
                first_line = False
                mp.paragraph_format.space_after = Pt(0)
                for st_ in stops:
                    mp.paragraph_format.tab_stops.add_tab_stop(st_, alignment=2)
                txt = f"{row[0]}\t{row[1]}" + (f"\t{row[2]}" if has_ref else "")
                _run(mp, txt, 8, row[3], MUTED)
        if b.compass_png:
            cc.paragraphs[0].add_run().add_picture(io.BytesIO(b.compass_png), width=Mm(comp_mm))
        _widths(sub, [tab_w + 2, max(comp_mm, 1)])
        _widths(it, [fig_w + 4, right_w])

        # toelichting in gekleurd vak
        tt = cell.add_table(rows=1, cols=1)
        _no_borders(tt)
        _cell_margins(tt, 2.5, 1.5)
        tc = tt.cell(0, 0)
        _shade(tc, "EEF5EF")
        gap = cell.add_paragraph()
        gap.paragraph_format.space_after = Pt(0)
        _run(gap, "", 4)
        cell._tc.remove(gap._p)
        tt._tbl.addprevious(gap._p)
        _widths(tt, [inner])
        parts = []
        if b.finding_name:
            parts.append(("Bevinding: ", b.finding_name))
        if b.comment:
            parts.append(("", b.comment))
        if b.advice:
            parts.append(("Advies: ", b.advice))
        parts += list(b.weather_notes)
        if not parts:
            parts = [("", "–")]
        head_p = tc.paragraphs[0]
        head_p.paragraph_format.space_after = Pt(2)
        _run(head_p, "TOELICHTING", 8.5, True, GREEN)
        for lab, txt in parts:
            par = tc.add_paragraph()
            par.paragraph_format.space_after = Pt(3)
            par.paragraph_format.left_indent = Mm(4)
            is_weer = lab == "Weer: "
            if lab:
                _run(par, lab, 8.5 if is_weer else 10, bold=not is_weer, color=MUTED if is_weer else INK)
            _run(par, txt, 8.5 if is_weer else 10, color=MUTED if is_weer else INK)
        # lege afsluitende alinea in de cel klein houden
        last = cell.add_paragraph()
        last.paragraph_format.space_after = Pt(0)
        last.paragraph_format.line_spacing = Pt(1)
        if _K > 1 and i < len(data.blocks) - 1:
            page_break()                          # grote letter: één beeld per pagina
        elif i < len(data.blocks) - 1:
            _para(doc, "", 6, space_after=6)      # Word verdeelt de kaders zelf; een kader breekt nooit
    page_break()

    # ----- bijlage
    heading(doc, "Technische bijlage", 1)
    _para(doc, "Deze gegevens zijn bedoeld voor de energiecoaches en voor wie het rapport later wil nagaan. Alle "
               "temperaturen in dit rapport zijn door het programma opnieuw berekend uit de ruwe meetwaarden van de "
               "camera, met de instellingen uit het protocol.", space_after=6)
    if data.blocks:
        cam = data.blocks[0].camera
        _para(doc, f"Camera: {cam['model']} (serienummer {cam['serial'] or '–'}), warmtebeeld {cam['resolution']} "
                   f"pixels. Kleurenpalet: {data.palette}, temperatuur-lineair. Kleurschaal buiten "
                   f"{fmt_num(data.scale_outdoor[0], 0)}–{fmt_num(data.scale_outdoor[1], 0)} °C, binnen "
                   f"{fmt_num(data.scale_indoor[0], 0)}–{fmt_num(data.scale_indoor[1], 0)} °C.", space_after=6)
    if data.deviations:
        p = _para(doc, "", space_after=6)
        _run(p, "Afwijkingen van het protocol: ", bold=True)
        _run(p, " ".join(data.deviations))
    at = doc.add_table(rows=1, cols=6)
    _borders(at)
    aw = [8, 24, 15, 27, 27, CONTENT_W - 101]
    for c, h, w in zip(at.rows[0].cells, ["Nr", "Bestand", "Tijd", "Camera ε / Trefl", "Gebruikt ε / Trefl",
                                          "Opmerkingen"], aw):
        c.width = Mm(w)
        _run(c.paragraphs[0], h, 7.5, True)
    for b in data.blocks:
        u, c = b.used, b.camera
        tl = b.photo.taken_local
        vals = [str(b.number), b.photo.name, f"{tl:%H:%M:%S}" if tl else "–",
                f"{fmt_num(c['emissivity'], 2)} / {fmt_num(c['reflected'])} °C",
                f"{fmt_num(u['emissivity'], 2)} / {fmt_num(u['reflected'])} °C",
                " ".join(ch.text for ch in b.checks) or "–"]
        cells = at.add_row().cells
        for cell, v, w in zip(cells, vals, aw):
            cell.width = Mm(w)
            _run(cell.paragraphs[0], v, 7.5)
    _widths(at, aw)
    if data.project_checks:
        _para(doc, "Opmerkingen bij de meting", bold=True, space_after=2).paragraph_format.space_before = Pt(8)
        for ch in data.project_checks:
            _para(doc, "• " + ch.text, 8.5, color=MUTED, space_after=1)
    if data.sources:
        _para(doc, "Bronnen", bold=True, space_after=2).paragraph_format.space_before = Pt(8)
        for src in data.sources:
            _para(doc, "• " + src, 8.5, color=MUTED, space_after=1)
    p = _para(doc, f"Rapport gemaakt op {data.generated:%d-%m-%Y om %H:%M} met {data.footer}. " + data.method_text, 8.5, color=MUTED)
    p.paragraph_format.space_before = Pt(8)

    cp = doc.core_properties
    cp.title = f"Warmtescan {data.address}"
    cp.author = data.coaches
    cp.subject = f"Warmtescan {data.address}, {data.date_text}"
    cp.comments = data.footer
    path = Path(path)
    doc.save(str(path))
    return path
