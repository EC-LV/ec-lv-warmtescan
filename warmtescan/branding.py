"""Logo en icoon van EC-LV: staan niet in de openbare repository, maar lokaal op de pc.

Zoekvolgorde per bestand:
  1. %LOCALAPPDATA%\\EC-LV Warmtescan\\branding\\   (gezet door de eerste installatie; updates laten dit staan)
  2. warmtescan/assets/branding/                    (alleen in de interne zip en bij ontwikkeling; niet in git)
  3. neutrale reserve uit warmtescan/assets/         (alleen voor het icoon; zonder logo komt er tekst in het rapport)
"""

from __future__ import annotations

import os
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
ORG_NAME = "Energy Common Leidschendam-Voorburg"


def local_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "EC-LV Warmtescan" / "branding"


def _find(name: str) -> Path | None:
    for d in (local_dir(), ASSETS / "branding"):
        f = d / name
        if f.is_file():
            return f
    return None


def logo() -> Path | None:
    """Het EC-LV-logo (breed, 282x64), of None als het niet op deze pc staat."""
    return _find("logo_eclv.png")


def icon_png() -> Path:
    return _find("icon.png") or (ASSETS / "app_icon.png")


def icon_ico() -> Path:
    return _find("icon.ico") or (ASSETS / "app_icon.ico")
