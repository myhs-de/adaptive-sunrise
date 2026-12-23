"""Eigene Weckzeit, gilt jeden Tag."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import SunriseConfigEntry
from .entity import SunriseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunriseConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Weckzeit anlegen."""
    async_add_entities([WakeTime(entry)])


class WakeTime(SunriseEntity, TimeEntity, RestoreEntity):
    """Zu dieser Uhrzeit ist es jeden Tag ganz hell (Start Wecker eigene Zeit)."""

    _attr_icon = "mdi:alarm"

    def __init__(self, entry: SunriseConfigEntry) -> None:
        super().__init__(entry, "wake_time")

    @property
    def native_value(self) -> time:
        """Aktuelle Weckzeit."""
        return self._controller.wake_time

    async def async_added_to_hass(self) -> None:
        """Zuletzt eingestellte Weckzeit wiederherstellen."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and (value := dt_util.parse_time(last.state)):
            await self._controller.async_set_wake_time(value)

    async def async_set_value(self, value: time) -> None:
        """Neue Weckzeit."""
        await self._controller.async_set_wake_time(value)
