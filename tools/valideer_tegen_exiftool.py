"""Vergelijkt de FLIR-lezer met ExifTool. Gebruik: python tools/valideer_tegen_exiftool.py <map met FLIR-jpgs> [pad naar exiftool]"""
import io, json, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from warmtescan.flir import read_flir

EXIF = sys.argv[2] if len(sys.argv) > 2 else 'exiftool'
files = sorted(Path(sys.argv[1]).glob('*.jpg'))
tags = ['Emissivity','ObjectDistance','ReflectedApparentTemperature','AtmosphericTemperature','IRWindowTemperature',
        'IRWindowTransmission','RelativeHumidity','PlanckR1','PlanckB','PlanckF','PlanckO','PlanckR2',
        'AtmosphericTransAlpha1','AtmosphericTransAlpha2','AtmosphericTransBeta1','AtmosphericTransBeta2','AtmosphericTransX',
        'CameraModel','CameraSerialNumber','RawValueMedian','RawValueRange','DateTimeOriginal','Real2IR','OffsetX','OffsetY',
        'PiPX1','PiPX2','PiPY1','PiPY2','EmbeddedImageWidth','EmbeddedImageHeight','PaletteName','RawThermalImageType']
ok_all = True
for f in files:
    j = json.loads(subprocess.check_output([EXIF, '-j', '-n'] + ['-'+t for t in tags] + [str(f)]))[0]
    raw_bytes = subprocess.check_output([EXIF, '-b', '-RawThermalImage', str(f)])
    ref = np.array(Image.open(io.BytesIO(raw_bytes))).astype(np.uint16)
    if j.get('RawThermalImageType') == 'PNG':
        ref = ref.byteswap()
    im = read_flir(f)
    p = im.params
    mine = {'Emissivity': p.emissivity, 'ObjectDistance': p.object_distance,
            'ReflectedApparentTemperature': p.reflected_temp, 'AtmosphericTemperature': p.atmospheric_temp,
            'IRWindowTemperature': p.ir_window_temp, 'IRWindowTransmission': p.ir_window_transmission,
            'RelativeHumidity': p.relative_humidity, 'PlanckR1': p.planck_r1, 'PlanckB': p.planck_b,
            'PlanckF': p.planck_f, 'PlanckO': p.planck_o, 'PlanckR2': p.planck_r2,
            'AtmosphericTransAlpha1': p.ata1, 'AtmosphericTransAlpha2': p.ata2, 'AtmosphericTransBeta1': p.atb1,
            'AtmosphericTransBeta2': p.atb2, 'AtmosphericTransX': p.atx,
            'RawValueMedian': p.raw_value_median, 'RawValueRange': p.raw_value_range}
    bad = []
    for k, v in mine.items():
        r = j.get(k)
        if r is None: continue
        if k == 'RelativeHumidity' and r > 2: r = r/100
        if abs(float(v) - float(r)) > 1e-3*max(1, abs(float(r))):
            bad.append(f'{k}: mine={v} exif={r}')
    if str(j.get('CameraModel','')) != p.camera_model: bad.append(f"model {p.camera_model!r} vs {j.get('CameraModel')!r}")
    if 'Real2IR' in j and im.pip:
        for k, v in [('Real2IR', im.pip.real2ir), ('OffsetX', im.pip.offset_x), ('OffsetY', im.pip.offset_y),
                     ('PiPX1', im.pip.x1), ('PiPX2', im.pip.x2), ('PiPY1', im.pip.y1), ('PiPY2', im.pip.y2)]:
            if abs(float(v) - float(j[k])) > 1e-4: bad.append(f'{k}: {v} vs {j[k]}')
    elif 'Real2IR' in j: bad.append('PiP ontbreekt')
    if 'EmbeddedImageWidth' in j:
        if im.visual is None or im.visual.size != (j['EmbeddedImageWidth'], j['EmbeddedImageHeight']):
            bad.append(f"visual {None if im.visual is None else im.visual.size}")
    if p.datetime_utc:
        mydt = (p.datetime_utc).strftime('%Y:%m:%d %H:%M:%S')
        # exiftool toont lokale tijd met offset
        from datetime import timedelta
        loc = (p.datetime_utc + timedelta(minutes=p.tz_offset_min)).strftime('%Y:%m:%d %H:%M:%S')
        if not str(j.get('DateTimeOriginal','')).startswith(loc): bad.append(f"datetime {loc} vs {j.get('DateTimeOriginal')}")
    same = ref.shape == im.raw.shape and np.array_equal(ref, im.raw)
    if not same: bad.append(f'raw verschilt: {ref.shape} vs {im.raw.shape}, max |d|={np.abs(ref.astype(int)-im.raw.astype(int)).max() if ref.shape==im.raw.shape else "-"}')
    status = 'OK ' if not bad else 'FOUT'
    ok_all &= not bad
    print(f'{status} {f.name:20s} {p.camera_model:12s} {im.raw_type:4s} {im.width}x{im.height} raw-identiek={same} {"; ".join(bad)}')

# Onafhankelijke controle: FLIR E40 toont zelf 'Spot 20.9 °C' op pixel (80,60) en schaal 18.3-23.9 °C
im = read_flir(Path(sys.argv[1]) / 'FLIR_E40.jpg')
t = im.temperatures()
p = im.params
print('E40 camera-instellingen: eps=%.2f refl=%.1f dist=%.1f RH=%.0f%% atm=%.1f IRwin=%.1f IRtrans=%.2f' % (
    p.emissivity, p.reflected_temp, p.object_distance, p.relative_humidity*100, p.atmospheric_temp, p.ir_window_temp, p.ir_window_transmission))
print('E40 spot (80,60): berekend %.2f °C  — camera toont 20.9 °C' % t[60, 80])
lo = im.raw.astype(float)*0 + p.raw_value_median - p.raw_value_range/2
hi = im.raw.astype(float)*0 + p.raw_value_median + p.raw_value_range/2
from warmtescan.flir import raw_to_celsius
kw = dict(emissivity=p.emissivity, object_distance=p.object_distance, reflected_temp=p.reflected_temp,
          atmospheric_temp=p.atmospheric_temp, ir_window_temp=p.ir_window_temp, ir_window_transmission=p.ir_window_transmission,
          relative_humidity=p.relative_humidity, planck=(p.planck_r1,p.planck_b,p.planck_f,p.planck_o,p.planck_r2),
          atm=(p.ata1,p.ata2,p.atb1,p.atb2,p.atx))
print('E40 schaal uit RawValueMedian±Range/2: %.1f – %.1f °C — camera toont 18.3 – 23.9 °C' % (
    raw_to_celsius(np.array(lo[0,0]), **kw), raw_to_celsius(np.array(hi[0,0]), **kw)))
print('ALLES OK' if ok_all else 'ER ZIJN AFWIJKINGEN')
