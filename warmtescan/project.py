"""Projectbestand (één per huis), importeren en groeperen van opnames."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from . import protocol
from .flir import FlirFormatError
from .thermalmaster import is_phone_camera, is_thermal_jpeg, read_thermal
from .version import APP_VERSION

SCHEMA_VERSION = 1
PROJECT_FILE = "project.json"
ORIGINALS_DIR = "originelen"
REPORT_DIR = "rapport"
TZ = ZoneInfo(protocol.TIMEZONE)

Progress = Callable[[int, int, str], None]


def camera_to_utc(camera_time: datetime | None, clock: str) -> datetime | None:
    """Klokstand van de camera (naief) -> echte UTC-tijd volgens de ingestelde klokwijze."""
    if camera_time is None:
        return None
    if clock == "utc":
        return camera_time.replace(tzinfo=timezone.utc)
    if clock == "nl":
        return camera_time.replace(tzinfo=TZ).astimezone(timezone.utc)
    return (camera_time - timedelta(hours=1)).replace(tzinfo=timezone.utc)   # wintertijd


def camera_time_of(params) -> datetime | None:
    """De tijd zoals de camera hem toont (UTC-waarde plus de op de camera ingestelde tijdzone)."""
    if params.datetime_utc is None:
        return None
    return (params.datetime_utc + timedelta(minutes=params.tz_offset_min)).replace(tzinfo=None)


@dataclass
class Photo:
    file: str                               # relatief t.o.v. projectmap
    selected: bool = False
    kind: str = "buiten"                    # 'buiten' of 'binnen'
    kind_auto: bool = True                  # nog door programma bepaald
    label: str = ""                         # plek, bijv. 'Voorgevel, garagedeur'
    finding: str = ""                       # sleutel uit texts.FINDINGS
    assessment: str = ""                    # sleutel uit texts.ASSESSMENTS
    comment: str = ""
    advice: str = ""
    markers: list[list[float]] = field(default_factory=list)   # [[x, y], ...] relatief 0..1
    reference: int = 0                      # nummer van het referentiepunt (0 = geen)
    orientation: list[str] = field(default_factory=list)       # gevelrichting(en), bijv. ['ZW'] of ['nvt']
    scale_override: list[float] | None = None
    taken_utc: str = ""                     # ISO-tijd UTC, afgeleid uit camera_time en de klokwijze
    camera_time: str = ""                   # tijd zoals de camera hem toont
    camera_tz_min: int = 0
    camera_model: str = ""
    camera_serial: str = ""
    camera_emissivity: float = 0.0
    camera_reflected_temp: float = 0.0
    radiometric: bool = True
    read_error: str = ""

    @property
    def taken_local(self) -> datetime | None:
        if not self.taken_utc:
            return None
        return datetime.fromisoformat(self.taken_utc).astimezone(TZ)

    @property
    def name(self) -> str:
        return Path(self.file).name


@dataclass
class Project:
    address: str = ""
    place: str = "Leidschendam"
    resident: str = ""
    coaches: list[str] = field(default_factory=list)
    scan_date: str = ""                     # ISO-datum
    outdoor_temp: float | None = None
    outdoor_temp_source: str = ""           # 'gemeten' of 'weerbron'
    weather_filled: list[str] = field(default_factory=list)   # checklistvelden ingevuld uit de weerbron
    indoor_temp: float | None = 20.0
    relative_humidity: float | None = None  # fractie; leeg = waarde uit camera
    camera_clock: str = protocol.CAMERA_CLOCK_DEFAULT
    use_huischeck: bool = False
    large_print: bool = False               # rapport in grote letter
    house: dict = field(default_factory=dict)       # woninggegevens (BAG, gevels, Huischeck)
    weather: dict = field(default_factory=dict)     # uurgegevens weer rond de scan
    checklist: dict = field(default_factory=dict)
    scale_outdoor: list[float] = field(default_factory=lambda: list(protocol.SCALE_OUTDOOR))
    scale_indoor: list[float] = field(default_factory=lambda: list(protocol.SCALE_INDOOR))
    palette: str = protocol.DEFAULT_PALETTE
    intro_extra: str = ""
    conclusion: str = ""
    advice_summary: str = ""
    photos: list[Photo] = field(default_factory=list)
    schema: int = SCHEMA_VERSION
    app_version: str = APP_VERSION
    protocol_version: str = protocol.PROTOCOL_VERSION
    created: str = ""
    modified: str = ""
    report_history: list[dict] = field(default_factory=list)
    path: Path | None = field(default=None, compare=False, repr=False)

    # --------------------------------------------------------------- opslag
    def to_json(self) -> str:
        d = asdict(self)
        d.pop("path", None)
        return json.dumps(d, ensure_ascii=False, indent=2)

    def save(self, folder: Path | None = None) -> Path:
        folder = Path(folder or self.path)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.created = self.created or now
        self.modified = now
        self.app_version = APP_VERSION
        tmp = folder / (PROJECT_FILE + ".tmp")
        tmp.write_text(self.to_json(), encoding="utf-8")
        tmp.replace(folder / PROJECT_FILE)
        return folder / PROJECT_FILE

    @classmethod
    def load(cls, folder: Path) -> "Project":
        folder = Path(folder)
        if folder.is_file():
            folder = folder.parent
        d = json.loads((folder / PROJECT_FILE).read_text(encoding="utf-8"))
        photos = [Photo(**{k: v for k, v in p.items() if k in Photo.__dataclass_fields__}) for p in d.pop("photos", [])]
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__ and k != "path"}
        prj = cls(**known, photos=photos)
        prj.path = folder
        return prj

    # --------------------------------------------------------------- hulp
    def photo_path(self, ph: Photo) -> Path:
        return Path(self.path) / ph.file

    @property
    def selected_photos(self) -> list[Photo]:
        return [p for p in self.photos if p.selected and p.radiometric]

    def scale_for(self, ph: Photo) -> tuple[float, float]:
        if ph.scale_override:
            return float(ph.scale_override[0]), float(ph.scale_override[1])
        s = self.scale_indoor if ph.kind == "binnen" else self.scale_outdoor
        return float(s[0]), float(s[1])

    def initials(self) -> str:
        out = []
        for name in self.coaches:
            parts = [p for p in re.split(r"\s+", name.strip()) if p]
            if not parts:
                continue
            # tussenvoegsels (van, de, der) in kleine letters
            out.append("".join(p[0].lower() if p.lower() in {"van", "de", "der", "den", "het", "ter", "ten"} else p[0].upper()
                               for p in parts))
        return "-".join(out) or "coach"

    def folder_name(self) -> str:
        d = self.scan_date or date.today().isoformat()
        addr = re.sub(r"[^\w]+", "", self.address.replace(" ", ""), flags=re.UNICODE) or "adres"
        return f"{d}_{addr}_{self.initials()}"

    def retime(self) -> None:
        """Opnametijden opnieuw bepalen na wijziging van de klokwijze."""
        for ph in self.photos:
            if ph.camera_time:
                ck = "nl" if is_phone_camera(ph.camera_model) else self.camera_clock
                u = camera_to_utc(datetime.fromisoformat(ph.camera_time), ck)
                ph.taken_utc = u.isoformat() if u else ""
        ts = [p.taken_local for p in self.photos if p.taken_local]
        if ts:
            self.scan_date = min(ts).date().isoformat()

    def time_range(self) -> tuple[datetime | None, datetime | None]:
        ts = [p.taken_local for p in self.selected_photos if p.taken_local] or \
             [p.taken_local for p in self.photos if p.taken_local]
        return (min(ts), max(ts)) if ts else (None, None)


# ----------------------------------------------------------------- importeren
@dataclass
class ScanItem:
    path: Path
    camera_time: datetime | None
    taken_utc: datetime | None
    camera_tz_min: int
    model: str
    serial: str
    emissivity: float
    reflected: float
    error: str = ""


def scan_folder(folder: Path, progress: Progress | None = None,
                clock: str = protocol.CAMERA_CLOCK_DEFAULT) -> list[ScanItem]:
    """Zoek alle JPEG's (ook in submappen, zoals DCIM op de SD-kaart) en lees de kopgegevens."""
    files = sorted([p for p in Path(folder).rglob("*") if p.suffix.lower() in (".jpg", ".jpeg")])
    items: list[ScanItem] = []
    for i, f in enumerate(files):
        if progress:
            progress(i, len(files), f"Inlezen {f.name}")
        if not is_thermal_jpeg(f):
            items.append(ScanItem(f, None, None, 0, "", "", 0, 0, "geen FLIR-bestand"))
            continue
        try:
            im = read_thermal(f, load_visual=False)
            p = im.params
            ct = camera_time_of(p)
            ck = "nl" if is_phone_camera(p.camera_model) else clock
            items.append(ScanItem(f, ct, camera_to_utc(ct, ck), p.tz_offset_min, p.camera_model,
                                  p.camera_serial, p.emissivity, p.reflected_temp))
        except FlirFormatError as exc:
            items.append(ScanItem(f, None, None, 0, "", "", 0, 0, str(exc)))
        except Exception as exc:  # beschadigd bestand
            items.append(ScanItem(f, None, None, 0, "", "", 0, 0, f"onleesbaar: {exc}"))
    if progress:
        progress(len(files), len(files), "Klaar")
    return items


