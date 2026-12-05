"""Exercise reviewed persistence with actual HA reloads and captured CAN I/O."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
from aioampio.models.light import Light
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.ampio.panel import websocket_apply, websocket_restore_preview
from custom_components.ampio.panel_storage import (
    DATA_KEY,
    PanelSaveError,
    manager,
)

from .test_integration import entity_id, setup_entry
from .test_light_groups import make_group_entry

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


@pytest.fixture(autouse=True)
def enable_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only this suite opts into experimental persistence."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")


def changed(entry: ConfigEntry) -> dict:
    """Use a metadata rename that needs no actuator command."""
    target = deepcopy(entry.data["ampio_config"])
    target["devices"][0]["sensors"][0]["name"] = "Changed temperature"
    return target


async def test_apply_and_restore_keep_registry_preferences_and_credentials(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
) -> None:
    """Reload once per save; retain user IDs, custom metadata, and all devices."""
    entry = await setup_entry(hass)
    original = deepcopy(dict(entry.data))
    registry = er.async_get(hass)
    sensor_id = entity_id(hass, "sensor", "sensor1")
    registry.async_update_entity(
        sensor_id, new_entity_id="sensor.custom_id", name="My name", icon="mdi:star"
    )
    before = dict(registry.entities)
    devices = {
        d.id
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    tx = manager(hass)
    token = tx.prepare(entry, "admin", changed(entry))
    assert (await tx.apply(entry, "admin", token))["status"] == "applied"
    await hass.async_block_till_done()
    assert len(apis) == 2
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["ampio_config"] == changed(entry)
    assert entry.data["configuration_source"] == "panel"
    assert {
        k: v
        for k, v in entry.data.items()
        if k not in ("ampio_config", "configuration_source", "panel_transaction")
    } == {k: v for k, v in original.items() if k != "ampio_config"}
    assert set(registry.entities) == set(before)
    for key, old in before.items():
        new = registry.entities[key]
        assert (
            new.id,
            new.entity_id,
            new.name,
            new.icon,
            new.area_id,
            new.options,
            new.labels,
        ) == (
            old.id,
            old.entity_id,
            old.name,
            old.icon,
            old.area_id,
            old.options,
            old.labels,
        )
    assert {
        d.id
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    } == devices
    assert tx.status(entry)["can_restore"]
    backup, record = await tx.restore_target(entry)
    restore = tx.prepare(entry, "admin", backup, operation="restore", cleanup=record)
    await tx.apply(entry, "admin", restore)
    await hass.async_block_till_done()
    assert len(apis) == 3
    assert entry.data["ampio_config"] == original["ampio_config"]
    assert len(entry.update_listeners) == 1
    for api in apis:
        api.send.assert_not_awaited()


async def test_restore_cleans_only_new_registry_entries(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """An added flag disappears on undo; existing and foreign rows survive."""
    entry = await setup_entry(hass)
    registry = er.async_get(hass)
    foreign = registry.async_get_or_create("sensor", "helper", "unrelated")
    before = set(registry.entities)
    target = changed(entry)
    target["devices"][0]["binary_sensors"].append(
        {"id": "flag1", "name": "New flag", "states": ["bin.1"]}
    )
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    await hass.async_block_till_done()
    assert len(registry.entities) == len(before) + 1
    backup, record = await tx.restore_target(entry)
    await tx.apply(
        entry,
        "admin",
        tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
    )
    await hass.async_block_till_done()
    assert set(registry.entities) == before
    assert registry.async_get(foreign.entity_id)
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize("failure", ["backup", "setup", "commit", "unload"])
async def test_failures_preserve_previous_configuration(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    failure: str,
) -> None:
    """No partial configuration survives a recoverable storage/reload failure."""
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    tx = manager(hass)
    token = tx.prepare(entry, "admin", changed(entry))
    original_save = tx.save
    saves = 0

    async def save(*args: Any) -> None:
        nonlocal saves
        saves += 1
        if (failure == "backup" and saves == 1) or (failure == "commit" and saves == 2):
            raise OSError
        await original_save(*args)

    real_setup = entry.async_setup
    setups = 0

    async def setup(*args: Any, **kwargs: Any) -> None:
        nonlocal setups
        setups += 1
        if failure == "setup" and setups == 1:
            return
        await real_setup(*args, **kwargs)

    with (
        patch.object(tx, "save", side_effect=save),
        patch.object(entry, "async_setup", side_effect=setup),
        patch.object(
            entry,
            "async_unload",
            new=AsyncMock(return_value=False)
            if failure == "unload"
            else entry.async_unload,
        ),
        pytest.raises(PanelSaveError) as error,
    ):
        await tx.apply(entry, "admin", token)
    assert (
        error.value.code
        == {
            "backup": "backup_failed",
            "setup": "save_reverted",
            "commit": "save_reverted",
            "unload": "unload_failed",
        }[failure]
    )
    assert dict(entry.data) == before
    assert entry.state is ConfigEntryState.LOADED
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize(
    "change", ["config", "password", "options", "expired", "user", "gate", "busy"]
)
async def test_stale_or_unauthorized_review_never_unloads(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    """Bind confirmation to user, expiry, full entry data/options and the gate."""
    entry = await setup_entry(hass)
    tx = manager(hass)
    token = tx.prepare(entry, "admin", changed(entry))
    if change in ("config", "password", "options"):
        # Remove the ordinary auto-reload listener to isolate invalidation.
        for listener in list(entry.update_listeners):
            entry.update_listeners.remove(listener)
        if change == "options":
            hass.config_entries.async_update_entry(
                entry, options={"module_timeout": 90}
            )
        else:
            data = dict(entry.data)
            data["password" if change == "password" else "ampio_config"] = (
                "other" if change == "password" else changed(entry)
            )
            hass.config_entries.async_update_entry(entry, data=data)
    if change == "expired":
        tx.tokens[token]["expires"] = 0
    if change == "gate":
        monkeypatch.delenv("AMPIO_EXPERIMENTAL_PANEL_WRITE")
    if change == "busy":
        await entry.setup_lock.acquire()
    before = deepcopy(dict(entry.data))
    try:
        with pytest.raises(PanelSaveError):
            await tx.apply(entry, "other" if change == "user" else "admin", token)
    finally:
        if change == "busy":
            entry.setup_lock.release()
    assert dict(entry.data) == before
    assert len(apis) == 1
    apis[0].stop.assert_not_awaited()


async def test_noop_does_not_save_or_reload_and_token_is_single_use(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Repeated confirmation cannot accidentally reload or restore again."""
    entry = await setup_entry(hass)
    tx = manager(hass)
    token = tx.prepare(entry, "admin", dict(entry.data["ampio_config"]))
    assert await tx.apply(entry, "admin", token) == {"status": "unchanged"}
    with pytest.raises(PanelSaveError, match="Podgląd wygasł"):
        await tx.apply(entry, "admin", token)
    assert not tx.journals.get(entry.entry_id, {"history": []})["history"]
    assert len(apis) == 1


