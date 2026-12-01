"""Expose physical Ampio touch inputs as Home Assistant event entities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aioampio.controllers.events import EventType
from homeassistant.components.event import (
    EventDeviceClass,
    EventEntity,
    EventEntityDescription,
)
from homeassistant.core import HomeAssistant, callback

from .entity import AmpioBaseEntity

if TYPE_CHECKING:
    from aioampio.controllers.touch_buttons import TouchButtonsController
    from aioampio.models.touch_button import TouchButton
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .bridge import AmpioBridge, AmpioConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AmpioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up touch events when the installed library supports physical inputs."""
    bridge = config_entry.runtime_data
    # Keep the existing compatibility matrix working with older aioampio releases.
    if (controller := getattr(bridge.api, "touch_buttons", None)) is None:
        return

    @callback
    def async_add_button(event_type: EventType, resource: TouchButton) -> None:
        async_add_entities([AmpioTouchButton(bridge, controller, resource)])

    async_add_entities(
        AmpioTouchButton(bridge, controller, resource) for resource in controller
    )
    config_entry.async_on_unload(
        controller.subscribe(async_add_button, event_filter=EventType.RESOURCE_ADDED)
    )


class AmpioTouchButton(AmpioBaseEntity, EventEntity):
    """A physical touch field that reports actions without sending commands."""

    entity_description = EventEntityDescription(
        key="ampio_touch_button",
        translation_key="touch_button",
        has_entity_name=False,
        device_class=EventDeviceClass.BUTTON,
        event_types=["press", "release", "long_press", "double_press"],
    )

    def __init__(
        self,
        bridge: AmpioBridge,
        controller: TouchButtonsController,
        resource: TouchButton,
    ) -> None:
        """Retain the library's stable identity, owning device, and availability."""
        super().__init__(bridge, controller, resource)

    async def async_added_to_hass(self) -> None:
        """Subscribe only to new gestures; never replay a resource's last action."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self.controller.subscribe(
                self._handle_button_event,
                self.resource.id,
                EventType.BUTTON_EVENT,
            )
        )

    @callback
    def _handle_button_event(
        self, event_type: EventType, resource: TouchButton
    ) -> None:
        """Give every received gesture its own event-entity timestamp."""
        if resource.event_type is None:
            return
        self.resource = resource
        self._trigger_event(
            resource.event_type,
            {"event_sequence": resource.event_sequence, "pressed": resource.pressed},
        )
        self.async_write_ha_state()