def group_sessions(items: list[ScanItem], gap_minutes: int = protocol.SESSION_GAP_MINUTES) -> list[list[ScanItem]]:
    """Verdeel opnames in groepen (huizen) op basis van tijdsgaten."""
    good = sorted([it for it in items if it.taken_utc and not it.error], key=lambda it: it.taken_utc)
    groups: list[list[ScanItem]] = []
    for it in good:
        if groups and (it.taken_utc - groups[-1][-1].taken_utc).total_seconds() <= gap_minutes * 60:
            groups[-1].append(it)
        else:
            groups.append([it])
    return groups


def create_project(items: list[ScanItem], root: Path, address: str, coaches: list[str],
                   place: str = "Leidschendam", progress: Progress | None = None,
                   clock: str = protocol.CAMERA_CLOCK_DEFAULT) -> Project:
    """Maak een projectmap, kopieer de originelen en vul de fotolijst."""
    first = min((it.taken_utc for it in items if it.taken_utc), default=None)
    prj = Project(address=address, place=place, coaches=coaches, camera_clock=clock,
                  scan_date=first.astimezone(TZ).date().isoformat() if first else date.today().isoformat())
    folder = Path(root) / prj.folder_name()
    n = 2
    base = folder
    while (folder / PROJECT_FILE).exists():
        folder = base.with_name(f"{base.name}_{n}")
        n += 1
    (folder / ORIGINALS_DIR).mkdir(parents=True, exist_ok=True)
    prj.path = folder
    for i, it in enumerate(sorted(items, key=lambda x: x.taken_utc or datetime.min.replace(tzinfo=timezone.utc))):
        if progress:
            progress(i, len(items), f"Kopiëren {it.path.name}")
        dest = folder / ORIGINALS_DIR / it.path.name
        if dest.exists() and dest.stat().st_size != it.path.stat().st_size:
            dest = dest.with_name(f"{dest.stem}_{i}{dest.suffix}")
        if not dest.exists():
            shutil.copy2(it.path, dest)
        prj.photos.append(Photo(
            file=f"{ORIGINALS_DIR}/{dest.name}", taken_utc=it.taken_utc.isoformat() if it.taken_utc else "",
            camera_time=it.camera_time.isoformat() if it.camera_time else "",
            camera_tz_min=it.camera_tz_min, camera_model=it.model, camera_serial=it.serial,
            camera_emissivity=it.emissivity, camera_reflected_temp=it.reflected,
            radiometric=not it.error, read_error=it.error))
    if progress:
        progress(len(items), len(items), "Klaar")
    prj.save(folder)
    return prj
