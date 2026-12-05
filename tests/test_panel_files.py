"""Exercise portable YAML review, private exports, and transactional import."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, patch

import pytest
import yaml
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel import (
    source_revision,
    websocket_export,
    websocket_import_preview,
)
from custom_components.ampio.panel_files import MAX_FILE_BYTES, import_configuration
from custom_components.ampio.panel_project import configuration_report
from custom_components.ampio.panel_storage import manager

from .test_integration import setup_entry
from .test_panel_project import source_config

if TYPE_CHECKING:
    from collections.abc import Callable

    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


def test_backup_round_trip_preserves_full_source() -> None:
    """Use the same full configuration format as existing YAML integrations."""
    source = source_config()
    before = deepcopy(source)
    target, report = import_configuration(yaml.safe_dump(source), source)
    assert target == before == source
    assert report["changes"] == []
    assert report["operation"] == "import"
    assert yaml.safe_load(report["yaml"]) == source


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        "{}",
        "devices: {}",
        "kind: ampio-panel-prototype\nproject: {}",
        "devices: []\ndevices: []",
        "devices: []\n1: wrong-key",
        "devices: [",
        "devices: &loop [*loop]",
        "devices: []\noutputs: [.nan]",
        "devices: !!python/object/apply:os.system ['not-executed']",
        "devices: [{can_id: 1, model: 9999, name: Unsupported}]",
        "devices: [{can_id: 1, model: 44, name: A}, {can_id: 1, model: 44, name: B}]",
    ],
)
def test_invalid_or_ambiguous_files_are_rejected(text: str) -> None:
    """No empty/wrong document or unsafe/coercive YAML reaches a save token."""
    with pytest.raises((ValueError, TypeError, yaml.YAMLError)):
        import_configuration(text, {"devices": []})


def test_file_limits_count_utf8_bytes_and_expanded_aliases() -> None:
    """Reject actual oversized bytes and small inputs with excessive expansion."""
    with pytest.raises(ValueError, match="2 MB"):
        import_configuration("#" + "ą" * (MAX_FILE_BYTES // 2), {"devices": []})
    text = "devices: []\na: &a [1, 2, 3, 4, 5, 6, 7, 8, 9, 0]\n"
    for key in "bcdef":
        prev = chr(ord(key) - 1)
        text += f"{key}: &{key} [" + ", ".join([f"*{prev}"] * 10) + "]\n"
    with pytest.raises(ValueError, match="złożona"):
        import_configuration(text, {"devices": []})


def test_import_reports_general_module_and_routing_changes() -> None:
    """A topology/model/routing change must not masquerade as an unchanged file."""
    before = {
        "devices": [
            {
                "can_id": 1,
                "model": 4,
                "pcb": 5,
                "name": "Relay",
                "alarm_control_panels": [
                    {
                        "id": "alarm1",
                        "name": "Alarm",
                        "states": ["armed.1"],
                    }
                ],
            }
        ]
    }
    target = deepcopy(before)
    target["areas"] = [{"id": "room", "name": "Room"}]
    target["devices"][0]["pcb"] = 7
    target["devices"][0]["alarm_control_panels"][0]["states"] = ["armed.2"]
    report = configuration_report(before, target)
    assert {f["field"] for c in report["changes"] for f in c["fields"]} == {
        "pcb",
        "states",
        "name",
    }
    assert "armed.2" in report["yaml"]


async def test_export_uses_active_source_and_never_connection_credentials(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """The download is a configuration backup, independent of browser edits."""
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_export(hass, connection, {"id": 1, "entry_id": entry.entry_id})
    await hass.async_block_till_done(wait_background_tasks=True)
    result = connection.send_result.call_args.args[1]
    assert yaml.safe_load(result["yaml"]) == before["ampio_config"]
    assert all(
        key not in yaml.safe_load(result["yaml"])
        for key in ("host", "port", "password", "transport")
    )
    assert dict(entry.data) == before
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize("write", [True, False])
async def test_import_review_and_apply_preserve_identity_and_allow_undo(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
    *,
    write: bool,
) -> None:
    """Preview is inert; only an opted-in, reviewed save reloads and makes a backup."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1" if write else "0")
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    registry = er.async_get(hass)
    identities = {r.id: r.entity_id for r in registry.entities.values()}
    target = deepcopy(before["ampio_config"])
    target["devices"][0]["sensors"][0]["name"] = "Portable import"
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_import_preview(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision(before["ampio_config"]),
            "yaml": yaml.safe_dump(target),
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    result = connection.send_result.call_args.args[1]
    assert result["operation"] == "import"
    assert result["summary"]["changed"] == 1
    assert dict(entry.data) == before
    assert len(apis) == 1
    assert ("review_token" in result) == write
    if write:
        tx = manager(hass)
        await tx.apply(entry, "admin", result["review_token"])
        await hass.async_block_till_done()
        assert entry.data["ampio_config"] == target
        assert {
            k: v
            for k, v in entry.data.items()
            if k not in ("ampio_config", "configuration_source", "panel_transaction")
        } == {k: v for k, v in before.items() if k != "ampio_config"}
        assert {r.id: r.entity_id for r in registry.entities.values()} == identities
        backup, record = await tx.restore_target(entry)
        await tx.apply(
            entry,
            "admin",
            tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
        )
        assert entry.data["ampio_config"] == before["ampio_config"]
    for api in apis:
        api.send.assert_not_awaited()


@pytest.mark.parametrize("when", ["before", "during"])
async def test_import_rejects_stale_configuration_or_connection(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, when: str
) -> None:
    """A slow file validation cannot mint a token against a changed connection."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    source = {"devices": []}
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    base = source_revision(source)

    def validate(text: str, original: dict) -> tuple[dict, dict]:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "host": "changed"}
        )
        return import_configuration(text, original)

    if when == "before":
        base = "0" * 64
    # Do not mutate HA on the worker thread: simulate the completed worker callback.
    original_executor = hass.async_add_executor_job

    async def executor(func: Callable, *args: Any) -> Any:
        if when == "during" and func is import_configuration:
            return validate(*args)
        return await original_executor(func, *args)

    with patch.object(hass, "async_add_executor_job", side_effect=executor):
        websocket_import_preview(
            hass,
            connection,
            {
                "id": 1,
                "entry_id": entry.entry_id,
                "base_revision": base,
                "yaml": "devices: []",
            },
        )
        await hass.async_block_till_done(wait_background_tasks=True)
    assert connection.send_error.call_args.args[1] == "source_changed"
    assert not manager(hass).tokens


async def test_invalid_file_error_does_not_echo_uploaded_secrets(
    hass: HomeAssistant,
) -> None:
    """Safe user errors must not include a model/parser exception's raw input."""
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": {"devices": []}})
    entry.add_to_hass(hass)
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_import_preview(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision({"devices": []}),
            "yaml": "devices: [super-private-secret]",
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert connection.send_error.call_args.args[1] == "invalid_file"
    assert "super-private-secret" not in str(connection.send_error.call_args)
    assert not manager(hass).tokens
