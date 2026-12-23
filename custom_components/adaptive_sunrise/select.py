"""Auswahl von Start (echte Sonne oder Wecker) und Darstellung."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import SunriseConfigEntry
from .const import CONF_EVENING_STYLE, CONF_MODE, CONF_STYLE, MODES, STYLES
from .entity import SunriseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SunriseConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Auswahl anlegen."""
    async_add_entities(
        [
            OptionSelect(entry, CONF_MODE, MODES, "mdi:alarm"),
            OptionSelect(entry, CONF_STYLE, STYLES, "mdi:weather-sunset-up"),
            OptionSelect(entry, CONF_EVENING_STYLE, STYLES, "mdi:weather-sunset-down"),
        ]
    )


class OptionSelect(SunriseEntity, SelectEntity):
    """Wird in den Einstellungen gespeichert und gilt sofort."""

    def __init__(
        self, entry: SunriseConfigEntry, key: str, options: list[str], icon: str
    ) -> None:
        super().__init__(entry, key)
        self._entry = entry
        self._key = key
        self._attr_options = options
        self._attr_icon = icon
        if key != CONF_MODE:
            # Darstellung: selten geändert, im Gerät unter „Konfiguration“
            self._attr_entity_category = EntityCategory.CONFIG

    @property
    def current_option(self) -> str:
        """Aktuelle Auswahl."""
        return self._controller.options[self._key]

    async def async_select_option(self, option: str) -> None:
        """In den Einstellungen speichern, die Integration wechselt ohne Neustart."""
        self.hass.config_entries.async_update_entry(
            self._entry, options={**self._entry.options, self._key: option}
        )
