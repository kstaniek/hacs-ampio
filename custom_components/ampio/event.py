"""Expose physical Ampio button inputs as Home Assistant event entities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aioampio.controllers.events import EventType
from homeassistant.components.event import (
    ButtonEventType,
    EventDeviceClass,
    EventEntity,
    EventEntityDescription,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .entity import AmpioBaseEntity
from .event_config import motion_events
from .locations import resolved_area_name
from .native_event_config import native_event_definitions
from .native_event_entity import NativeEventEntity
from .native_events import event_data
from .utils import entity_area, entity_object_id, qualified_resource_id

if TYPE_CHECKING:
    from asyncio import Task

    from aioampio.controllers.touch_buttons import TouchButtonsController
    from aioampio.models.binary_sensor import BinarySensor
    from aioampio.models.touch_button import TouchButton
    from aioampio.native_events import NativeEvent
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .bridge import AmpioBridge, AmpioConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AmpioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up touch events when the installed library supports physical inputs."""
    bridge = config_entry.runtime_data
    if getattr(bridge.api, "native_events", None) is not None:
        async_add_entities(
            AmpioNativeEvent(bridge, definition, "event")
            for definition in native_event_definitions(bridge.ampio_config)
        )
    for uid, module, raw in motion_events(bridge.ampio_config):
        source_id = qualified_resource_id(raw["id"], module["can_id"])
        resource = next(
            (r for r in bridge.api.binary_sensors if r.id == source_id), None
        )
        if resource:
            async_add_entities([AmpioMotionEvent(bridge, resource, uid)])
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
    """A physical button input that reports actions without sending commands."""

    entity_description = EventEntityDescription(
        key="ampio_touch_button",
        translation_key="touch_button",
        has_entity_name=False,
        device_class=EventDeviceClass.BUTTON,
        event_types=[
            ButtonEventType.PRESS_START,
            ButtonEventType.PRESS_END,
            "long_press",
            "double_press",
        ],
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
            {
                "press": ButtonEventType.PRESS_START,
                "release": ButtonEventType.PRESS_END,
            }.get(resource.event_type, resource.event_type),
            {"event_sequence": resource.event_sequence, "pressed": resource.pressed},
        )
        self.async_write_ha_state()


class AmpioMotionEvent(AmpioBaseEntity, EventEntity):
    """Optional rising-edge companion; the source binary sensor stays intact."""

    entity_description = EventEntityDescription(
        key="ampio_motion_event",
        has_entity_name=False,
        device_class=EventDeviceClass.MOTION,
        event_types=["motion_detected"],
    )

    def __init__(
        self, bridge: AmpioBridge, resource: BinarySensor, unique_id: str
    ) -> None:
        """Retain the source's physical owner and give the companion its own ID."""
        super().__init__(bridge, bridge.api.binary_sensors, resource)
        self._attr_unique_id = unique_id
        self._attr_name = f"{resource.name} · wykrycie ruchu"
        self._attr_entity_registry_enabled_default = bridge.exposure.get(
            f"event|{unique_id}", True
        )
        self._suggest_area = (
            er.async_get(bridge.hass).async_get_entity_id("event", DOMAIN, unique_id)
            is None
        )
        area = resolved_area_name(
            bridge.hass,
            bridge.config_entry,
            entity_area(resource.area, self.device.area if self.device else None),
        )
        self.entity_id = f"event.{entity_object_id(self._attr_name, unique_id, area)}"
        self._motion_baseline = resource.state
        self._fresh_during_gap = False
        self._sequence = 0
        self._baseline_task: Task | None = None

    async def async_added_to_hass(self) -> None:
        """Subscribe to source state and availability without replaying detection."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_baseline_task)
        if self.bridge.traffic is not None:
            self.async_on_remove(
                self.bridge.traffic.subscribe(
                    self.device.can_id, self._availability_changed
                )
            )
            self.async_on_remove(
                self.bridge.traffic.subscribe_reconnects(self._reset_motion)
            )

    @callback
    def _reset_motion(self) -> None:
        self._motion_baseline = None
        self._fresh_during_gap = False
        self._cancel_baseline_task()
        # A first fresh False may equal the cached pre-gap value. Invalidate the
        # decoded topic so it is delivered as a baseline instead of being lost
        # to StateStore deduplication. No packet or source value is synthesized.
        invalidate = getattr(self.bridge.api.state_store, "invalidate", None)
        if invalidate is not None:
            topic = f"{self.resource.owner}.{self.resource.states[0]}"
            self._baseline_task = self.hass.async_create_task(invalidate([topic]))

    @callback
    def _cancel_baseline_task(self) -> None:
        if self._baseline_task is not None:
            self._baseline_task.cancel()
            self._baseline_task = None

    @callback
    def _availability_changed(self) -> None:
        if not self.available:
            self._reset_motion()
        elif not self._fresh_during_gap:
            self._motion_baseline = None
        self._fresh_during_gap = False

    @callback
    def on_update(self) -> None:
        """Emit on a known rising edge, independently of the primary HA sensor."""
        state = self.resource.state
        if not self.bridge.api.connected:
            self._reset_motion()
            return
        if not self.available:
            self._motion_baseline = state
            self._fresh_during_gap = True
            return
        previous, self._motion_baseline = self._motion_baseline, state
        if previous is False and state is True:
            self._sequence += 1
            self._trigger_event("motion_detected", {"event_sequence": self._sequence})


class AmpioNativeEvent(NativeEventEntity, EventEntity):
    """One named receiver; every matching live occurrence has its own timestamp."""

    entity_description = EventEntityDescription(
        key="ampio_native_event", has_entity_name=False, event_types=["received"]
    )

    async def async_added_to_hass(self) -> None:
        """Subscribe without replay and automatically remove the subscription."""
        await super().async_added_to_hass()
        self.async_on_remove(self.bridge.api.native_events.subscribe(self._received))

    @callback
    def _received(self, event: NativeEvent) -> None:
        if (
            event.number != self.definition.number
            or event.protocol != self.definition.format
        ):
            return
        self._trigger_event("received", event_data(event))
        self.async_write_ha_state()
