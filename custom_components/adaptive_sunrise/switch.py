"""Schalter: Sonnenaufgang und Sonnenuntergang ein und aus."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SunriseConfigEntry
from .const import CONF_EVENING, CONF_MORNING
from .entity import SunriseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunriseConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Schalter anlegen."""
    async_add_entities(
        [
            OptionSwitch(entry, CONF_MORNING, "mdi:weather-sunset-up"),
            OptionSwitch(entry, CONF_EVENING, "mdi:weather-sunset-down"),
        ]
    )


class OptionSwitch(SunriseEntity, SwitchEntity):
    """Sonnenaufgang bzw. Sonnenuntergang ein- und ausschalten, wird gespeichert."""

    def __init__(self, entry: SunriseConfigEntry, key: str, icon: str) -> None:
        super().__init__(entry, key)
        self._entry = entry
        self._key = key
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        """Aktiv?"""
        return bool(self._controller.options[self._key])

    async def _async_store(self, value: bool) -> None:
        self.hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, self._key: value}
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Aktivieren."""
        await self._async_store(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Deaktivieren, ein laufender Ablauf dieser Art endet sofort."""
        await self._async_store(False)
