"""Reviewed edits must move existing HA entities, not only change their YAML."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.ampio.panel_placements import recover_placements
from custom_components.ampio.panel_storage import PanelSaveError, manager

from .test_integration import entity_id, setup_entry

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


@pytest.fixture(autouse=True)
def writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable reviewed saves only in these tests."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")


async def test_reviewed_area_edit_and_inheritance_update_existing_registries(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Persist reviewed area choices while preserving resource identity."""
    entry = await setup_entry(hass)
    registry, areas = er.async_get(hass), ar.async_get(hass)
    sensor_id = entity_id(hass, "sensor", "sensor1")
    light_id = entity_id(hass, "light", "light1")
    sensor = registry.async_get(sensor_id)
    device = dr.async_get(hass).async_get(sensor.device_id)
    original = deepcopy(entry.data["ampio_config"])
    target = deepcopy(original)
    target["areas"] = [{"id": "a", "name": "Room A"}, {"id": "b", "name": "Room B"}]
    target["devices"][0]["area"] = "Room B"
    target["devices"][0]["sensors"][0]["area"] = "Room A"
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert areas.async_get_area(registry.async_get(sensor_id).area_id).name == "Room A"
    assert (
        areas.async_get_area(dr.async_get(hass).async_get(device.id).area_id).name
        == "Room B"
    )
    assert registry.async_get(light_id).area_id is None
    assert registry.async_get(sensor_id).id == sensor.id
    inherited = deepcopy(target)
    inherited["devices"][0]["sensors"][0].pop("area")
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", inherited))
    assert registry.async_get(sensor_id).area_id is None
    backup, record = await tx.restore_target(entry)
    await tx.apply(
        entry,
        "admin",
        tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
    )
    assert areas.async_get_area(registry.async_get(sensor_id).area_id).name == "Room A"
    assert registry.async_get(sensor_id).id == sensor.id
    for api in apis:
        api.send.assert_not_awaited()


async def test_registry_area_edit_after_preview_invalidates_save(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Persist reviewed area choices while preserving resource identity."""
    entry = await setup_entry(hass)
    target = deepcopy(entry.data["ampio_config"])
    target["devices"][0]["sensors"][0]["name"] = "Pending rename"
    tx = manager(hass)
    custom = ar.async_get(hass).async_create("Manual room")
    token = tx.prepare(entry, "admin", target)
    registry = er.async_get(hass)
    registry.async_update_entity(
        entity_id(hass, "sensor", "sensor1"), area_id=custom.id
    )
    with patch.object(entry, "async_unload") as unload, pytest.raises(PanelSaveError):
        await tx.apply(entry, "admin", token)
    unload.assert_not_called()


async def test_failed_area_commit_restores_entity_and_device_areas(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Registry mutations roll back together with a failed configuration save."""
    entry = await setup_entry(hass)
    original = deepcopy(entry.data["ampio_config"])
    registry = er.async_get(hass)
    sensor_id = entity_id(hass, "sensor", "sensor1")
    sensor = registry.async_get(sensor_id)
    device = dr.async_get(hass).async_get(sensor.device_id)
    target = deepcopy(original)
    target["areas"] = [{"id": "new", "name": "New room"}]
    target["devices"][0]["area"] = "New room"
    target["devices"][0]["sensors"][0]["area"] = "New room"
    tx = manager(hass)
    original_save = tx.save
    failed = False

    async def save(entry_id: str, journal: dict) -> None:
        nonlocal failed
        if journal["history"][-1]["phase"] == "committed" and not failed:
            failed = True
            raise OSError
        await original_save(entry_id, journal)

    with patch.object(tx, "save", side_effect=save), pytest.raises(PanelSaveError):
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert entry.data["ampio_config"] == original
    assert registry.async_get(sensor_id).area_id == sensor.area_id
    assert dr.async_get(hass).async_get(device.id).area_id == device.area_id
    assert registry.async_get(sensor_id).id == sensor.id
    for api in apis:
        api.send.assert_not_awaited()


async def test_area_recovery_replays_lost_persistence_but_keeps_later_user_choice(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """A durable intent repairs an old registry snapshot without undoing a user move."""
    entry = await setup_entry(hass)
    registry = er.async_get(hass)
    sensor_id = entity_id(hass, "sensor", "sensor1")
    target = deepcopy(entry.data["ampio_config"])
    target["areas"] = [{"id": "new", "name": "New room"}]
    target["devices"][0]["sensors"][0]["area"] = "New room"
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    record = deepcopy((await tx.load(entry.entry_id))["history"][-1])
    assert record["placements"]
    assignment = registry.async_get(sensor_id).area_id
    registry.async_update_entity(sensor_id, area_id=None)
    # Model the registry's pre-save timestamp loaded after a process interruption.
    record["placements"][0]["before_modified_at"] = registry.async_get(
        sensor_id
    ).modified_at.isoformat()
    recover_placements(hass, record, committed=True)
    assert registry.async_get(sensor_id).area_id == assignment
    registry.async_update_entity(sensor_id, area_id=None)
    recover_placements(hass, record, committed=True)
    assert registry.async_get(sensor_id).area_id is None
    recover_placements(hass, record, committed=False)
    assert registry.async_get(sensor_id).area_id is None
