"""Zonsopkomst en begin van de burgerlijke schemering, via het pakket astral
(NOAA-algoritme, nauwkeurig tot circa een minuut)."""

from __future__ import annotations

from datetime import date, datetime

from astral import Observer
from astral.sun import dawn, sunrise


def sunrise_utc(d: date, lat: float, lon: float) -> datetime | None:
    try:
        return sunrise(Observer(lat, lon), d)
    except ValueError:
        return None


def civil_dawn_utc(d: date, lat: float, lon: float) -> datetime | None:
    try:
        return dawn(Observer(lat, lon), d)
    except ValueError:
        return None
