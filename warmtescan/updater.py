"""Updates via GitHub-releases.

Een release heet 'v0.2.6' en heeft twee bijlagen:
  ec-lv-warmtescan-0.2.6.zip   de programmabestanden met Installeren.bat/installeren.ps1 (zonder logo)
  SHA256SUMS.txt               controlegetal(len): '<sha256>  <bestandsnaam>' per regel

Het programma haalt de zip op, controleert het controlegetal, pakt uit in een tijdelijke map en start
installeren.ps1 -Bijwerken. Dat script wacht tot het programma dicht is, werkt bij en start het opnieuw.
Het adres staat in protocol.UPDATE_REPO; later kan dat een andere bron worden.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import protocol
from .version import APP_VERSION

UA = {"User-Agent": "ec-lv-warmtescan-updater", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


@dataclass
class Release:
    version: str
    tag: str
    notes: str
    html_url: str
    zip_name: str
    zip_url: str
    sums_url: str


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(remote: str, current: str = APP_VERSION) -> bool:
    return parse_version(remote) > parse_version(current)


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def latest(timeout: float = 10.0) -> Release | None:
    """De nieuwste release, of None als er (nog) geen is."""
    url = f"https://api.github.com/repos/{protocol.UPDATE_REPO}/releases/latest"
    try:
        data = json.loads(_get(url, timeout).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise UpdateError(f"GitHub gaf foutcode {exc.code}") from exc
    except Exception as exc:
        raise UpdateError(f"geen verbinding met GitHub: {exc}") from exc
    assets = {a.get("name", ""): a.get("browser_download_url", "") for a in data.get("assets", [])}
    zips = [n for n in assets if n.lower().endswith(".zip")]
    if not zips or "SHA256SUMS.txt" not in assets:
        raise UpdateError("de release mist de zip of het bestand met controlegetallen")
    tag = data.get("tag_name", "")
    return Release(version=tag.lstrip("vV"), tag=tag, notes=(data.get("body") or "").strip(),
                   html_url=data.get("html_url", ""), zip_name=zips[0], zip_url=assets[zips[0]],
                   sums_url=assets["SHA256SUMS.txt"])


def download(rel: Release, dest: Path, progress=None, timeout: float = 30.0) -> Path:
    """Download de zip naar dest en controleer het controlegetal. Geeft het pad van de zip."""
    sums = _get(rel.sums_url, timeout).decode("utf-8", "replace")
    want = None
    for line in sums.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1].lstrip("*") == rel.zip_name:
            want = parts[0].lower()
    if not want or not re.fullmatch(r"[0-9a-f]{64}", want):
        raise UpdateError("geen geldig controlegetal voor de zip gevonden")
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / rel.zip_name
    req = urllib.request.Request(rel.zip_url, headers={"User-Agent": UA["User-Agent"]})
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=timeout) as r, open(out, "wb") as fh:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(65536)
            if not chunk:
                break
            fh.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if h.hexdigest() != want:
        out.unlink(missing_ok=True)
        raise UpdateError("de gedownloade zip is beschadigd of klopt niet (controlegetal wijkt af)")
    return out


def extract(zip_path: Path, dest: Path) -> Path:
    """Pak veilig uit en geef het pad van installeren.ps1."""
    dest = dest.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for m in z.infolist():
            target = (dest / m.filename).resolve()
            if not str(target).startswith(str(dest)):
                raise UpdateError("ongeldig pad in de zip")
        z.extractall(dest)
    found = sorted(dest.rglob("installeren.ps1"), key=lambda p: len(p.parts))
    if not found:
        raise UpdateError("installeren.ps1 niet gevonden in de update")
    return found[0]


def can_self_update() -> bool:
    """Alleen op Windows, en alleen als het programma via het installatiescript is geïnstalleerd."""
    if sys.platform != "win32":
        return False
    base = os.environ.get("LOCALAPPDATA", "")
    return bool(base) and Path(sys.executable).resolve().as_posix().lower().startswith(
        (Path(base) / "Programs" / "EC-LV Warmtescan").resolve().as_posix().lower())


def start_installer(ps1: Path) -> None:
    """Start het installatiescript in een eigen venster; het wacht tot dit programma is afgesloten."""
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), "-Bijwerken"],
                     cwd=str(ps1.parent), creationflags=flags, close_fds=True)


def work_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="ec-lv-warmtescan-update-"))