@pytest.mark.parametrize(
    ("phase", "persisted"),
    [
        ("prepared", "after"),
        ("prepared", "before"),
        ("committed", "before"),
        ("committed", "after"),
        ("reverted", "after"),
        ("committed", "foreign"),
    ],
)
async def test_startup_recovery_handles_delayed_entry_persistence(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
    persisted: str,
) -> None:
    """Durable journal recovers on restart even with the experimental UI off."""
    entry = await setup_entry(hass)
    tx = manager(hass)
    before = deepcopy(dict(entry.data))
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", changed(entry)))
    after = deepcopy(dict(entry.data))
    journal = deepcopy(tx.journals[entry.entry_id])
    journal["history"][-1]["phase"] = phase
    await tx.save(entry.entry_id, journal)
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = after if persisted == "after" else before
    if persisted == "foreign":
        stored = {**before, "password": "new-private-password"}
    hass.config_entries.async_update_entry(entry, data=stored)
    hass.data.pop(DATA_KEY)
    monkeypatch.delenv("AMPIO_EXPERIMENTAL_PANEL_WRITE")
    await manager(hass).recover(entry)
    expected = (
        after
        if phase == "committed" and persisted != "foreign"
        else stored
        if persisted == "foreign"
        else before
    )
    assert dict(entry.data) == expected
    assert "password" not in str(manager(hass).journals)


