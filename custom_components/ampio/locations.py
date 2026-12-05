"""Bind portable YAML locations to local HA identities across renames and deletion."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import floor_registry as fr

from .const import CONF_CONFIG, CONF_LOCATION_BINDINGS

if TYPE_CHECKING:
    from collections.abc import Iterator

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.area_registry import AreaEntry
    from homeassistant.helpers.floor_registry import FloorEntry


def configured_areas(configuration: dict) -> list[tuple[dict, str | None]]:
    """Include both nested areas and the legacy flat floor_name representation."""
    return [
        (area, floor["name"])
        for floor in configuration.get("floors", [])
        for area in floor.get("areas", [])
    ] + [(area, area.get("floor_name")) for area in configuration.get("areas", [])]


def area_resources(configuration: dict) -> Iterator[dict]:
    """Yield modules and their directly configured resources, never routing members."""
    yield from configuration.get("native_events", [])
    for device in configuration.get("devices", []):
        yield device
        for value in device.values():
            if isinstance(value, list):
                yield from (item for item in value if isinstance(item, dict))


def location_definitions(configuration: dict) -> dict[str, dict[str, dict]]:
    """Normalize portable metadata for small, order-independent location diffs."""
    return {
        "floor": {
            raw["id"]: {
                "level": 0,
                **{k: v for k, v in raw.items() if k not in ("id", "areas")},
            }
            for raw in configuration.get("floors", [])
        },
        "area": {
            raw["id"]: {
                **{k: v for k, v in raw.items() if k not in ("id", "floor_name")},
                "floor": parent,
            }
            for raw, parent in configured_areas(configuration)
        },
    }


def location_changes(source: dict, target: dict) -> list[dict]:
    """Describe individual location changes without full configuration blobs."""
    previous, current = location_definitions(source), location_definitions(target)
    changes = []
    for kind in ("floor", "area"):
        for key in dict.fromkeys([*previous[kind], *current[kind]]):
            before, after = previous[kind].get(key), current[kind].get(key)
            if before == after:
                continue
            old, new = before or {}, after or {}
            changes.append(
                {
                    "action": "added"
                    if before is None
                    else "removed"
                    if after is None
                    else "changed",
                    "can_id": None,
                    "module": "Definicja lokalizacji w konfiguracji Ampio",
                    "kind": kind,
                    "name": (after or before)["name"],
                    "fields": [
                        {
                            "field": field,
                            "before": old.get(field),
                            "after": new.get(field),
                        }
                        for field in sorted(set(old) | set(new))
                        if old.get(field) != new.get(field)
                    ],
                }
            )
    return changes


def location_snapshot(hass: HomeAssistant) -> dict:
    """Copy registry metadata on the event loop, including floors without areas."""
    return {
        "floors": {
            floor.floor_id: {
                "id": floor.floor_id,
                "name": floor.name,
                "level": floor.level or 0,
                "created_at": floor.created_at.isoformat(),
            }
            for floor in fr.async_get(hass).async_list_floors()
        },
        "areas": {
            area.id: {
                "id": area.id,
                "name": area.name,
                "icon": area.icon,
                "floor_id": area.floor_id,
                "created_at": area.created_at.isoformat(),
            }
            for area in ar.async_get(hass).async_list_areas()
        },
    }


def bound_location(locations: dict, binding: dict) -> dict | None:
    """Check creation identity as HA can reuse slug IDs after deletion."""
    location = locations.get(binding["id"])
    return (
        location
        if location and location["created_at"] == binding["created_at"]
        else None
    )


def registry_binding(location: AreaEntry | FloorEntry, identifier: str) -> dict:
    """Persist only the local identifier and immutable creation time."""
    return {"id": identifier, "created_at": location.created_at.isoformat()}


def async_bind_locations(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Adopt/create unbound locations once; a deleted bound ID is a tombstone."""
    configuration = entry.data[CONF_CONFIG]
    bindings = deepcopy(entry.data.get(CONF_LOCATION_BINDINGS, {}))
    floors = bindings.setdefault("floors", {})
    areas = bindings.setdefault("areas", {})
    names = bindings.setdefault("names", {})
    floor_registry, area_registry = fr.async_get(hass), ar.async_get(hass)
    for raw in configuration.get("floors", []):
        if raw["id"] not in floors:
            floor = floor_registry.async_get_floor_by_name(raw["name"])
            if floor is None:
                floor = floor_registry.async_create(
                    raw["name"], level=raw.get("level", 0)
                )
            floors[raw["id"]] = registry_binding(floor, floor.floor_id)
    declared = configured_areas(configuration)
    for raw, parent in declared:
        if raw["id"] in areas:
            continue
        area = area_registry.async_get_area_by_name(raw["name"])
        floor = None
        if area is None or area.floor_id is None:
            definition = next(
                (f for f in configuration.get("floors", []) if f["name"] == parent),
                None,
            )
            floor = (
                floor_registry.async_get_floor(floors[definition["id"]]["id"])
                if definition
                else floor_registry.async_get_floor_by_name(parent)
                if parent
                else None
            )
            if (
                definition
                and floor
                and floor.created_at.isoformat()
                != floors[definition["id"]]["created_at"]
            ):
                floor = None
        if area is None:
            area = area_registry.async_create(
                raw["name"],
                floor_id=floor.floor_id if floor else None,
                icon=raw.get("icon"),
            )
        elif area.floor_id is None and floor:
            # First adoption can complete HA's floorless onboarding rooms.
            # Already-bound areas above retain later user moves/unassignments.
            area = area_registry.async_update(area.id, floor_id=floor.floor_id)
        areas[raw["id"]] = registry_binding(area, area.id)
    declared_names = {raw["name"] for raw, _ in declared}
    for resource in area_resources(configuration):
        name = (resource.get("area") or "").strip()
        if (
            name
            and name not in declared_names
            and name not in names
            and (area := area_registry.async_get_area_by_name(name))
        ):
            names[name] = registry_binding(area, area.id)
    if bindings != entry.data.get(CONF_LOCATION_BINDINGS):
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_LOCATION_BINDINGS: bindings}
        )


def resolved_area_name(
    hass: HomeAssistant, entry: ConfigEntry, name: str | None
) -> str | None:
    """Use a bound HA name; never resurrect a deleted location via its old name."""
    if not name or not name.strip():
        return name
    name = name.strip()
    bindings = entry.data.get(CONF_LOCATION_BINDINGS, {})
    definition = next(
        (
            raw
            for raw, _ in configured_areas(entry.data[CONF_CONFIG])
            if raw["name"] == name
        ),
        None,
    )
    key, kind = (definition["id"], "areas") if definition else (name, "names")
    if key not in bindings.get(kind, {}):
        return name
    binding = bindings[kind][key]
    area = ar.async_get(hass).async_get_area(binding["id"])
    return (
        area.name
        if area and area.created_at.isoformat() == binding["created_at"]
        else None
    )


def area_aliases(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, str | None]:
    """Present current names without changing stored browser drafts or their keys."""
    names = {
        raw["name"] for raw, _ in configured_areas(entry.data.get(CONF_CONFIG, {}))
    }
    names.update(entry.data.get(CONF_LOCATION_BINDINGS, {}).get("names", {}))
    return {name: resolved_area_name(hass, entry, name) for name in sorted(names)}
