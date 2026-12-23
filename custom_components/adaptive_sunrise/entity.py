"""Gemeinsame Grundlage aller Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import SunriseConfigEntry
from .const import DOMAIN


class SunriseEntity(Entity):
    """Gehört zum Gerät des Eintrags und folgt jedem Schritt."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: SunriseConfigEntry, key: str | None) -> None:
        self._controller = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_{key}" if key else entry.entry_id
        if key:
            self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Bei jeder Änderung den Zustand schreiben."""
        await super().async_added_to_hass()
        listeners = self._controller.update_listeners
        listeners.append(self.async_write_ha_state)
        self.async_on_remove(lambda: listeners.remove(self.async_write_ha_state))
