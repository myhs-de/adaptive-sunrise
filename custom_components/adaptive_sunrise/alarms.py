"""iPhone-Wecker als Text lesen und den nächsten Weckzeitpunkt bestimmen.

Format je Wecker: ``[aktiv|]HH:MM|Wiederholen``, mehrere getrennt durch ``;``.
Wochentage dürfen je in einer eigenen Zeile stehen (so liefert iOS sie). ``Wiederholen`` so, wie die Kurzbefehle-App es ausgibt,
z. B. ``Nie``, ``Jeden Tag``, ``Wochentags``, ``Wochenende`` oder
``Montag, Mittwoch`` (Deutsch oder Englisch, auch abgekürzt).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta, tzinfo
import re

WEEKDAY_NAMES = {
    0: ("mo", "mon", "montag", "monday", "montags", "mondays"),
    1: ("di", "tue", "tues", "dienstag", "tuesday", "dienstags", "tuesdays"),
    2: ("mi", "wed", "mittwoch", "wednesday", "mittwochs", "wednesdays"),
    3: ("do", "thu", "thur", "thurs", "donnerstag", "thursday", "donnerstags", "thursdays"),
    4: ("fr", "fri", "freitag", "friday", "freitags", "fridays"),
    5: ("sa", "sat", "samstag", "sonnabend", "saturday", "samstags", "saturdays"),
    6: ("so", "sun", "sonntag", "sunday", "sonntags", "sundays"),
}
DAY_LOOKUP = {name: day for day, names in WEEKDAY_NAMES.items() for name in names}
EVERY_DAY = ("jeden tag", "täglich", "taeglich", "every day", "everyday", "daily", "immer")
WEEKDAYS_WORDS = ("wochentags", "werktags", "an wochentagen", "weekdays", "every weekday")
WEEKEND_WORDS = ("wochenende", "am wochenende", "weekends", "weekend", "every weekend")
NEVER_WORDS = ("", "nie", "never", "keine", "none", "einmalig", "once", "nein", "no", "false")
OFF_WORDS = ("nein", "no", "false", "falsch", "aus", "off", "0", "deaktiviert", "disabled")


@dataclass(frozen=True)
class Alarm:
    """Ein Wecker: Uhrzeit und Wochentage (leer = einmalig)."""

    clock: time
    days: frozenset[int]


def _parse_time(text: str) -> time | None:
    match = re.search(r"(\d{1,2})\s*[:.]\s*(\d{1,2})(?!\d)\s*([ap]\.?\s?m\.?)?", text.lower())
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if suffix := match.group(3):
        hour = hour % 12 + (12 if suffix.startswith("p") else 0)
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def _parse_days(text: str) -> frozenset[int] | None:
    """Wochentage aus dem Wiederholen-Text, leer für einmalig, None wenn unklar."""
    text = text.strip().lower()
    if text in NEVER_WORDS:
        return frozenset()
    if any(word in text for word in EVERY_DAY):
        return frozenset(range(7))
    days: set[int] = set()
    if any(word in text for word in WEEKDAYS_WORDS):
        days |= {0, 1, 2, 3, 4}
    if any(word in text for word in WEEKEND_WORDS):
        days |= {5, 6}
    for token in re.split(r"[^a-zäöüß]+", text):
        if token in DAY_LOOKUP:
            days.add(DAY_LOOKUP[token])
    return frozenset(days) if days else None


def parse_alarms(text: str) -> list[Alarm]:
    """Alle aktiven Wecker aus dem Text des Kurzbefehls."""
    # Einträge mit ; getrennt; Wochentage kommen von iOS oft je in eigener Zeile.
    # Eine Zeile ohne | gehört deshalb zum Eintrag davor.
    entries: list[str] = []
    for chunk in text.split(";"):
        for line in chunk.splitlines() or [chunk]:
            if "|" in line or not entries:
                entries.append(line)
            else:
                entries[-1] += ", " + line
    alarms = []
    for entry in entries:
        parts = [part.strip() for part in entry.split("|")]
        if not parts or not parts[0]:
            continue
        if len(parts) >= 3:
            if parts[0].lower() in OFF_WORDS:
                continue
            parts = parts[1:]
        clock = _parse_time(parts[0])
        days = _parse_days(parts[1] if len(parts) > 1 else "")
        if clock is not None and days is not None:
            alarms.append(Alarm(clock, days))
    return alarms


def next_alarm(alarms: list[Alarm], now: datetime, zone: tzinfo) -> datetime | None:
    """Nächster Weckzeitpunkt nach jetzt, oder None ohne aktiven Wecker."""
    local = now.astimezone(zone)
    best: datetime | None = None
    for alarm in alarms:
        for offset in range(8):
            day = local.date() + timedelta(days=offset)
            if alarm.days and day.weekday() not in alarm.days:
                continue
            moment = datetime.combine(day, alarm.clock, tzinfo=zone)
            if moment > local:
                if best is None or moment < best:
                    best = moment
                break
    return best
