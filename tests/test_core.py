"""Basistests zonder externe bestanden: synthetische FLIR-bestanden via tools/fff_writer."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from fff_writer import write_flir_jpeg  # noqa: E402
from warmtescan import checks as chk  # noqa: E402
from warmtescan.flir import FlirFormatError, read_flir  # noqa: E402
from warmtescan.project import Project, create_project, group_sessions, scan_folder  # noqa: E402
from warmtescan.report import export  # noqa: E402
from warmtescan.thermal import ImageCache, guess_kind, marker_temperature, process  # noqa: E402


def _scene(base=4.0, hot=8.0):
    t = np.full((240, 320), base)
    t[100:140, 120:200] = hot
    return t


@pytest.fixture()
def sd(tmp_path):
    folder = tmp_path / "DCIM"
    folder.mkdir()
    vis = Image.new("RGB", (640, 480), (120, 110, 100))
    t0 = datetime(2026, 2, 20, 6, 0, tzinfo=timezone.utc)      # 07:00 NL, voor zonsopkomst
    for i in range(4):
        write_flir_jpeg(folder / f"FLIR{i:04d}.jpg", _scene(), vis, vis.resize((320, 240)), emissivity=0.90,
                        refl=5.0, dt_utc=t0 + timedelta(minutes=3 * i))
    write_flir_jpeg(folder / "FLIR0100.jpg", _scene(17, 19), vis, vis.resize((320, 240)), emissivity=0.95,
                    refl=20.0, dt_utc=t0 + timedelta(hours=2))
    Image.new("RGB", (100, 100)).save(folder / "gewone_foto.jpg")
    return folder


def test_roundtrip_temperature(sd):
    im = read_flir(sd / "FLIR0000.jpg")
    t = im.temperatures()
    assert abs(t[10, 10] - 4.0) < 0.05 and abs(t[120, 160] - 8.0) < 0.05
    assert im.params.emissivity == pytest.approx(0.90, abs=1e-6)
    assert im.visual is not None and im.visual.size == (640, 480)


def test_recalculation_changes_values(sd):
    im = read_flir(sd / "FLIR0000.jpg")
    pr = process(im, "buiten", outdoor_temp=1.0, indoor_temp=20.0)
    assert pr.recalculated and pr.emissivity == 0.95
    assert abs(pr.temps[120, 160] - 8.0) > 0.05      # andere emissiviteit/reflectie -> andere waarde


def test_not_radiometric(sd):
    with pytest.raises(FlirFormatError):
        read_flir(sd / "gewone_foto.jpg")


def test_grouping_and_project(sd, tmp_path):
    items = scan_folder(sd)
    groups = group_sessions(items)
    assert [len(g) for g in groups] == [4, 1]
    prj = create_project(groups[0], tmp_path / "projecten", "Teststraat 1", ["Anne de Vries"])
    assert prj.folder_name() == "2026-02-20_Teststraat1_AdV"
    assert (prj.path / "originelen" / "FLIR0000.jpg").exists()
    prj2 = Project.load(prj.path)
    assert len(prj2.photos) == 4


def test_kind_and_checks(sd, tmp_path):
    items = [it for it in scan_folder(sd) if not it.error]
    prj = create_project(items, tmp_path / "p", "Teststraat 2", ["A B"])
    cache = ImageCache()
    kinds = {p.name: guess_kind(cache.get(prj.photo_path(p))) for p in prj.photos}
    assert kinds["FLIR0100.jpg"] == "binnen" and kinds["FLIR0000.jpg"] == "buiten"
    prj.outdoor_temp = 1.0
    ph = prj.photos[0]
    codes = {c.code: c.level for c in chk.photo_checks(prj, ph, cache)}
    assert codes["emissiviteit"] == "info" and codes["reflectie"] == "info" and codes["zon"] == "ok"
    assert chk.worst(chk.project_checks(prj)) == "error"   # niets geselecteerd


def test_report_export(sd, tmp_path):
    items = [it for it in scan_folder(sd) if not it.error]
    prj = create_project(items, tmp_path / "r", "Teststraat 3", ["Coach Een"])
    cache = ImageCache()
    prj.outdoor_temp, prj.indoor_temp = 1.0, 20.0
    for ph in prj.photos:
        ph.selected = True
        ph.kind = guess_kind(cache.get(prj.photo_path(ph)))
        ph.markers = [[0.5, 0.5]]
        ph.finding, ph.assessment, ph.comment = "kier", "aandacht", "Test (1)."
    prj.conclusion = "Conclusie."
    pdf, docx = export(prj, cache)
    assert pdf.stat().st_size > 50_000 and docx.stat().st_size > 50_000
    assert marker_temperature(process(cache.get(prj.photo_path(prj.photos[0])), "buiten", 1.0, 20.0).temps,
                              0.5, 0.5) > 7
