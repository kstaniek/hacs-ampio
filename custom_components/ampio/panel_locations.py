"""Portable location definitions from HA, preserving existing YAML identifiers."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import floor_registry as fr
from homeassistant.helpers.normalized_name_base_registry import normalize_name

from .locations import area_resources, bound_location, configured_areas

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def location_catalog(hass: HomeAssistant) -> list[dict]:
    """Take a plain read-only registry snapshot on the HA event loop."""
    floors = fr.async_get(hass)
    result = []
    for area in ar.async_get(hass).async_list_areas():
        floor = floors.async_get_floor(area.floor_id) if area.floor_id else None
        result.append(
            {
                "id": area.id,
                "name": area.name,
                "icon": area.icon,
                "floor": {
                    "id": floor.floor_id,
                    "name": floor.name,
                    "level": floor.level or 0,
                }
                if floor
                else None,
            }
        )
    return result


class LocationReview:
    """Build a portable target while retaining legacy IDs and HA-owned metadata."""

    def __init__(self, configuration: dict, snapshot: dict, bindings: dict) -> None:
        """Keep private copies and lookup indexes for one read-only review."""
        self.result = deepcopy(configuration)
        self.snapshot = snapshot
        self.bindings = bindings
        self.notes = []
        self.aliases = {}
        self.root = []
        self.floor_targets = {}
        self.floor_ids = {f["id"] for f in configuration.get("floors", [])}
        self.floor_names = {f["name"]: f["id"] for f in configuration.get("floors", [])}
        self.used = {
            (r.get("area") or "").strip() for r in area_resources(configuration)
        }
        self.nested_ids = {
            a["id"]: f["id"]
            for f in configuration.get("floors", [])
            for a in f.get("areas", [])
        }

    def resolve(self, kind: str, raw: dict) -> dict | None:
        """Prefer a stored identity, including a tombstone, over matching names."""
        if raw["id"] in self.bindings.get(kind, {}):
            return bound_location(self.snapshot[kind], self.bindings[kind][raw["id"]])
        return next(
            (
                v
                for v in self.snapshot[kind].values()
                if normalize_name(v["name"]) == normalize_name(raw["name"])
            ),
            None,
        )

    def note(
        self,
        kind: str,
        raw: dict,
        live: dict | None,
        fields: list[str],
        *,
        blocking: bool = False,
    ) -> None:
        """Return only location metadata; no source resources or private fields."""
        self.notes.append(
            {
                "kind": kind,
                "name": raw["name"],
                "current_name": live["name"] if live else None,
                "fields": fields,
                "before": {field: raw.get(field) for field in fields},
                "after": {field: live.get(field) if live else None for field in fields},
                "blocking": blocking,
            }
        )

    def prepare_floors(self) -> None:
        """Retain portable floor IDs and empty floors while accepting HA renames."""
        for floor in self.result.get("floors", []):
            if live := self.resolve("floors", floor):
                self.floor_targets[live["id"]] = floor
                changed = [
                    key for key in ("name", "level") if floor.get(key, 0) != live[key]
                ]
                if changed:
                    self.note("floor", floor, live, changed)
                    floor.update({key: live[key] for key in changed})
            elif floor["id"] in self.bindings.get("floors", {}):
                self.note("floor", floor, None, ["deleted"])
            else:
                self.note("floor", floor, None, ["create"])
            floor["areas"] = []

    def target_floor(self, floor_id: str) -> dict:
        """Reuse a bound portable floor or allocate a non-colliding ID."""
        if floor_id not in self.floor_targets:
            live = self.snapshot["floors"][floor_id]
            identifier, serial = floor_id, 0
            while identifier in self.floor_ids:
                serial += 1
                identifier = f"ha_{floor_id}_{serial}"
            self.floor_ids.add(identifier)
            self.floor_targets[floor_id] = {
                "id": identifier,
                "name": live["name"],
                "level": live["level"],
                "areas": [],
            }
            self.result.setdefault("floors", []).append(self.floor_targets[floor_id])
        return self.floor_targets[floor_id]

    def place_area(self, raw: dict, live_floor: dict | None) -> None:
        """Keep the old flat representation where present, including floor_name."""
        if raw["id"] not in self.nested_ids and "floor_name" in raw:
            if live_floor:
                raw["floor_name"] = live_floor["name"]
                self.target_floor(live_floor["id"])
            else:
                raw.pop("floor_name", None)
            self.root.append(raw)
        elif live_floor:
            raw.pop("floor_name", None)
            self.target_floor(live_floor["id"])["areas"].append(raw)
        else:
            raw.pop("floor_name", None)
            self.root.append(raw)

    def area(self, original: dict, parent: str | None) -> None:
        """Use current icon/floor metadata without modifying the HA registry."""
        raw = deepcopy(original)
        live = self.resolve("areas", raw)
        if live is None:
            if raw["id"] in self.bindings.get("areas", {}):
                self.note(
                    "area", raw, None, ["deleted"], blocking=raw["name"] in self.used
                )
            else:
                self.note("area", raw, None, ["create"])
            if raw["id"] in self.nested_ids:
                next(
                    f
                    for f in self.result["floors"]
                    if f["id"] == self.nested_ids[raw["id"]]
                )["areas"].append(raw)
            else:
                self.root.append(raw)
            return
        live_floor = self.snapshot["floors"].get(live["floor_id"])
        initial_floor = (
            self.initial_floor(parent)
            if not live["floor_id"] and raw["id"] not in self.bindings.get("areas", {})
            else None
        )
        changed = [key for key in ("name", "icon") if raw.get(key) != live[key]]
        if initial_floor is None and parent != (
            live_floor["name"] if live_floor else None
        ):
            changed.append("floor")
        if changed:
            self.note(
                "area",
                dict(raw, floor=parent),
                dict(live, floor=live_floor["name"] if live_floor else None),
                changed,
            )
        self.aliases[raw["name"]] = live["name"]
        raw["name"] = live["name"]
        if live["icon"]:
            raw["icon"] = live["icon"]
        else:
            raw.pop("icon", None)
        if initial_floor:
            self.place_initial_area(raw, live, initial_floor)
        else:
            self.place_area(raw, live_floor)

    def initial_floor(self, parent: str | None) -> dict | None:
        """Plan a first floor assignment without overriding a bound HA choice."""
        if not parent:
            return None
        if identifier := self.floor_names.get(parent):
            binding = self.bindings.get("floors", {}).get(identifier)
            if binding and not bound_location(self.snapshot["floors"], binding):
                return None
            return next(f for f in self.result["floors"] if f["id"] == identifier)
        live = next(
            (
                f
                for f in self.snapshot["floors"].values()
                if normalize_name(f["name"]) == normalize_name(parent)
            ),
            None,
        )
        return self.target_floor(live["id"]) if live else None

    def place_initial_area(self, raw: dict, live: dict, floor: dict) -> None:
        """Retain the imported parent and expose its future registry assignment."""
        self.note(
            "area", dict(raw, floor=None), dict(live, floor=floor["name"]), ["floor"]
        )
        if raw["id"] in self.nested_ids:
            floor.setdefault("areas", []).append(raw)
        else:
            raw["floor_name"] = floor["name"]
            self.root.append(raw)

    def references(self) -> None:
        """Also follow bound areas used by resources without a YAML definition."""
        for name, identifier in self.bindings.get("names", {}).items():
            if name in self.used and name not in self.aliases:
                if live := bound_location(self.snapshot["areas"], identifier):
                    self.aliases[name] = live["name"]
                    if name != live["name"]:
                        self.note("area", {"name": name}, live, ["name"])
                else:
                    self.note("area", {"name": name}, None, ["deleted"], blocking=True)
        for resource in area_resources(self.result):
            if (name := (resource.get("area") or "").strip()) in self.aliases:
                resource["area"] = self.aliases[name]


def _unique_locations(configuration: dict) -> None:
    """Reject ambiguous portable identities before matching or applying anything."""
    for items in (
        configuration.get("floors", []),
        [a for a, _ in configured_areas(configuration)],
    ):
        for field in ("id", "name"):
            if len(
                {
                    normalize_name(raw[field]) if field == "name" else raw[field]
                    for raw in items
                }
            ) != len(items):
                message = "Powielone identyfikatory lub nazwy pięter i obszarów."
                raise ValueError(message)


def reconcile_locations(
    configuration: dict, snapshot: dict, bindings: dict
) -> tuple[dict, list[dict]]:
    """Prepare portable HA metadata and explain conflicts without registry writes."""
    _unique_locations(configuration)
    review = LocationReview(configuration, snapshot, bindings)
    review.prepare_floors()
    for raw, parent in configured_areas(configuration):
        review.area(raw, parent)
    if review.root or "areas" in configuration:
        review.result["areas"] = review.root
    review.references()
    for floor in review.result.get("floors", []):
        original = next(
            (f for f in configuration.get("floors", []) if f["id"] == floor["id"]), None
        )
        if original is not None and "areas" not in original and not floor["areas"]:
            floor.pop("areas")
    _unique_locations(review.result)
    catalog = [
        dict(area, floor=snapshot["floors"].get(area["floor_id"]))
        for area in snapshot["areas"].values()
    ]
    return with_locations(review.result, catalog), review.notes


def with_locations(configuration: dict, catalog: list[dict] | None) -> dict:
    """Include missing referenced locations without rewriting original YAML data."""
    result = deepcopy(configuration)
    if not catalog:
        return result
    used = set()
    for device in result.get("devices", []):
        for resource in [
            device,
            *[
                item
                for value in device.values()
                if isinstance(value, list)
                for item in value
                if isinstance(item, dict)
            ],
        ]:
            if name := resource.get("area"):
                used.add(name)
    floors = result.get("floors", [])
    areas = [
        *result.get("areas", []),
        *[area for floor in floors for area in floor.get("areas", [])],
    ]
    names = {area["name"] for area in areas}
    area_ids, floor_ids = {area["id"] for area in areas}, {f["id"] for f in floors}

    def identifier(value: str, identifiers: set[str]) -> str:
        candidate, serial = value, 0
        while candidate in identifiers:
            serial += 1
            candidate = f"ha_{value}_{serial}"
        identifiers.add(candidate)
        return candidate

    for item in catalog:
        if item["name"] not in used or item["name"] in names:
            continue
        area = {"id": identifier(item["id"], area_ids), "name": item["name"]}
        if item.get("icon"):
            area["icon"] = item["icon"]
        if parent := item.get("floor"):
            floor = next((f for f in floors if f["name"] == parent["name"]), None)
            if floor is None:
                floor = {
                    "id": identifier(parent["id"], floor_ids),
                    "name": parent["name"],
                    "level": parent["level"],
                    "areas": [],
                }
                result.setdefault("floors", floors).append(floor)
            floor.setdefault("areas", []).append(area)
        else:
            result.setdefault("areas", []).append(area)
        names.add(item["name"])
    return result
