"""Retained history must remain private, reviewable, and transactionally restorable."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, patch

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel import (
    configuration_report,
    source_revision,
    websocket_history,
    websocket_restore_preview,
)
from custom_components.ampio.panel_storage import DATA_KEY, PanelSaveError, manager

from .test_integration import setup_entry
from .test_panel_storage import changed

if TYPE_CHECKING:
    from collections.abc import Callable

    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


@pytest.fixture(autouse=True)
def enable_history_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only this suite enables reviewed configuration restoration."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")


async def test_empty_history_does_not_create_backup_or_reload(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Opening history must not manufacture a version or initialize a connection."""
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    tx = manager(hass)
    with patch.object(tx, "save") as save:
        connection = Mock(user=Mock(is_admin=True, id="admin"))
        websocket_history(hass, connection, {"id": 1, "entry_id": entry.entry_id})
        await hass.async_block_till_done(wait_background_tasks=True)
        assert connection.send_result.call_args.args[1] == {
            "versions": [],
            "busy": False,
        }
        save.assert_not_called()
    assert dict(entry.data) == before
    assert len(apis) == 1
    apis[0].send.assert_not_awaited()


async def test_history_deduplicates_and_loads_legacy_records_after_restart(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Snapshots predating operation labels remain selectable after cache loss."""
    entry = await setup_entry(hass)
    original = deepcopy(entry.data["ampio_config"])
    tx = manager(hass)
    first = changed(entry)
    await tx.apply(
        entry, "admin", tx.prepare(entry, "admin", first, operation="import")
    )
    second = deepcopy(first)
    second["devices"][0]["sensors"][0]["name"] = "Second version"
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", second))
    journal = deepcopy(tx.journals[entry.entry_id])
    journal["history"][0].pop("operation")
    await tx.save(entry.entry_id, journal)
    versions = (await tx.history(entry))["versions"]
    assert len(versions) == 3
    assert sum(v["current"] for v in versions) == 1
    assert versions[0]["version_id"] == source_revision(second)
    assert all(v["modules"] == len(original["devices"]) for v in versions)
    assert all(
        set(v)
        == {"version_id", "time", "kind", "operation", "current", "modules", "entities"}
        for v in versions
    )
    assert "Changed temperature" not in str(versions)
    hass.data.pop(DATA_KEY)
    reloaded = manager(hass)
    assert (await reloaded.history(entry))["versions"] == versions
    target, _ = await reloaded.history_target(entry, source_revision(original))
    target["devices"].clear()
    assert (await reloaded.history_target(entry, source_revision(original)))[
        0
    ] == original
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize("phase", ["prepared", "reverted", "conflict"])
async def test_unsuccessful_targets_are_never_versions(
    hass: HomeAssistant, phase: str
) -> None:
    """An incomplete/failed save exposes only its actual before-backup."""
    original = {"devices": []}
    target = {"devices": [{"can_id": 1, "model": 44, "name": "Failed target"}]}
    entry = MockConfigEntry(
        domain="ampio", data={"ampio_config": original, "password": "private-broker"}
    )
    entry.add_to_hass(hass)
    tx = manager(hass)
    await tx.save(
        entry.entry_id,
        {
            "history": [
                {
                    "phase": phase,
                    "time": "2026-12-04T10:00:00+00:00",
                    "before": original,
                    "after": target,
                }
            ]
        },
    )
    versions = (await tx.history(entry))["versions"]
    assert len(versions) == 1
    assert versions[0]["kind"] == "backup"
    assert versions[0]["current"]
    assert "private-broker" not in str(versions)
    with pytest.raises(PanelSaveError, match="nie jest już dostępna"):
        await tx.history_target(entry, source_revision(target))


@pytest.mark.parametrize("write", [True, False])
async def test_selected_restore_review_and_undo_preserve_registry_and_connection(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
    *,
    write: bool,
) -> None:
    """Restoring an old version is inert until confirmation; removed rows retain IDs."""
    entry = await setup_entry(hass)
    original = deepcopy(dict(entry.data))
    tx = manager(hass)
    first = changed(entry)
    first["devices"][0]["binary_sensors"].append(
        {"id": "history_flag1", "name": "Historical flag", "states": ["flag.1"]}
    )
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", first))
    second = deepcopy(first)
    second["devices"][0]["sensors"][0]["name"] = "Later temperature"
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", second))
    registry = er.async_get(hass)
    row = next(
        r for r in registry.entities.values() if r.unique_id.endswith("_history_flag1")
    )
    registry.async_update_entity(
        row.entity_id, new_entity_id="binary_sensor.history_custom", name="Custom name"
    )
    identities = {
        r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
    }
    before = deepcopy(dict(entry.data))
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1" if write else "0")
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_restore_preview(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "version_id": source_revision(original["ampio_config"]),
            "base_revision": source_revision(second),
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    result = connection.send_result.call_args.args[1]
    assert result["operation"] == "restore_history"
    assert result["summary"]["removed"] == 1
    assert dict(entry.data) == before
    assert ("review_token" in result) == write
    if write:
        await tx.apply(entry, "admin", result["review_token"])
        assert entry.data["ampio_config"] == original["ampio_config"]
        assert {
            k: v
            for k, v in entry.data.items()
            if k
            not in (
                "ampio_config",
                "configuration_source",
                "panel_transaction",
                "entity_exposure_defaults",
            )
        } == {
            k: v
            for k, v in original.items()
            if k not in ("ampio_config", "entity_exposure_defaults")
        }
        assert {
            r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
        } == identities
        assert (
            tx.journals[entry.entry_id]["history"][-1]["operation"] == "restore_history"
        )
        target, backup = await tx.restore_target(entry)
        assert target == second
        await tx.apply(
            entry,
            "admin",
            tx.prepare(entry, "admin", target, operation="restore", cleanup=backup),
        )
        assert entry.data["ampio_config"] == second
        assert {
            r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
        } == identities
    for api in apis:
        api.send.assert_not_awaited()


async def test_history_retention_and_foreign_versions(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Only the chosen entry's retained snapshots can become a review target."""
    entry = await setup_entry(hass)
    initial = deepcopy(entry.data["ampio_config"])
    tx = manager(hass)
    foreign = MockConfigEntry(domain="ampio", data={"ampio_config": {"devices": []}})
    foreign.add_to_hass(hass)
    for number in range(6):
        target = changed(entry)
        target["devices"][0]["sensors"][0]["name"] = f"Version {number}"
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert len(tx.journals[entry.entry_id]["history"]) == 5
    current_version = source_revision(entry.data["ampio_config"])
    for chosen, version in (
        (entry, source_revision(initial)),
        (foreign, current_version),
        (entry, "0" * 64),
    ):
        connection = Mock(user=Mock(is_admin=True, id="admin"))
        websocket_restore_preview(
            hass,
            connection,
            {"id": 1, "entry_id": chosen.entry_id, "version_id": version},
        )
        await hass.async_block_till_done(wait_background_tasks=True)
        assert connection.send_error.call_args.args[1] == "version_not_found"
    assert not tx.tokens
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize("when", ["before", "during", "after"])
async def test_history_preview_rejects_concurrent_changes(
    hass: HomeAssistant, apis: list[AmpioBridge], when: str
) -> None:
    """Bind history review to the same full entry revision as every other save."""
    entry = await setup_entry(hass)
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", changed(entry)))
    version = (await tx.history(entry))["versions"][-1]["version_id"]
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    original = hass.async_add_executor_job

    async def executor(func: Callable, *args: Any) -> Any:
        if when == "during" and func is configuration_report:
            hass.config_entries.async_update_entry(entry, options={"changed": True})
        return await original(func, *args)

    with patch.object(hass, "async_add_executor_job", side_effect=executor):
        websocket_restore_preview(
            hass,
            connection,
            {
                "id": 1,
                "entry_id": entry.entry_id,
                "version_id": version,
                "base_revision": "0" * 64
                if when == "before"
                else source_revision(entry.data["ampio_config"]),
            },
        )
        await hass.async_block_till_done(wait_background_tasks=True)
    if when == "after":
        token = connection.send_result.call_args.args[1]["review_token"]
        hass.config_entries.async_update_entry(entry, options={"changed": True})
        await hass.async_block_till_done()
        with pytest.raises(PanelSaveError, match="zmieniła się"):
            await tx.apply(entry, "admin", token)
    else:
        assert connection.send_error.call_args.args[1] == "source_changed"
        assert not tx.tokens


async def test_history_incompatible_version_reports_error_without_token(
    hass: HomeAssistant,
) -> None:
    """An obsolete model cannot produce a save token or leak raw validation input."""
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": {"devices": []}})
    entry.add_to_hass(hass)
    invalid = {"devices": [{"can_id": 1, "model": 9999, "name": "Private old module"}]}
    tx = manager(hass)
    await tx.save(
        entry.entry_id,
        {
            "history": [
                {
                    "phase": "committed",
                    "time": "2026-12-04T10:00:00+00:00",
                    "before": invalid,
                    "after": {"devices": []},
                }
            ]
        },
    )
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_restore_preview(
        hass,
        connection,
        {"id": 1, "entry_id": entry.entry_id, "version_id": source_revision(invalid)},
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert connection.send_error.call_args.args[1] == "invalid_backup"
    assert "Private old module" not in str(connection.send_error.call_args)
    assert not tx.tokens
