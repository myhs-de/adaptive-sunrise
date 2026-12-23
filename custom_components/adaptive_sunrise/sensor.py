"""Sensoren: nächster Sonnenaufgang und Fortschritt."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import SunriseConfigEntry
from .entity import SunriseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunriseConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    async_add_entities(
        [
            AlarmSensor(entry),
            NextSensor(entry, "next_start", end=False),
            NextSensor(entry, "next_bright", end=True),
            ProgressSensor(entry),
        ]
    )


class AlarmSensor(SunriseEntity, SensorEntity):
    """Nächster Wecker, leer wenn keiner gestellt ist."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:alarm"

    def __init__(self, entry: SunriseConfigEntry) -> None:
        super().__init__(entry, "alarm")

    @property
    def native_value(self) -> datetime | None:
        """Zeitpunkt des nächsten Weckers."""
        return self._controller.alarm


class NextSensor(SunriseEntity, SensorEntity):
    """Beginn oder Ende (ganz hell) des nächsten Sonnenaufgangs."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, entry: SunriseConfigEntry, key: str, *, end: bool) -> None:
        super().__init__(entry, key)
        self._end = end
        if not end:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        self._attr_icon = "mdi:weather-sunny" if end else "mdi:weather-sunset-up"

    @property
    def native_value(self) -> datetime | None:
        """Zeitpunkt, oder leer wenn pausiert."""
        ctrl = self._controller
        morning = ctrl.next_morning if ctrl.enabled else None
        if morning is None:
            return None
        return morning.end if self._end else morning.start


class ProgressSensor(SunriseEntity, SensorEntity):
    """Wie weit der laufende Ablauf ist, mit dem Stand als Attribute."""

    _unrecorded_attributes = frozenset(
        {
            "beginn",
            "ende",
            "sonnenhoehe",
            "helligkeit",
            "rgb_farbe",
            "folgende_lampen",
            "manuell_gesteuert",
        }
    )

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:progress-clock"

    def __init__(self, entry: SunriseConfigEntry) -> None:
        super().__init__(entry, "progress")

    @property
    def native_value(self) -> int | None:
        """0 bis 100 %, oder leer wenn nichts läuft."""
        return self._controller.progress

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Aktueller Stand."""
        ctrl = self._controller
        session = ctrl.session
        running = session is not None and ctrl.look is not None
        planned = ctrl.planned if ctrl.enabled else None
        return {
            "laeuft": running,
            "ablauf": session.kind if session else None,
            "beginn": dt_util.as_local(planned.start) if planned else None,
            "ende": dt_util.as_local(planned.end) if planned else None,
            "sonnenhoehe": round(ctrl.elevation, 2) if running else None,
            "helligkeit": round(ctrl.look.brightness_pct) if running else None,
            "rgb_farbe": list(ctrl.look.rgb) if running else None,
            "folgende_lampen": sorted(ctrl.following),
            "manuell_gesteuert": sorted(ctrl.manual),
        }
