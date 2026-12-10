"""Tests voor weeroordeel en gevelrichtingen met zelfgemaakte gegevens (geen internet nodig)."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from warmtescan import weather as wx  # noqa: E402
from warmtescan.project import Photo, Project  # noqa: E402
from warmtescan.woning import _point_in_ring, facades  # noqa: E402


def _prj(month=1, wind=2.0, wdir=225.0, cloud=90.0, rain=0.0):
    p = Project(address="Test 1", coaches=["A"], scan_date=f"2027-{month:02d}-15", outdoor_temp=2.0)
    t = datetime(2027, month, 15, 6, 30, tzinfo=timezone.utc)
    p.photos = [Photo(file="x.jpg", selected=True, taken_utc=t.isoformat())]
    start = datetime(2027, month, 14, 0, 0, tzinfo=timezone.utc)
    times = [start + timedelta(hours=i) for i in range(48)]
    p.weather = {"source": "test", "time": [x.strftime("%Y-%m-%dT%H:%MZ") for x in times],
                 "t": [2.0] * 48, "wind": [wind] * 48, "wdir": [wdir] * 48, "cloud": [cloud] * 48,
                 "precip": [rain] * 48, "sun_s": [0] * 48}
    return p


def test_weather_good():
    a = wx.assess(_prj())
    assert a.verdict == "gunstig" and abs(a.wind_from - 225) < 1


def test_weather_wind_on_facade():
    a = wx.assess(_prj(wind=8.0))
    assert a.verdict == "ongunstig"
    assert wx.assess(_prj(wind=5.0)).verdict == "redelijk"
    assert wx.assess(_prj(wind=3.0)).verdict == "gunstig"
    assert wx.facade_notes(a, ["ZW"]) and not wx.facade_notes(a, ["NO"])


def test_weather_rain_and_clear_sky_and_season():
    assert wx.assess(_prj(rain=0.5)).verdict == "ongunstig"
    assert any("lucht was helder" in r for r in wx.assess(_prj(cloud=10)).reasons)
    a = wx.assess(_prj(month=4))
    assert not a.in_season and a.verdict == "redelijk"


def test_facades_row_house():
    # tussenwoning 6 x 10 m (x = oost, y = noord), voorgevel noord, achtergevel zuid, buren oost en west
    own = [(0, 0), (6, 0), (6, 10), (0, 10), (0, 0)]
    left = [(-6, 0), (0, 0), (0, 10), (-6, 10), (-6, 0)]
    right = [(6, 0), (12, 0), (12, 10), (6, 10), (6, 0)]
    f = facades(own, [left, right])
    assert {g["dir"] for g in f} == {"N", "Z"}
    f2 = facades(own, [])
    assert {g["dir"] for g in f2} == {"N", "O", "Z", "W"}
    assert _point_in_ring(3, 5, own) and not _point_in_ring(8, 5, own)


def test_fill_from_weather_only_empty_fields():
    p = _prj(wind=6.0, cloud=90)
    p.outdoor_temp = None
    p.checklist = {"bewolking": "half bewolkt"}
    done = wx.fill_from_weather(p)
    assert p.outdoor_temp == 2.0 and p.outdoor_temp_source == "weerbron"
    assert p.checklist["wind"] == "matig" and p.checklist["bewolking"] == "half bewolkt"
    assert "bewolking" not in done and p.weather_filled == ["wind"]


def test_kanttekeningen_rapport():
    from warmtescan.project import Project
    from warmtescan.report_data import _cautions, _ranges
    from warmtescan.weather import Assessment
    assert _ranges([1, 2, 3, 5, 7, 8]) == "1–3, 5, 7 en 8"
    prj = Project(address="x", outdoor_temp=12.0, indoor_temp=20.0)
    prj.checklist["stook"] = "kort voor de scan"
    goed = Assessment("gunstig", [], [], 2.0, 270.0, 80.0, 0.0, True)
    out, lvl = _cautions(prj, goed, [])
    assert lvl == "let op" and any("kort voor de scan" in t or "pas kort" in t for t in out)
    assert any("verschil tussen binnen en buiten" in t for t in out)
    slecht = Assessment("ongunstig", [], [], 11.0, 270.0, 80.0, 0.0, True)
    prj.checklist["stook"] = "sinds de vorige avond"
    prj.outdoor_temp = 3.0
    out, lvl = _cautions(prj, slecht, [2, 3], 4)
    assert lvl == "ongunstig" and "niet dat daar niets aan de hand is" in out[0]
    assert not any("Er stond wind" in t for t in out)      # boven de grens zit het al in 'ongunstig'
    assert any(t.startswith("Beeld 2 en 3") for t in out)


def test_wind_eigen_waarneming():
    p = _prj(wind=2.0)
    assert wx.assess(p).verdict == "gunstig"
    p.checklist["wind"] = "matig"                       # coach: windtunnel tussen de huizen
    a = wx.assess(p)
    assert a.verdict == "redelijk" and a.wind_obs == "matig"
    assert not any(r.startswith("Het was droog") for r in a.reasons)
    p.checklist["wind"] = "krachtig"
    assert wx.assess(p).verdict == "ongunstig"
    p.weather_filled = ["wind"]                         # uit de weerbron: telt niet als waarneming
    assert wx.assess(p).verdict == "gunstig"



def _make_ijpeg(path, temps_c):
    """Synthetisch Thermal Master/InfiRay-bestand (IJPEG) met bekende temperaturen."""
    import io, struct
    import numpy as np
    from PIL import Image
    h, w = temps_c.shape
    buf = io.BytesIO()
    Image.new("RGB", (h * 9, w * 9), (40, 90, 160)).save(buf, "JPEG")      # staand 'schermbeeld'
    jpg = buf.getvalue()
    hdr = b"\x00\x02\x02\x00IJPEG\x00" + b"\x00" * 20 + b"\x00\x96\x00\x00\x00\x00\x00\x00\x02\x00\xa0\x00\x78\x00\x10\x00"
    raw = (np.round((temps_c + 273.15) * 64)).astype("<u2")
    data = np.zeros(h * w, dtype="<u2").tobytes() + raw.tobytes()
    segs = [b"\xff\xe2" + struct.pack(">H", len(hdr) + 2) + hdr]
    for i in range(0, len(data), 65000):
        part = data[i:i + 65000]
        segs.append(b"\xff\xe3" + struct.pack(">H", len(part) + 2) + part)
    app5 = struct.pack("<5f", 20.0, 5.0, 1.0, 0.8, 20.0)
    segs.append(b"\xff\xe5" + struct.pack(">H", len(app5) + 2) + app5)
    path.write_bytes(jpg[:2] + b"".join(segs) + jpg[2:])


def test_thermal_master_ijpeg(tmp_path):
    import numpy as np
    from warmtescan.thermalmaster import apparent_to_object, read_thermal
    from warmtescan.project import scan_folder
    t = np.full((120, 160), 5.0)
    t[40:60, 50:90] = 8.0
    f = tmp_path / "P1_261207_082012_821.jpg"
    _make_ijpeg(f, t)
    img = read_thermal(f)
    assert img.raw.shape in ((160, 120), (120, 160))
    tt = img.temperatures()
    assert abs(float(np.median(tt)) - 5.0) < 0.02 and abs(float(tt.max()) - 8.0) < 0.02
    # emissiviteit 0,95 met gereflecteerde temperatuur gelijk aan het object: vrijwel geen verschil
    assert abs(float(apparent_to_object(np.array([5.0]), 0.95, 5.0)[0]) - 5.0) < 0.01
    # lage emissiviteit en warme omgeving: object kouder dan schijnbaar (zoals de app bij e=0,5 toonde)
    assert float(apparent_to_object(np.array([4.5]), 0.53, 20.7)[0]) < -10
    it = scan_folder(tmp_path)[0]
    assert not it.error and it.model.startswith("Thermal Master")
    assert it.camera_time.hour == 8 and it.taken_utc.hour == 7          # telefoontijd = Nederlandse tijd
