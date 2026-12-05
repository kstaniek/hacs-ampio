"""Common HA identity and location for installation-wide native events."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo, Entity

from .const import DOMAIN
from .locations import resolved_area_name
from .native_event_config import native_event_uid
from .utils import entity_object_id

if TYPE_CHECKING:
    from .bridge import AmpioBridge
    from .native_event_config import NativeEventConfig


class NativeEventEntity(Entity):
    """Attach event receivers and send buttons to the bridge, with stable IDs."""

    _attr_should_poll = False
    _attr_has_entity_name = False
    _attr_icon = "mdi:transit-connection-variant"

    def __init__(
        self, bridge: AmpioBridge, definition: NativeEventConfig, domain: str
    ) -> None:
        """Suggest identity once and preserve HA-managed areas on reload."""
        self.bridge = bridge
        self.definition = definition
        uid = native_event_uid(bridge.config_entry.entry_id, definition.id, domain)
        self._attr_unique_id = uid
        self._attr_name = (
            definition.name if domain == "event" else f"{definition.name} · wyślij"
        )
        self._attr_entity_registry_enabled_default = bridge.exposure[f"{domain}|{uid}"]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, bridge.config_entry.entry_id)}
        )
        self._configured_area = resolved_area_name(
            bridge.hass, bridge.config_entry, definition.area
        )
        self._suggest_area = (
            er.async_get(bridge.hass).async_get_entity_id(domain, DOMAIN, uid) is None
        )
        self.entity_id = (
            f"{domain}.{entity_object_id(self._attr_name, uid, self._configured_area)}"
        )

    @property
    def available(self) -> bool:
        """A command requires the bridge connection, not a particular module."""
        return self.bridge.api.connected

    async def async_added_to_hass(self) -> None:
        """Only a newly created entity adopts the configured area."""
        await super().async_added_to_hass()
        if self._suggest_area and self._configured_area:
            areas = ar.async_get(self.hass)
            area = areas.async_get_area_by_name(self._configured_area)
            if area is None:
                area = areas.async_create(self._configured_area)
            er.async_get(self.hass).async_update_entity(self.entity_id, area_id=area.id)
        if self.bridge.traffic is not None:
            self.async_on_remove(
                self.bridge.traffic.subscribe(None, self.async_write_ha_state)
            )
