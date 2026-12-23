"""Adaptive Sunrise: Lampen folgen morgens und abends der Sonne."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.start import async_at_started

from .const import CONF_EVENING_STYLE, CONF_STYLE, DEFAULTS, DOMAIN, LIVE_KEYS
from .controller import SunriseController
from .services import async_setup_services

PLATFORMS = [
    Platform.DATETIME,
    Platform.EVENT,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]

type SunriseConfigEntry = ConfigEntry[SunriseController]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste der Integration einrichten."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SunriseConfigEntry) -> bool:
    """Eintrag einrichten."""
    entry.runtime_data = SunriseController(hass, dict(entry.options))
    entry.async_on_unload(entry.runtime_data.async_shutdown)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    _remove_old_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    controller = entry.runtime_data

    async def start(_hass: HomeAssistant | None = None) -> None:
        await controller.async_enable(turn_on=False)

    async def location_changed(_event: Event) -> None:
        await start()

    # erst loslegen, wenn alle Lampen geladen sind
    entry.async_on_unload(async_at_started(hass, start))
    entry.async_on_unload(
        hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, location_changed)
    )
    return True


def _remove_old_entities(hass: HomeAssistant, entry: SunriseConfigEntry) -> None:
    """Entitäten früherer Versionen entfernen (u. a. Hauptschalter und Weckzeiten pro Tag)."""
    registry = er.async_get(hass)
    old = {
        entry.entry_id,
        f"{entry.entry_id}_simulation",
        f"{entry.entry_id}_skip",
        f"{entry.entry_id}_snooze",
        *(
            f"{entry.entry_id}_alarm_{day}"
            for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
        ),
    }
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id in old:
            registry.async_remove(entity.entity_id)


async def _async_reload(hass: HomeAssistant, entry: SunriseConfigEntry) -> None:
    """Nur Darstellung oder Start geändert: ohne Neustart umschalten, sonst neu laden."""
    controller = entry.runtime_data
    new = {**DEFAULTS, **entry.options}
    if CONF_EVENING_STYLE not in entry.options:
        new[CONF_EVENING_STYLE] = new[CONF_STYLE]

    def rest(options: dict) -> dict:
        return {key: value for key, value in options.items() if key not in LIVE_KEYS}

    if rest(new) == rest(controller.options):
        await controller.async_set_live(new)
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SunriseConfigEntry) -> bool:
    """Eintrag entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
