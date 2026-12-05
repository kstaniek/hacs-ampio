"""Home Assistant action for classic and valued native Ampio events."""

from collections.abc import Callable

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .native_events import async_send_event


def _integer(maximum: int) -> Callable[[object], int]:
    def validate(value: object) -> int:
        if type(value) is not int or not 0 <= value <= maximum:
            message = f"Expected an integer between 0 and {maximum}"
            raise vol.Invalid(message)
        return value

    return validate


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register once; resolve a currently loaded bridge on every invocation."""
    if hass.services.has_service(DOMAIN, "send_event"):
        return

    async def send(call: ServiceCall) -> None:
        entries = [
            entry
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
            and (
                not call.data.get("entry_id") or entry.entry_id == call.data["entry_id"]
            )
        ]
        if len(entries) != 1:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="native_event_connection"
            )
        await async_send_event(
            entries[0].runtime_data,
            call.data["event_number"],
            call.data.get("value"),
            source_can_id=call.data["source_can_id"],
        )

    hass.services.async_register(
        DOMAIN,
        "send_event",
        send,
        schema=vol.Schema(
            {
                vol.Optional("entry_id"): str,
                vol.Required("event_number"): _integer(65535),
                vol.Optional("value"): _integer(255),
                vol.Optional("source_can_id", default=0x0F000000): _integer(0x1FFFFFFF),
            }
        ),
    )
