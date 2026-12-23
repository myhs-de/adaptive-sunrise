"""Dienst: alle iPhone-Wecker übernehmen und den nächsten setzen."""

from __future__ import annotations

from datetime import datetime
import logging

import voluptuous as vol

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .alarms import next_alarm, parse_alarms
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# ohne aktiven Wecker: eine vergangene Zeit, dann gilt in Adaptive Sunrise die Sonne
NO_ALARM = datetime(2000, 1, 1)

SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Required("alarms"): vol.Any(cv.string, [cv.string], None),
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Dienst registrieren."""

    async def set_iphone_alarms(call: ServiceCall) -> None:
        zone = dt_util.get_default_time_zone()
        raw = call.data["alarms"] or ""
        # manche Kurzbefehle schicken eine Liste statt eines Textes
        text = ";".join(raw) if isinstance(raw, list) else raw
        alarms = parse_alarms(text)
        moment = next_alarm(alarms, dt_util.utcnow(), zone)
        if text.strip() and not alarms:
            _LOGGER.warning("iPhone-Wecker: keinen Wecker erkannt in %r", text)
        else:
            _LOGGER.info("iPhone-Wecker: %r -> %s", text, moment)
        local = dt_util.as_local(moment) if moment else NO_ALARM.replace(tzinfo=zone)
        for entity_id in call.data[ATTR_ENTITY_ID]:
            domain = entity_id.split(".", 1)[0]
            if domain == "input_datetime":
                await hass.services.async_call(
                    "input_datetime",
                    "set_datetime",
                    {
                        ATTR_ENTITY_ID: entity_id,
                        "datetime": local.strftime("%Y-%m-%d %H:%M:%S"),
                    },
                    blocking=True,
                    context=call.context,
                )
            elif domain == "datetime":
                await hass.services.async_call(
                    "datetime",
                    "set_value",
                    {ATTR_ENTITY_ID: entity_id, "datetime": local},
                    blocking=True,
                    context=call.context,
                )
            else:
                raise ServiceValidationError(
                    f"{entity_id}: nur input_datetime oder datetime möglich"
                )

    hass.services.async_register(DOMAIN, "set_iphone_alarms", set_iphone_alarms, SCHEMA)
