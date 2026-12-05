"""Exercise durable HA location identities, portable reviews, and stale saves."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
import yaml
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.const import CONF_LOCATION_BINDINGS
from custom_components.ampio.locations import (
    area_aliases,
    async_bind_locations,
    location_changes,
    location_snapshot,
    resolved_area_name,
)
from custom_components.ampio.panel import source_revision, websocket_import_preview
from custom_components.ampio.panel_locations import reconcile_locations
from custom_components.ampio.panel_storage import PanelSaveError, manager

from .conftest import CONFIG
from .test_integration import setup_entry

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


@pytest.mark.parametrize("flat", [False, True])
async def test_first_import_completes_existing_floorless_areas_only_once(
    hass: HomeAssistant, *, flat: bool
) -> None:
    """Adopt onboarding rooms and retain their IDs, icons, and later HA choices."""
    areas, floors = ar.async_get(hass), fr.async_get(hass)
    rooms = [
        areas.async_create("Kuchnia", icon="mdi:stove"),
        areas.async_create("Salon", icon="mdi:sofa"),
        areas.async_create("Sypialnia", icon="mdi:bed"),
    ]
    other = floors.async_create("Other", level=2)
    assigned = areas.async_create("Already assigned", floor_id=other.floor_id)
    source = {
        "floors": [
            {
                "id": "ground",
                "name": "Parter",
                "level": 0,
                "areas": [
                    {"id": "kitchen", "name": "Kuchnia", "icon": "mdi:countertop"},
                    {"id": "living", "name": "Salon"},
                    {"id": "assigned", "name": "Already assigned"},
                ],
            },
            {
                "id": "upper",
                "name": "Piętro",
                "level": 1,
                "areas": [
                    {"id": "bedroom", "name": "Sypialnia"},
                ],
            },
        ],
        "areas": [{"id": "garden", "name": "Ogród"}],
        "devices": [],
    }
    if flat:
        for floor in source["floors"]:
            source["areas"].extend(
                dict(area, floor_name=floor["name"]) for area in floor.pop("areas")
            )
    original = deepcopy(source)
    snapshot = location_snapshot(hass)
    target, notes = reconcile_locations(source, snapshot, {})
    assert location_snapshot(hass) == snapshot  # Preview must not assign floors.
    assert sum(n["after"].get("floor") in ("Parter", "Piętro") for n in notes) == 3
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": target})
    entry.add_to_hass(hass)
    async_bind_locations(hass, entry)
    bindings = deepcopy(entry.data[CONF_LOCATION_BINDINGS])
    for raw_id, room, parent in zip(
        ["kitchen", "living", "bedroom"],
        rooms,
        ["Parter", "Parter", "Piętro"],
        strict=True,
    ):
        current = areas.async_get_area(room.id)
        assert bindings["areas"][raw_id]["id"] == room.id
        assert current.created_at == room.created_at
        assert current.icon == room.icon
        assert floors.async_get_floor(current.floor_id).name == parent
    assert areas.async_get_area(assigned.id).floor_id == other.floor_id
    assert areas.async_get_area_by_name("Ogród").floor_id is None
    assert len(areas.async_list_areas()) == 5
    areas.async_update(rooms[0].id, floor_id=None)
    async_bind_locations(hass, entry)
    assert areas.async_get_area(rooms[0].id).floor_id is None
    reviewed, _ = reconcile_locations(target, location_snapshot(hass), bindings)
    assert (
        next(a for a in reviewed["areas"] if a["id"] == "kitchen").get("floor_name")
        is None
    )
    assert entry.data[CONF_LOCATION_BINDINGS] == bindings
    assert source == original


async def test_direct_yaml_import_assigns_onboarding_room_without_a_panel_review(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """The native YAML setup path also completes pre-existing floorless areas."""
    registry = ar.async_get(hass)
    room = registry.async_create("Test room", icon="mdi:sofa")
    entry = await setup_entry(hass)
    current = registry.async_get_area(room.id)
    assert (
        current.floor_id
        == fr.async_get(hass).async_get_floor_by_name("Ground").floor_id
    )
    assert current.icon == room.icon
    assert entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"] == room.id
    assert len(registry.async_list_areas()) == 1
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize("area_choice", [None, "Custom HA room"])
async def test_resource_areas_override_module_area_on_first_entity_creation(
    hass: HomeAssistant, apis: list[AmpioBridge], area_choice: str | None
) -> None:
    """Imported entity areas are real HA assignments, retaining later user choices."""
    source = deepcopy(CONFIG)
    source["areas"] = [
        {"id": "room_a", "name": "Room A"},
        {"id": "room_b", "name": "Room B"},
    ]
    device = source["devices"][0]
    explicit = []
    for kind in (
        "lights",
        "switches",
        "sensors",
        "binary_sensors",
        "covers",
        "valves",
        "climates",
        "texts",
        "alarm_control_panels",
    ):
        resource = device[kind][0]
        resource["area"] = "Room B" if kind == "climates" else "Room A"
        explicit.append((f"00000123_{resource['id']}", resource["area"]))
    device["sensors"].append(
        {
            "id": "inherited",
            "name": "Inherited room sensor",
            "states": ["temperature.2"],
        }
    )
    entry = MockConfigEntry(
        domain="ampio",
        data={
            "host": "192.0.2.1",
            "port": 20001,
            "config_url": "http://example.invalid/config.yaml",
            "ampio_config": source,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry, areas = er.async_get(hass), ar.async_get(hass)
    entities = {
        e.unique_id: e
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    identities = {uid: (e.id, e.entity_id) for uid, e in entities.items()}
    for uid, expected in explicit:
        assert areas.async_get_area(entities[uid].area_id).name == expected
    inherited = entities["00000123_inherited"]
    assert inherited.area_id is None
    assert (
        areas.async_get_area(
            dr.async_get(hass).async_get(inherited.device_id).area_id
        ).name
        == "Test room"
    )
    climate = entities["00000123_climate1"]
    custom = areas.async_create(area_choice) if area_choice else None
    registry.async_update_entity(
        climate.entity_id, area_id=custom.id if custom else None
    )
    room_a = areas.async_get_area_by_name("Room A")
    areas.async_update(room_a.id, name="Room A renamed")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(climate.entity_id).area_id == (
        custom.id if custom else None
    )
    for record_id, entity_id in identities.values():
        assert registry.async_get(entity_id).id == record_id
    assert areas.async_get_area_by_name("Room A") is None
    assert (
        registry.async_get(entities["00000123_light1"].entity_id).area_id == room_a.id
    )
    for api in apis:
        api.send.assert_not_awaited()


async def test_renamed_and_moved_locations_keep_identities_after_reload(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """An HA rename/move must not recreate old names or disturb registry identities."""
    entry = await setup_entry(hass)
    original = deepcopy(dict(entry.data))
    bindings = entry.data[CONF_LOCATION_BINDINGS]
    areas, floors = ar.async_get(hass), fr.async_get(hass)
    old_area = areas.async_get_area(bindings["areas"]["room"]["id"])
    old_floor = floors.async_get_floor(bindings["floors"]["ground"]["id"])
    identities = {e.id: e.entity_id for e in er.async_get(hass).entities.values()}
    floors.async_update(old_floor.floor_id, name="Ground renamed", level=-1)
    upper = floors.async_create("Upper", level=1)
    areas.async_update(
        old_area.id, name="Room renamed", floor_id=upper.floor_id, icon="mdi:sofa"
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.data["ampio_config"] == original["ampio_config"]
    assert entry.data[CONF_LOCATION_BINDINGS] == bindings
    assert {
        e.id: e.entity_id for e in er.async_get(hass).entities.values()
    } == identities
    assert len(areas.async_list_areas()) == 1
    assert len(floors.async_list_floors()) == 2
    assert resolved_area_name(hass, entry, "Test room") == "Room renamed"
    assert area_aliases(hass, entry)["Test room"] == "Room renamed"
    device = dr.async_get(hass).async_get_device_by_identifier(
        ("ampio", "00000123"), entry.entry_id
    )
    assert device.area_id == old_area.id
    snapshot = location_snapshot(hass)
    target, notes = reconcile_locations(entry.data["ampio_config"], snapshot, bindings)
    assert target["floors"][0]["id"] == "ground"
    assert target["floors"][0]["name"] == "Ground renamed"
    assert target["floors"][0]["level"] == -1
    assert target["floors"][0]["areas"] == []
    moved = next(f for f in target["floors"] if f["name"] == "Upper")
    assert moved["areas"] == [
        {"id": "room", "name": "Room renamed", "icon": "mdi:sofa"}
    ]
    assert target["devices"][0]["area"] == "Room renamed"
    assert not any(n["blocking"] for n in notes)
    assert location_snapshot(hass) == snapshot
    assert areas.async_get_area(old_area.id).icon == "mdi:sofa"
    for api in apis:
        api.send.assert_not_awaited()


async def test_deleted_bound_area_is_not_recreated_or_matched_by_reused_name(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """A different area reusing the old name cannot take over a deleted identity."""
    entry = await setup_entry(hass)
    registry = ar.async_get(hass)
    identifier = entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"]
    registry.async_delete(identifier)
    replacement = registry.async_create("Replacement room", icon="mdi:garage")
    registry.async_update(replacement.id, name="Test room")
    assert replacement.id != identifier
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(registry.async_list_areas()) == 1
    assert resolved_area_name(hass, entry, "Test room") is None
    target, notes = reconcile_locations(
        entry.data["ampio_config"],
        location_snapshot(hass),
        entry.data[CONF_LOCATION_BINDINGS],
    )
    assert target["devices"][0]["area"] == "Test room"
    assert any(n["blocking"] and n["fields"] == ["deleted"] for n in notes)
    assert entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"] == identifier


async def test_bound_floor_and_area_survive_real_entry_storage_reload(
    hass: HomeAssistant,
) -> None:
    """A fresh entry using persisted data follows bindings without runtime caches."""
    first = MockConfigEntry(domain="ampio", data={"ampio_config": deepcopy(CONFIG)})
    first.add_to_hass(hass)
    async_bind_locations(hass, first)
    persisted = deepcopy(dict(first.data))
    registry = ar.async_get(hass)
    area_id = persisted[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"]
    registry.async_update(area_id, name="Renamed room")
    restored = MockConfigEntry(domain="ampio", data=persisted)
    restored.add_to_hass(hass)
    async_bind_locations(hass, restored)
    assert restored.data == persisted
    assert resolved_area_name(hass, restored, "Test room") == "Renamed room"
    assert len(registry.async_list_areas()) == 1


async def test_undefined_area_reference_also_follows_ha_rename(
    hass: HomeAssistant,
) -> None:
    """Legacy resources can refer to an existing HA area without defining it in YAML."""
    source = deepcopy(CONFIG)
    source.pop("floors")
    registry = ar.async_get(hass)
    area = registry.async_create("Test room")
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    async_bind_locations(hass, entry)
    registry.async_update(area.id, name="New room")
    target, notes = reconcile_locations(
        source, location_snapshot(hass), entry.data[CONF_LOCATION_BINDINGS]
    )
    assert target["devices"][0]["area"] == "New room"
    assert target["areas"] == [{"id": area.id, "name": "New room"}]
    assert any(n["fields"] == ["name"] for n in notes)
    assert source["devices"][0]["area"] == "Test room"


async def test_import_conflicts_keep_native_metadata_and_preview_is_inert(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The review exposes the actual differing floor and icon before any write."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    upper = fr.async_get(hass).async_create("Upper", level=1)
    registry = ar.async_get(hass)
    area_id = entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"]
    registry.async_update(area_id, floor_id=upper.floor_id, icon="mdi:sofa")
    snapshot, before = location_snapshot(hass), deepcopy(dict(entry.data))
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_import_preview(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision(entry.data["ampio_config"]),
            "yaml": yaml.safe_dump(CONFIG),
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    report = connection.send_result.call_args.args[1]
    note = next(n for n in report["locations"] if n["kind"] == "area")
    assert note["before"]["floor"] == "Ground"
    assert note["after"]["floor"] == "Upper"
    assert note["after"]["icon"] == "mdi:sofa"
    assert report["review_token"]
    assert report["operation"] == "import"
    assert not report["locations_blocked"]
    assert yaml.safe_load(report["yaml"])["floors"][1]["areas"][0]["id"] == "room"
    assert location_snapshot(hass) == snapshot
    assert entry.data == before
    for api in apis:
        api.send.assert_not_awaited()


async def test_deleted_area_prevents_review_token_until_reassigned(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing location is actionable and cannot be silently recreated by import."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    ar.async_get(hass).async_delete(
        entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"]
    )
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_import_preview(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision(CONFIG),
            "yaml": yaml.safe_dump(CONFIG),
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    report = connection.send_result.call_args.args[1]
    assert report["locations_blocked"]
    assert "review_token" not in report
    source = deepcopy(CONFIG)
    source["devices"][0]["area"] = "Garden"
    ar.async_get(hass).async_create("Garden")
    target, notes = reconcile_locations(
        source, location_snapshot(hass), entry.data[CONF_LOCATION_BINDINGS]
    )
    assert not any(n["blocking"] for n in notes)
    assert target["devices"][0]["area"] == "Garden"


async def test_location_change_after_review_invalidates_apply(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Do not apply a review whose location assumptions changed in another HA tab."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    target = deepcopy(entry.data["ampio_config"])
    target["devices"][0]["name"] = "Pending rename"
    transactions = manager(hass)
    token = transactions.prepare(entry, "admin", target)
    ar.async_get(hass).async_create("Concurrent room")
    with pytest.raises(PanelSaveError, match="Piętra lub obszary"):
        await transactions.apply(entry, "admin", token)
    assert entry.data["ampio_config"] == CONFIG
    assert not (await transactions.load(entry.entry_id))["history"]


def test_ambiguous_location_ids_and_names_are_rejected() -> None:
    """Portable identity collisions must not be resolved by iteration order."""
    for locations in (
        [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}],
        [{"id": "a", "name": "A"}, {"id": "b", "name": "A"}],
    ):
        with pytest.raises(ValueError, match="Powielone"):
            reconcile_locations(
                {"devices": [], "areas": locations}, {"floors": {}, "areas": {}}, {}
            )


async def test_reused_slug_has_different_creation_identity(hass: HomeAssistant) -> None:
    """An HA-created replacement with the exact same slug is still a new location."""
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": deepcopy(CONFIG)})
    entry.add_to_hass(hass)
    async_bind_locations(hass, entry)
    registry = ar.async_get(hass)
    binding = entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]
    registry.async_delete(binding["id"])
    replacement = registry.async_create("Test room")
    assert replacement.id == binding["id"]
    assert replacement.created_at.isoformat() != binding["created_at"]
    async_bind_locations(hass, entry)
    assert resolved_area_name(hass, entry, "Test room") is None
    _, notes = reconcile_locations(
        CONFIG, location_snapshot(hass), entry.data[CONF_LOCATION_BINDINGS]
    )
    assert any(n["blocking"] for n in notes)


async def test_flat_floor_name_and_outdoor_area_are_portable(
    hass: HomeAssistant,
) -> None:
    """Legacy flat floor assignments and outdoor rooms keep valid portable metadata."""
    floors, areas = fr.async_get(hass), ar.async_get(hass)
    floor = floors.async_create("Ground", level=0)
    room = areas.async_create("Room", floor_id=floor.floor_id)
    areas.async_create("Garden", icon="mdi:flower")
    source = {
        "floors": [{"id": "f", "name": "Ground"}],
        "areas": [
            {"id": "r", "name": "Room", "floor_name": "Ground"},
            {"id": "g", "name": "Garden", "icon": "mdi:flower"},
        ],
        "devices": [],
    }
    target, notes = reconcile_locations(source, location_snapshot(hass), {})
    assert target == source
    assert notes == []
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    async_bind_locations(hass, entry)
    areas.async_update(room.id, floor_id=None)
    target, notes = reconcile_locations(
        source, location_snapshot(hass), entry.data[CONF_LOCATION_BINDINGS]
    )
    assert "floor_name" not in target["areas"][0]
    assert any(n["after"].get("floor") is None for n in notes)


async def test_applying_new_locations_and_undo_preserve_shared_registries(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Save new locations without deleting shared registry entries on undo."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    before = deepcopy(entry.data["ampio_config"])
    target = deepcopy(before)
    target["floors"].append(
        {
            "id": "new_floor",
            "name": "New floor",
            "level": 1,
            "areas": [{"id": "new_room", "name": "New room"}],
        }
    )
    target["devices"][0]["sensors"][0]["area"] = "New room"
    transactions = manager(hass)
    token = transactions.prepare(entry, "admin", target)
    assert (await transactions.apply(entry, "admin", token))["status"] == "applied"
    assert entry.data[CONF_LOCATION_BINDINGS]["areas"]["new_room"]["id"]
    snapshot = location_snapshot(hass)
    previous, _ = await transactions.restore_target(entry)
    assert previous == before
    token = transactions.prepare(entry, "admin", previous, operation="restore")
    assert (await transactions.apply(entry, "admin", token))["status"] == "applied"
    assert entry.data["ampio_config"] == before
    assert location_snapshot(hass) == snapshot
    for api in apis:
        api.send.assert_not_awaited()


def test_location_review_ignores_list_order_and_uses_small_field_diffs() -> None:
    """An area reorder is not a house change; a move is one readable area change."""
    before = {
        "floors": [
            {
                "id": "f",
                "name": "Ground",
                "areas": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
            }
        ]
    }
    target = deepcopy(before)
    target["floors"][0]["areas"].reverse()
    assert location_changes(before, target) == []
    moved = target["floors"][0]["areas"].pop()
    target["areas"] = [moved]
    changes = location_changes(before, target)
    assert len(changes) == 1
    assert changes[0]["kind"] == "area"
    assert changes[0]["name"] == "A"
    assert changes[0]["fields"] == [
        {"field": "floor", "before": "Ground", "after": None}
    ]


async def test_import_matching_uses_ha_name_normalization(hass: HomeAssistant) -> None:
    """Import review and actual startup must agree on case/space-insensitive matches."""
    area = ar.async_get(hass).async_create("Test room", icon="mdi:sofa")
    source = deepcopy(CONFIG)
    source["floors"][0]["areas"][0]["name"] = "TESTROOM"
    source["devices"][0]["area"] = "TESTROOM"
    target, notes = reconcile_locations(source, location_snapshot(hass), {})
    assert target["devices"][0]["area"] == area.name
    assert target["floors"][0]["areas"][0]["name"] == area.name
    assert any(n["after"].get("name") == area.name for n in notes)
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": target})
    entry.add_to_hass(hass)
    async_bind_locations(hass, entry)
    assert len(ar.async_get(hass).async_list_areas()) == 1
    assert entry.data[CONF_LOCATION_BINDINGS]["areas"]["room"]["id"] == area.id
