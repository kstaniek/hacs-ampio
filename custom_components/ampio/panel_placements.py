"""Apply reviewed area edits through native HA registries with crash recovery."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .event_config import motion_events
from .locations import resolved_area_name
from .native_event_config import native_event_definitions, native_event_uid
from .utils import qualified_resource_id as resource_id

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


DOMAINS = {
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


def placement_snapshot(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Detect concurrent area choices without invalidating unrelated name edits."""
    return {
        "entity": {
            e.id: e.area_id
            for e in er.async_entries_for_config_entry(
                er.async_get(hass), entry.entry_id
            )
        },
        "device": {
            d.id: d.area_id
            for d in dr.async_entries_for_config_entry(
                dr.async_get(hass), entry.entry_id
            )
        },
    }


def _definitions(configuration: dict, entry_id: str = "") -> dict:
    result = {}
    for module in configuration.get("devices", []):
        prefix = f"{module['can_id']:08x}"
        result[("device", prefix)] = module.get("area") or None
        for kind, domain in DOMAINS.items():
            for resource in module.get(kind, []):
                native = (
                    f"light_group_{resource['id']}"
                    if kind == "light_groups"
                    else resource["id"]
                )
                result[(domain, resource_id(native, module["can_id"]))] = (
                    resource.get("area") or None
                )
    for uid, _, resource in motion_events(configuration):
        result[("event", uid)] = resource.get("area") or None
    for event in native_event_definitions(configuration):
        for domain in ("event", "button"):
            result[(domain, native_event_uid(entry_id, event.id, domain))] = (
                event.area or None
            )
    return result


def placement_plan(
    hass: HomeAssistant, entry: ConfigEntry, before: dict, after: dict
) -> list[dict]:
    """Only explicitly changed configuration fields authorize registry updates."""
    previous, current = (
        _definitions(before, entry.entry_id),
        _definitions(after, entry.entry_id),
    )
    entities, devices = er.async_get(hass), dr.async_get(hass)
    plan = []
    for (domain, uid), area in current.items():
        if (domain, uid) not in previous or previous[(domain, uid)] == area:
            continue
        if domain == "device":
            row = devices.async_get_device_by_identifier((DOMAIN, uid), entry.entry_id)
        else:
            identifier = entities.async_get_entity_id(domain, DOMAIN, uid)
            row = entities.async_get(identifier) if identifier else None
            if row and row.config_entry_id != entry.entry_id:
                continue
        if row is not None:
            plan.append(
                {
                    "kind": "device" if domain == "device" else "entity",
                    "id": row.id,
                    "before": row.area_id,
                    "before_modified_at": row.modified_at.isoformat(),
                    "area": area,
                }
            )
    return plan


def resolve_placements(
    hass: HomeAssistant, entry: ConfigEntry, plan: list[dict]
) -> None:
    """Resolve newly imported locations after setup, before recording the intent."""
    areas = ar.async_get(hass)
    for change in plan:
        name = resolved_area_name(hass, entry, change["area"])
        area = areas.async_get_area_by_name(name) if name else None
        if change["area"] and area is None:
            message = "The reviewed area no longer exists"
            raise ValueError(message)
        change["after"] = area.id if area else None


def _rows(hass: HomeAssistant) -> dict:
    return {
        "entity": {e.id: e for e in er.async_get(hass).entities.values()},
        "device": {d.id: d for d in dr.async_get(hass).devices},
    }


def _set_area(
    hass: HomeAssistant,
    change: dict,
    row: er.RegistryEntry | dr.DeviceEntry,
    area_id: str | None,
) -> None:
    if change["kind"] == "entity":
        er.async_get(hass).async_update_entity(row.entity_id, area_id=area_id)
    else:
        dr.async_get(hass).async_update_device(row.id, area_id=area_id)


def apply_placements(hass: HomeAssistant, plan: list[dict]) -> None:
    """Validate the entire plan, then update synchronously without yielding."""
    rows = _rows(hass)
    for change in plan:
        row = rows[change["kind"]].get(change["id"])
        if row is None or row.area_id != change["before"]:
            message = "Registry areas changed during setup"
            raise ValueError(message)
    for change in plan:
        row = rows[change["kind"]][change["id"]]
        if row.area_id != change["after"]:
            _set_area(hass, change, row, change["after"])


def recover_placements(hass: HomeAssistant, record: dict, *, committed: bool) -> None:
    """Replay delayed persistence or roll back only this transaction's choices."""
    rows, areas = _rows(hass), ar.async_get(hass)
    for change in record.get("placements", []):
        if "after" not in change:
            continue
        row = rows[change["kind"]].get(change["id"])
        if row is None:
            continue
        if committed:
            # A user move after commit changes modified_at, even when it returns
            # to the old area. Such a choice must never be replayed over.
            if (
                row.area_id != change["before"]
                or row.modified_at.isoformat() != change["before_modified_at"]
            ):
                continue
            target = change["after"]
        else:
            if row.area_id != change["after"]:
                continue
            target = change["before"]
        if target is not None and areas.async_get_area(target) is None:
            continue
        if target != row.area_id:
            _set_area(hass, change, row, target)
