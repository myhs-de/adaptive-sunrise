"""Ereignisse für eigene Automationen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SunriseConfigEntry
from .const import EVENT_TYPES
from .entity import SunriseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunriseConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Ereignis-Entität anlegen."""
    async_add_entities([SunriseEvent(entry)])


class SunriseEvent(SunriseEntity, EventEntity):
    """Meldet Beginn, Weckzeit, Ende, Schlummern, Auslassen und Handsteuerung."""

    _attr_event_types = EVENT_TYPES
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:bell-ring-outline"

    def __init__(self, entry: SunriseConfigEntry) -> None:
        super().__init__(entry, "events")

    async def async_added_to_hass(self) -> None:
        """Beim Controller anmelden (ohne Zustand bei jedem Schritt)."""
        await EventEntity.async_added_to_hass(self)
        listeners = self._controller.event_listeners
        listeners.append(self._handle)
        self.async_on_remove(lambda: listeners.remove(self._handle))

    @callback
    def _handle(self, event_type: str, data: dict[str, Any]) -> None:
        self._trigger_event(event_type, data)
        self.async_write_ha_state()
