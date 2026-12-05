"""Explicit native Ampio event transmitters."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .bridge import AmpioConfigEntry

from .native_event_config import native_event_definitions
from .native_event_entity import NativeEventEntity
from .native_events import async_send_event


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AmpioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Register named send buttons independently of event reception."""
    bridge = config_entry.runtime_data
    if getattr(bridge.api, "native_events", None) is not None:
        async_add_entities(
            AmpioSendEvent(bridge, definition, "button")
            for definition in native_event_definitions(bridge.ampio_config)
        )


class AmpioSendEvent(NativeEventEntity, ButtonEntity):
    """Send one configured event only on an explicit HA button press."""

    async def async_press(self) -> None:
        """Use no value for classic pulses; zero is a valid Ampio 2.0 value."""
        event = self.definition
        await async_send_event(
            self.bridge,
            event.number,
            event.value if event.format == "valued" else None,
        )