async def test_websocket_restore_review_is_read_only_then_apply_requires_token(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """The browser never supplies raw YAML or backup bodies to the write command."""
    entry = await setup_entry(hass)
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", changed(entry)))
    before = deepcopy(dict(entry.data))
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_restore_preview(hass, connection, {"id": 1, "entry_id": entry.entry_id})
    await hass.async_block_till_done(wait_background_tasks=True)
    result = connection.send_result.call_args.args[1]
    assert result["operation"] == "restore"
    assert result["summary"]["changed"] == 1
    assert dict(entry.data) == before
    websocket_apply(
        hass,
        connection,
        {"id": 2, "entry_id": entry.entry_id, "review_token": result["review_token"]},
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert connection.send_result.call_args.args[1]["status"] == "applied"


async def test_simultaneous_confirmation_is_rejected(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """A second request cannot enter the transaction while its backup is writing."""
    entry = await setup_entry(hass)
    tx = manager(hass)
    token = tx.prepare(entry, "admin", changed(entry))
    entered, release = asyncio.Event(), asyncio.Event()
    original_save = tx.save

    async def save(*args: Any) -> None:
        entered.set()
        await release.wait()
        await original_save(*args)

    with patch.object(tx, "save", side_effect=save):
        task = asyncio.create_task(tx.apply(entry, "admin", token))
        await entered.wait()
        try:
            with pytest.raises(PanelSaveError):
                await tx.apply(entry, "admin", token)
        finally:
            release.set()
        await task


@pytest.mark.skipif(
    "members_visible" not in Light.__dataclass_fields__,
    reason="Requires the library's group visibility defaults",
)
async def test_new_group_and_restore_allow_visibility_bookkeeping(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
) -> None:
    """Group setup's derived entry cache must not look like a conflicting user edit."""
    entry = make_group_entry()
    source = deepcopy(entry.data["ampio_config"])
    source["devices"][0]["light_groups"] = []
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "ampio_config": source}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    before = set(registry.entities)
    target = deepcopy(source)
    target["devices"][0]["light_groups"] = [
        {
            "id": "new1",
            "name": "New group",
            "members": ["light1", "light2"],
            "members_visible": False,
        }
    ]
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert entry.state is ConfigEntryState.LOADED
    member = entity_id(hass, "light", "light1")
    assert registry.async_get(member).hidden_by is er.RegistryEntryHider.INTEGRATION
    backup, record = await tx.restore_target(entry)
    await tx.apply(
        entry,
        "admin",
        tx.prepare(entry, "admin", backup, cleanup=record, operation="restore"),
    )
    await hass.async_block_till_done()
    assert entry.data["ampio_config"] == source
    assert set(registry.entities) == before
    assert registry.async_get(member).hidden_by is None
    for api in apis:
        api.send.assert_not_awaited()


async def test_failed_later_save_keeps_last_successful_backup(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """A reverted attempt must not hide the backup of the current committed source."""
    entry = await setup_entry(hass)
    original = deepcopy(entry.data["ampio_config"])
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", changed(entry)))
    next_config = changed(entry)
    next_config["devices"][0]["name"] = "Another attempt"
    with patch.object(entry, "async_unload", new=AsyncMock(return_value=False)):
        for _ in range(6):
            with pytest.raises(PanelSaveError):
                await tx.apply(entry, "admin", tx.prepare(entry, "admin", next_config))
    assert len(tx.journals[entry.entry_id]["history"]) == 5
    assert tx.status(entry)["can_restore"]
    backup, _ = await tx.restore_target(entry)
    assert backup == original


async def test_failed_real_bridge_connection_restores_running_source(
    hass: HomeAssistant, apis: list[AmpioBridge], runtime_connection: AsyncMock
) -> None:
    """Exercise actual ConfigEntryNotReady cleanup/retry cancellation on rollback."""
    entry = await setup_entry(hass)
    original = deepcopy(dict(entry.data))
    runtime_connection.side_effect = [False, True]
    tx = manager(hass)
    with pytest.raises(PanelSaveError, match="Przywrócono"):
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", changed(entry)))
    assert dict(entry.data) == original
    assert entry.state is ConfigEntryState.LOADED
    assert len(apis) == 3
    for api in apis:
        api.send.assert_not_awaited()
