"""Sonnenstand und Farbverlauf (ohne Home-Assistant-Abhängigkeit)."""

from __future__ import annotations

import math

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from astral import Observer
from astral.sun import elevation, noon

START_ELEVATION = -6.0
END_ELEVATION = 6.0

# Sonnenhöhe in Grad, Rot, Grün, Blau, Helligkeit in %, Kelvin (für Lampen ohne Farbe)
# Gold-Töne mit wenig Blau: Hue zeigt pastellige Töne sonst lachsfarben
CURVE: tuple[tuple[float, ...], ...] = (
    (-6.0, 255, 40, 0, 1, 1800),
    (-4.0, 255, 50, 0, 8, 1800),
    (-2.0, 255, 65, 0, 20, 1850),
    (-0.8, 255, 80, 0, 32, 1900),
    (0.5, 255, 105, 8, 48, 2000),
    (1.5, 255, 125, 22, 62, 2200),
    (3.0, 255, 150, 28, 78, 2450),
    (4.5, 255, 168, 48, 90, 2950),
    (6.0, 255, 184, 72, 100, 3500),
)


# Himmel fern der Sonne: Sonnenhöhe, Rot, Grün, Blau
SKY: tuple[tuple[float, ...], ...] = (
    (-6.0, 80, 40, 150),
    (-4.0, 140, 50, 145),
    (-2.0, 215, 70, 115),
    (-0.8, 255, 90, 95),
    (0.5, 255, 115, 80),
    (1.5, 255, 135, 75),
    (3.0, 255, 158, 85),
    (4.5, 255, 177, 110),
    (6.0, 255, 193, 132),
)

# Beleuchtungsstärke bei klarem Himmel (Lux, horizontal) je Sonnenhöhe
ILLUMINANCE: tuple[tuple[float, float], ...] = (
    (-6.0, 3.4),
    (-4.0, 15.0),
    (-2.0, 70.0),
    (-0.8, 280.0),
    (0.0, 500.0),
    (1.5, 1200.0),
    (3.0, 2500.0),
    (4.5, 4200.0),
    (6.0, 6000.0),
)


# Anteil des echten Tageslichts an der Helligkeit (0 = gleichmäßig, 1 = wie draußen)
DAYLIGHT_WEIGHT = 0.5


def real_brightness(height: float) -> float:
    """Helligkeit in %, wie das echte Tageslicht wahrgenommen wird.

    Beleuchtungsstärke im Logarithmus interpoliert, auf +6° bezogen und in
    empfundene Helligkeit (CIE L*) umgerechnet. Mindestens 1 %.
    """
    height = min(max(height, START_ELEVATION), END_ELEVATION)
    for low, high in zip(ILLUMINANCE, ILLUMINANCE[1:]):
        if height <= high[0]:
            break
    part = (height - low[0]) / (high[0] - low[0])
    lux = math.exp(math.log(low[1]) + (math.log(high[1]) - math.log(low[1])) * part)
    ratio = lux / ILLUMINANCE[-1][1]
    lightness = 116 * ratio ** (1 / 3) - 16 if ratio > 0.008856 else 903.3 * ratio
    return max(1.0, min(100.0, lightness))


# So viel Grad hängt die fernste Lampe in der Dämmerung nach
SPREAD = 5.0


@dataclass(frozen=True)
class Look:
    """Farbe und Helligkeit zu einem Zeitpunkt."""

    rgb: tuple[int, int, int]
    brightness_pct: float
    kelvin: int
    xy: tuple[float, float] | None = None  # genaue Farbe für Hue (CIE xy), wenn gesetzt


def sun_elevation(observer: Observer, when: datetime) -> float:
    """Geometrische Sonnenhöhe in Grad."""
    return elevation(observer, when, with_refraction=False)


def look_at(height: float) -> Look:
    """Farbe und Helligkeit für eine Sonnenhöhe."""
    red, green, blue, pct, kelvin = _interpolate(CURVE, height)
    # Mittelweg: gleichmäßige Kurve und echtes Tageslicht zu gleichen Teilen
    brightness = pct + (real_brightness(height) - pct) * DAYLIGHT_WEIGHT
    return Look((round(red), round(green), round(blue)), brightness, round(kelvin))


def look_in_room(height: float, distance: float, *, sky: bool) -> Look:
    """Wie am Himmel: Das Licht breitet sich von der Sonne her aus.

    distance: 0 = Lampe bei der Sonne, 1 = am weitesten weg. Ferne Lampen
    kommen später, dunkler und röter und holen bis +6° vollständig auf.
    """
    height = min(max(height, START_ELEVATION), END_ELEVATION)
    remaining = (END_ELEVATION - height) / (END_ELEVATION - START_ELEVATION)
    look = look_at(height - SPREAD * distance * remaining)
    if not sky:
        return look
    sun = look_at(height).rgb
    rgb = tuple(
        round(a + (b - a) * distance) for a, b in zip(sun, _interpolate(SKY, height))
    )
    return Look(rgb, look.brightness_pct, look.kelvin)


def _interpolate(table: tuple[tuple[float, ...], ...], height: float) -> list[float]:
    """Werte einer Tabelle für eine Sonnenhöhe."""
    height = min(max(height, START_ELEVATION), END_ELEVATION)
    for low, high in zip(table, table[1:]):
        if height <= high[0]:
            break
    part = (height - low[0]) / (high[0] - low[0])
    return [a + (b - a) * part for a, b in zip(low[1:], high[1:])]


def _crossing(
    observer: Observer, before: datetime, after: datetime, target: float
) -> datetime | None:
    """Zeitpunkt, an dem die Sonne zwischen before und after die Höhe target kreuzt."""
    first, last = sun_elevation(observer, before), sun_elevation(observer, after)
    if not min(first, last) < target < max(first, last):
        return None
    rising = last > first
    low, high = before, after
    while high - low > timedelta(seconds=1):
        mid = low + (high - low) / 2
        if (sun_elevation(observer, mid) < target) == rising:
            low = mid
        else:
            high = mid
    return high


def sunrise_window(observer: Observer, day: date) -> tuple[datetime, datetime] | None:
    """Beginn (-6°) und Ende (+6°) am Vormittag, None wenn nicht erreicht."""
    top = noon(observer, day)
    bottom = top - timedelta(hours=12)
    start = _crossing(observer, bottom, top, START_ELEVATION)
    end = _crossing(observer, bottom, top, END_ELEVATION)
    return (start, end) if start and end else None


def sunset_window(observer: Observer, day: date) -> tuple[datetime, datetime] | None:
    """Beginn (+6°) und Ende (-6°) am Abend, None wenn nicht erreicht."""
    top = noon(observer, day)
    bottom = top + timedelta(hours=12)
    start = _crossing(observer, top, bottom, END_ELEVATION)
    end = _crossing(observer, top, bottom, START_ELEVATION)
    return (start, end) if start and end else None
