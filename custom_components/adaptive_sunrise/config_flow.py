"""Einrichtung über die Oberfläche, in Abschnitte gegliedert."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector as sel

from .const import (
    CONF_ADAPTIVE_LIGHTING,
    CONF_ALARM_ENTITY,
    CONF_AUTO_ON,
    CONF_DAY_ENTITY,
    CONF_DAY_KELVIN,
    CONF_EARLIEST,
    CONF_EVENING,
    CONF_EVENING_MIN,
    CONF_MORNING_MIN,
    CONF_EVENING_MINUTES,
    CONF_EVENING_OFF,
    CONF_EVENING_SCENE,
    CONF_EVENING_STYLE,
    CONF_EVENING_TIME,
    CONF_FADE_MINUTES,
    CONF_GRADIENT,
    CONF_LIGHTS,
    CONF_MAX_BRIGHTNESS,
    CONF_MODE,
    CONF_MORNING,
    CONF_MORNING_SCENE,
    CONF_OFF_AT_END,
    CONF_OVERRIDE,
    CONF_STYLE,
    CONF_WAKE_MINUTES,
    CONF_WEEKDAYS,
    DEFAULTS,
    DOMAIN,
    GRADIENT_NATURAL,
    GRADIENT_SKY,
    GRADIENTS,
    MODES,
    STYLES,
    WEEKDAYS,
)

SECTION_MORNING = "sunrise"
SECTION_EVENING = "sunset"
SECTION_LOOK = "look"


def _number(low: int, high: int, step: int, unit: str) -> sel.NumberSelector:
    return sel.NumberSelector(
        sel.NumberSelectorConfig(
            min=low,
            max=high,
            step=step,
            unit_of_measurement=unit,
            mode=sel.NumberSelectorMode.SLIDER,
        )
    )


def _choice(options: list[str], key: str, *, multiple: bool = False) -> sel.SelectSelector:
    return sel.SelectSelector(
        sel.SelectSelectorConfig(
            options=options,
            translation_key=key,
            multiple=multiple,
            mode=sel.SelectSelectorMode.DROPDOWN,
        )
    )


def _entity(domain: str | list[str], integration: str | None = None) -> sel.EntitySelector:
    config = sel.EntitySelectorConfig(domain=domain)
    if integration:
        config = sel.EntitySelectorConfig(domain=domain, integration=integration)
    return sel.EntitySelector(config)


# Abschnitt -> Felder (Schlüssel, Auswahl, optional ohne Vorgabe)
SECTIONS: dict[str, list[tuple[str, Any, bool]]] = {
    SECTION_MORNING: [
        (CONF_MORNING, sel.BooleanSelector(), False),
        (CONF_MODE, _choice(MODES, "mode"), False),
        (CONF_ALARM_ENTITY, _entity(["input_datetime", "sensor"]), True),
        (CONF_WAKE_MINUTES, _number(5, 120, 5, "min"), False),
        (CONF_EARLIEST, sel.TimeSelector(), False),
        (CONF_WEEKDAYS, _choice(WEEKDAYS, "weekday", multiple=True), False),
        (CONF_DAY_ENTITY, _entity(["binary_sensor", "input_boolean", "switch", "schedule"]), True),
        (CONF_AUTO_ON, sel.BooleanSelector(), False),
        (CONF_OVERRIDE, sel.BooleanSelector(), False),
        (CONF_MORNING_MIN, _number(1, 100, 1, "%"), False),
        (CONF_FADE_MINUTES, _number(0, 60, 1, "min"), False),
        (CONF_DAY_KELVIN, _number(2700, 6500, 100, "K"), False),
        (CONF_ADAPTIVE_LIGHTING, _entity("switch", "adaptive_lighting"), True),
        (CONF_OFF_AT_END, sel.BooleanSelector(), False),
    ],
    SECTION_EVENING: [
        (CONF_EVENING, sel.BooleanSelector(), False),
        (CONF_EVENING_TIME, sel.TimeSelector(), True),
        (CONF_EVENING_MINUTES, _number(5, 180, 5, "min"), False),
        (CONF_EVENING_MIN, _number(1, 100, 1, "%"), False),
        (CONF_EVENING_OFF, sel.BooleanSelector(), False),
    ],
    SECTION_LOOK: [
        (CONF_STYLE, _choice(STYLES, "style"), False),
        (CONF_MORNING_SCENE, _entity("scene", "hue"), True),
        (CONF_EVENING_STYLE, _choice(STYLES, "style"), False),
        (CONF_EVENING_SCENE, _entity("scene", "hue"), True),
        (CONF_GRADIENT, _choice([GRADIENT_NATURAL, GRADIENT_SKY, *GRADIENTS], "gradient"), False),
        (CONF_MAX_BRIGHTNESS, _number(10, 100, 5, "%"), False),
    ],
}
COLLAPSED = {SECTION_MORNING: False, SECTION_EVENING: True, SECTION_LOOK: True}


def _schema(values: dict[str, Any], *, with_name: bool) -> vol.Schema:
    """Formular mit den aktuellen Werten."""
    current = {**DEFAULTS, **values}
    current.setdefault(CONF_EVENING_STYLE, current[CONF_STYLE])
    fields: dict[Any, Any] = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=values.get(CONF_NAME, "Adaptive Sunrise"))] = (
            sel.TextSelector()
        )
    fields[
        vol.Required(CONF_LIGHTS, default=values.get(CONF_LIGHTS, vol.UNDEFINED))
    ] = sel.EntitySelector(sel.EntitySelectorConfig(domain="light", multiple=True))
    for name, items in SECTIONS.items():
        inner: dict[Any, Any] = {}
        for key, selector, optional in items:
            if optional:
                marker = vol.Optional(
                    key, description={"suggested_value": current.get(key)}
                )
            else:
                marker = vol.Required(key, default=current[key])
            inner[marker] = selector
        fields[vol.Required(name)] = section(
            vol.Schema(inner), {"collapsed": COLLAPSED[name]}
        )
    return vol.Schema(fields)


def _flatten(user_input: dict[str, Any]) -> dict[str, Any]:
    """Abschnitte auflösen: gespeichert wird flach wie bisher."""
    flat: dict[str, Any] = {}
    for key, value in user_input.items():
        if key in SECTIONS and isinstance(value, dict):
            flat.update({k: v for k, v in value.items() if v not in (None, "")})
        else:
            flat[key] = value
    return flat


class SunriseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Erste Einrichtung."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name, Lampen und Abschnitte."""
        if user_input is not None:
            options = _flatten(user_input)
            name = options.pop(CONF_NAME)
            return self.async_create_entry(title=name, data={}, options=options)
        return self.async_show_form(step_id="user", data_schema=_schema({}, with_name=True))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Spätere Änderungen."""
        return SunriseOptionsFlow()


class SunriseOptionsFlow(OptionsFlow):
    """Konfigurieren."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Alle Einstellungen in Abschnitten."""
        if user_input is not None:
            return self.async_create_entry(data=_flatten(user_input))
        return self.async_show_form(
            step_id="init",
            data_schema=_schema(dict(self.config_entry.options), with_name=False),
        )
