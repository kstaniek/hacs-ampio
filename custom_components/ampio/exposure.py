"""Home Assistant exposure metadata kept separate from aioampio's wire config."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .event_config import motion_events, strip_event_metadata, validate_event_identities
from .native_event_config import native_event_definitions, native_event_exposure
from .utils import qualified_resource_id as resource_id
from .virtual_device_config import virtual_device_definitions

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

CONF_EXPOSURE_DEFAULTS = "entity_exposure_defaults"
RESOURCE_DOMAINS = {
    "lights": "light",
    "light_groups": "light",
    "switches": "switch",
    "sensors": "sensor",
    "texts": "sensor",
    "binary_sensors": "binary_sensor",
    "climates": "climate",
    "covers": "cover",
    "valves": "valve",
    "alarm_control_panels": "alarm_control_panel",
    "touch_buttons": "event",
    "panel_lights": "light",
    "panel_buzzers": "siren",
}


def library_configuration(configuration: dict) -> dict:
    """Strip the HA exposure flag; leave protocol validation to aioampio."""
    native_event_definitions(configuration)
    virtual_device_definitions(configuration)
    result = deepcopy(configuration)
    result.pop("native_events", None)
    result.pop("virtual_devices", None)
    modules = result.get("devices", [])
    if not isinstance(modules, list):
        return result
    motion_requested = False
    for module in modules:
        if not isinstance(module, dict):
            continue
        for kind in RESOURCE_DOMAINS:
            resources = module.get(kind, [])
            if not isinstance(resources, list):
                continue
            retained = []
            for resource in resources:
                if not isinstance(resource, dict):
                    continue
                motion_requested |= resource.get("ha_motion_event") is True
                strip_event_metadata(module, kind, resource)
                enabled = resource.pop("ha_enabled", True)
                if type(enabled) is not bool:
                    message = "ha_enabled must be a boolean"
                    raise ValueError(message)
                if kind != "light_groups" or enabled:
                    retained.append(resource)
            if kind == "light_groups" and kind in module:
                module[kind] = retained
    if motion_requested:
        validate_event_identities(configuration)
    return result


def exposure_defaults(configuration: dict, entry_id: str = "") -> dict[str, bool]:
    """Keep disabled definitions available for editing and native group membership."""
    result = {}
    for module in configuration.get("devices", []):
        for kind, domain in RESOURCE_DOMAINS.items():
            for resource in module.get(kind, []):
                native = (
                    f"light_group_{resource['id']}"
                    if kind == "light_groups"
                    else resource["id"]
                )
                result[f"{domain}|{resource_id(native, module['can_id'])}"] = (
                    resource.get("ha_enabled", True)
                )
    result.update({f"event|{uid}": True for uid, _, _ in motion_events(configuration)})
    result.update(native_event_exposure(configuration, entry_id))
    return result


def sync_exposure(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, bool]:
    """Apply changed HA defaults, preserving native USER disables and later choices."""
    previous = entry.data.get(CONF_EXPOSURE_DEFAULTS, {})
    current = dict.fromkeys(previous, False) | exposure_defaults(
        entry.data["ampio_config"], entry.entry_id
    )
    registry = er.async_get(hass)
    for key, enabled in current.items():
        if previous.get(key) == enabled:
            continue
        domain, _, uid = key.partition("|")
        identifier = registry.async_get_entity_id(domain, DOMAIN, uid)
        row = registry.async_get(identifier) if identifier else None
        if (
            row is None
            or row.config_entry_id != entry.entry_id
            or row.disabled_by is er.RegistryEntryDisabler.USER
        ):
            continue
        if not enabled:
            registry.async_update_entity(
                identifier, disabled_by=er.RegistryEntryDisabler.INTEGRATION
            )
        elif (
            previous.get(key) is False
            and row.disabled_by is er.RegistryEntryDisabler.INTEGRATION
        ):
            registry.async_update_entity(identifier, disabled_by=None)
    if current != previous:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_EXPOSURE_DEFAULTS: current}
        )
    return current
