"""Bridge native Ampio occurrences to HA and send explicitly requested events."""

from __future__ import annotations

from typing import TYPE_CHECKING

from can import CanError
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN

if TYPE_CHECKING:
    from aioampio.native_events import NativeEvent

    from .bridge import AmpioBridge

EVENT_RECEIVED = "ampio_native_event"


def event_data(event: NativeEvent) -> dict:
    """Use stable attributes for bus events and named event entities."""
    return {
        "event_number": event.number,
        "value": event.value,
        "protocol": event.protocol,
        "source_can_id": event.source_can_id,
        "source_can_id_hex": f"0x{event.source_can_id:08X}",
        "sequence": event.sequence,
        "received_at": event.received_at.isoformat(),
    }


@callback
def async_subscribe_native_events(bridge: AmpioBridge) -> None:
    """Listen to all senders, without replaying stored states at startup."""
    if (events := getattr(bridge.api, "native_events", None)) is None:
        return

    @callback
    def received(event: NativeEvent) -> None:
        bridge.hass.bus.async_fire(
            EVENT_RECEIVED,
            {"entry_id": bridge.config_entry.entry_id, **event_data(event)},
        )

    bridge.config_entry.async_on_unload(events.subscribe(received))


async def async_send_event(
    bridge: AmpioBridge,
    number: int,
    value: int | None = None,
    *,
    source_can_id: int = 0x0F000000,
) -> None:
    """Send once through aioampio; reception requires an actual incoming frame."""
    if (events := getattr(bridge.api, "native_events", None)) is None:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="native_events_unsupported"
        )
    try:
        await events.send(number, value, source_can_id=source_can_id)
    except (OSError, CanError) as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="command_failed"
        ) from err
