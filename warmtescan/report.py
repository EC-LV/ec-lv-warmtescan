"""Rapport maken: PDF en Word uit dezelfde inhoud."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from . import protocol, report_data
from .project import Project
from .report_docx import write_docx
from .report_pdf import write_pdf
from .thermal import ImageCache
from .version import APP_VERSION


def export(prj: Project, cache: ImageCache, folder: Path | None = None, progress=None) -> tuple[Path, Path]:
    def sub(lo, hi):
        def f(i, n, msg):
            if progress:
                progress(int(lo + (hi - lo) * (i / max(n, 1))), 100, msg)
        return f

    data = report_data.build(prj, cache, progress=sub(0, 50))
    pdf_path, docx_path = report_data.output_paths(prj, folder)
    write_pdf(data, pdf_path, progress=sub(50, 80))
    write_docx(data, docx_path, progress=sub(80, 98))
    prj.report_history.append({
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_version": APP_VERSION, "protocol_version": protocol.PROTOCOL_VERSION,
        "photos": len(data.blocks), "pdf": pdf_path.name, "docx": docx_path.name,
    })
    prj.save()
    if progress:
        progress(100, 100, "Rapport klaar")
    return pdf_path, docx_path
