"""Expose the panel buzzer as a finite, write-only Home Assistant siren."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from aioampio.controllers.events import EventType
from homeassistant.components.siren import SirenEntity, SirenEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError

from .entity import AmpioBaseEntity

if TYPE_CHECKING:
    from aioampio.controllers.panel_buzzers import PanelBuzzersController
    from aioampio.models.panel_buzzer import PanelBuzzer
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .bridge import AmpioBridge, AmpioConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: AmpioConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up only explicitly configured module buzzers."""
    bridge = config_entry.runtime_data
    controller = getattr(bridge.api, "panel_buzzers", None)
    if controller is None:
        return

    async_add_entities(
        AmpioPanelBuzzer(bridge, controller, item) for item in controller
    )

    @callback
    def async_add_buzzer(event_type: EventType, resource: PanelBuzzer) -> None:
        async_add_entities([AmpioPanelBuzzer(bridge, controller, resource)])

    config_entry.async_on_unload(
        controller.subscribe(async_add_buzzer, event_filter=EventType.RESOURCE_ADDED)
    )


class AmpioPanelBuzzer(AmpioBaseEntity, SirenEntity):
    """Play a selected pitch for a finite duration; state is an estimate."""

    _attr_assumed_state = True
    _attr_available_tones: ClassVar[list[int | str]] = list(range(1, 33))
    _attr_supported_features = (
        SirenEntityFeature.TURN_ON
        | SirenEntityFeature.TURN_OFF
        | SirenEntityFeature.TONES
        | SirenEntityFeature.DURATION
    )

    def __init__(
        self,
        bridge: AmpioBridge,
        controller: PanelBuzzersController,
        resource: PanelBuzzer,
    ) -> None:
        """Attach the buzzer to its owning panel device."""
        super().__init__(bridge, controller, resource)
        self.controller = controller
        self.resource = resource

    @property
    def is_on(self) -> bool | None:
        """Return predicted playback, unknown at startup and after disconnect."""
        return self.resource.is_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Play a short 200 ms default; HA duration is whole seconds."""
        try:
            await self.async_command(
                self.controller.beep(
                    self.resource.id,
                    tone=kwargs.get("tone", 6),
                    seconds=kwargs.get("duration", 0.2),
                )
            )
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off the currently requested simple buzzer tone."""
        await self.async_command(self.controller.stop(self.resource.id))
