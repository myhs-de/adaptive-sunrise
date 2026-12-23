"""Nächster Wecker: wird z. B. per iPhone-Kurzbefehl gesetzt."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import SunriseConfigEntry
from .const import CONF_ALARM_ENTITY, DOMAIN
from .entity import SunriseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunriseConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Entität für den nächsten Wecker anlegen, außer ein eigener Helfer ist eingetragen."""
    if entry.runtime_data.options.get(CONF_ALARM_ENTITY):
        registry = er.async_get(hass)
        if entity_id := registry.async_get_entity_id(
            "datetime", DOMAIN, f"{entry.entry_id}_next_alarm"
        ):
            registry.async_remove(entity_id)
        return
    async_add_entities([NextAlarm(entry)])


class NextAlarm(SunriseEntity, DateTimeEntity, RestoreEntity):
    """Zu diesem Zeitpunkt ist es ganz hell (Start Wecker)."""

    _attr_icon = "mdi:alarm"

    def __init__(self, entry: SunriseConfigEntry) -> None:
        super().__init__(entry, "next_alarm")

    @property
    def native_value(self) -> datetime | None:
        """Gesetzter Wecker."""
        return self._controller.alarm_at

    async def async_added_to_hass(self) -> None:
        """Zuletzt gesetzten Wecker wiederherstellen."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and (value := dt_util.parse_datetime(last.state)):
            await self._controller.async_set_alarm(value)

    async def async_set_value(self, value: datetime) -> None:
        """Neuer Wecker, z. B. vom iPhone."""
        await self._controller.async_set_alarm(value)
