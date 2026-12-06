"""Discovery metadata, command boundaries, catalogue trust, and module rollback."""

from __future__ import annotations

import asyncio
import threading
from collections import deque
from copy import deepcopy
from functools import partial
from time import sleep
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, patch

import aioampio
import can
import pytest
import yaml
from aioampio.models.config import DeviceCfg
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel import source_revision, websocket_compile
from custom_components.ampio.panel_discovery import (
    CONTROLLER_ID,
    DATA_KEY,
    LEGACY_NO_OUTPUT_PROFILE_NOTE,
    NO_OUTPUT_PROFILE_NOTE,
    DiscoveryError,
    DiscoveryManager,
    ReadOnlyBus,
    ScanCancelledError,
    manager,
    module_seed,
    scan_connection,
)
from custom_components.ampio.panel_project import augment_device, compile_project
from custom_components.ampio.panel_storage import PanelSaveError
from custom_components.ampio.panel_storage import manager as transactions

from .test_integration import setup_entry
from .test_panel_project import project_for

ScanOptions = (
    aioampio.DiscoveryOptions
    if hasattr(aioampio, "DiscoveryOptions")
    else pytest.importorskip("ampio_discovery.scanner").ScanOptions
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


def module_row(**overrides: Any) -> dict:
    """Use a hardware identity independent of its effective CAN address."""
    return {
        "factory_id": 0x900,
        "effective_address": 0x456,
        "model": 44,
        "pcb": 1,
        "software": 42,
        "protocol": 12,
        "model_name": "MSENS",
        "name": "New room",
        "counts": {"binary_inputs": 0, "flags": 32},
        "supported_functions": None,
        "warnings": [],
        **overrides,
    }


class ScriptedBus:
    """Independently emulate wire replies, without calling production decoders."""

    def __init__(self) -> None:
        """Start an empty receive queue and capture every transmitted payload."""
        self.frames = deque()
        self.sent = []
        self.closed = False

    def send(self, message: can.Message, **_kwargs: Any) -> None:
        """Answer only discovery/name/Info3 requests with separate wire fixtures."""
        data = bytes(message.data)
        self.sent.append(data)
        assert message.arbitration_id == CONTROLLER_ID
        if data == b"\xef":
            payloads = [bytes([0xEE, 44, 1, 12, 42, 0, 0, 0])]
        elif data == b"\xff":
            payloads = [bytes([15, 44, 0, 42, 1, 12])]
        elif len(data) == 5 and data[4] in (1, 3):
            if data[4] == 1:
                raw = b"New room".ljust(36, b"\0")
            else:
                raw = bytearray(48)
                raw[30:34] = (0x456).to_bytes(4, "little")
                raw[40] = 32
            payloads = [
                bytes([15, i]) + raw[i * 6 : i * 6 + 6] for i in range(len(raw) // 6)
            ]
        else:
            pytest.fail(f"Unexpected command {data.hex()}")
        for payload in payloads:
            self.frames.append(
                can.Message(arbitration_id=0x900, is_extended_id=True, data=payload)
            )

    def recv(self, timeout: float) -> can.Message | None:
        """Respect idle timeouts and keep the external scanner's stage ordering."""
        if self.frames:
            return self.frames.popleft()
        sleep(min(timeout, 0.001))
        return None

    def shutdown(self) -> None:
        """Record guaranteed closure of the independently owned connection."""
        self.closed = True


@pytest.mark.parametrize("transport", ["mqtt", "waveshare"])
def test_real_scanner_uses_existing_transport_and_only_reads(transport: str) -> None:
    """Actual external Scanner decodes raw scripted responses on both transports."""
    bus = ScriptedBus()
    data = {
        "transport": transport,
        "host": "192.0.2.1",
        "port": 1883,
        "username": "user",
        "password": "private-password",
        "mqtt_tls": True,
        "receive_topic": "private/in",
        "send_topic": "private/out",
    }
    options = ScanOptions(
        rounds=1,
        quiet_timeout=0.005,
        scan_timeout=0.02,
        query_timeout=0.02,
        query_attempts=1,
    )
    path = (
        "aioampio.mqtt.MqttBus"
        if transport == "mqtt"
        else "custom_components.ampio.panel_discovery.can.Bus"
    )
    with (
        patch(path, return_value=bus) as factory,
        patch(
            "aioampio.DiscoveryOptions"
            if hasattr(aioampio, "DiscoveryOptions")
            else "ampio_discovery.scanner.ScanOptions",
            return_value=options,
        ),
    ):
        result = scan_connection(data, threading.Event(), lambda _: None)
    assert result["module_count"] == 1
    found = result["modules"][0]
    assert found["effective_address"] == 0x456
    assert found["factory_id"] == 0x900
    assert found["name"] == "New room"
    assert bus.closed
    assert bus.sent == [b"\xef", b"\xff", b"\0\0\x09\0\x01", b"\0\0\x09\0\x03"]
    assert factory.call_args.kwargs["ignore_config"] is True
    if transport == "mqtt":
        assert factory.call_args.kwargs["channel"] == "private/in"
        assert factory.call_args.kwargs["send_topic"] == "private/out"
        assert factory.call_args.kwargs["tls"] is True


@pytest.mark.parametrize(
    "payload",
    [
        b"\0\0\x04\x56\x16\xff\x0f\x01",
        b"\0\0\x04\x56\x14\xff\x01\0",
        b"\0\0\x04\x56\x04",
        b"\0\0\x04\x56\x16\xff\x0c\0",
    ],
)
def test_bus_boundary_rejects_all_control_and_flash_requests(payload: bytes) -> None:
    """The library scanner cannot accidentally expand its scope to configuration."""
    bus = Mock()
    wrapper = ReadOnlyBus(bus, threading.Event())
    with pytest.raises(can.CanOperationError):
        wrapper.send(
            can.Message(arbitration_id=CONTROLLER_ID, is_extended_id=True, data=payload)
        )
    bus.send.assert_not_called()


def test_stop_interrupts_receive_and_blocks_next_send() -> None:
    """Cancellation is checked in the worker, not just on its asyncio Future."""
    stop = threading.Event()
    stop.set()
    wrapper = ReadOnlyBus(Mock(), stop)
    with pytest.raises(ScanCancelledError):
        wrapper.recv(1)
    with pytest.raises(ScanCancelledError):
        wrapper.send(
            can.Message(arbitration_id=CONTROLLER_ID, data=b"\xef", is_extended_id=True)
        )


@pytest.mark.parametrize(
    ("row", "supported"),
    [
        (module_row(effective_address=None), False),
        (module_row(model=250), False),
        (module_row(), True),
        (module_row(model=22), True),
        (module_row(model=25, supported_functions=[{"id": 79, "count": 1}]), True),
    ],
)
def test_profiles_keep_unsupported_and_unknown_address_out(
    row: dict, *, supported: bool
) -> None:
    """No factory/effective-address guess and no invented support for unknown models."""
    seed, _, _ = module_seed(row)
    assert (seed is not None) == supported
    if supported:
        assert seed["can_id"] == row["effective_address"]


def test_module_seed_retains_protocol_when_the_library_supports_it() -> None:
    """Protocol is discovery metadata rather than a user-selected buzzer format."""
    seed, _, _ = module_seed(module_row(model=27, pcb=2, protocol=11))
    assert seed is not None
    if "protocol" in DeviceCfg.model_fields:
        assert seed["protocol"] == 11
    else:
        assert "protocol" not in seed


def test_discovery_augmentation_updates_protocol_and_preserves_bindings() -> None:
    """A selected discovery addition retains authoritative module metadata."""
    source = {
        "can_id": 0x21E1,
        "model": 27,
        "name": "Panel Salon",
        "panel_buzzers": [{"id": "buzzer", "name": "Buzzer"}],
    }
    assert augment_device(source, {"protocol": 11}) == {**source, "protocol": 11}
    assert "protocol" not in source
    assert augment_device({**source, "protocol": 11}, {"protocol": None}) == {
        **source,
        "protocol": 11,
    }


async def completed_scan(
    hass: HomeAssistant, entry: ConfigEntry, rows: list[dict]
) -> DiscoveryManager:
    """Complete a mocked metadata scan while using real catalogue processing."""
    discovery = manager(hass)
    await discovery.setup()
    with patch(
        "custom_components.ampio.panel_discovery.scan_connection",
        return_value={"modules": rows, "warnings": []},
    ):
        await discovery.start(entry)
        await discovery.jobs[entry.entry_id]["task"]
    assert discovery.status(entry)["state"] == "complete"
    return discovery


async def test_catalogue_persists_without_configuration_or_credential_writes(
    hass: HomeAssistant, apis: list
) -> None:
    """Discovery writes only inventory and matches aliases to configured CAN IDs."""
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    entities = dict(er.async_get(hass).entities)
    discovery = await completed_scan(
        hass, entry, [module_row(effective_address=0x123, model=4, pcb=5), module_row()]
    )
    status = discovery.status(entry)
    assert status["new_count"] == 1
    assert status["modules"][0]["configured"] is True
    assert status["modules"][0]["configured_key"] == "00000123"
    assert status["modules"][0]["pcb"] == 5
    assert status["modules"][0]["protocol"] == 12
    assert dict(entry.data) == before
    assert dict(er.async_get(hass).entities) == entities
    hass.data.pop(DATA_KEY)
    restored = manager(hass)
    await restored.setup()
    assert restored.status(entry)["new_count"] == 1
    assert restored.status(entry)["modules"][0]["protocol"] == 12
    assert "password" not in str(restored.catalogues)
    apis[0].send.assert_not_awaited()


async def test_legacy_inventory_notes_use_current_wording_without_another_scan(
    hass: HomeAssistant, apis: list
) -> None:
    """Existing scan results show updated guidance without changing storage."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(hass, entry, [module_row(model=10, pcb=6)])
    cached = discovery.catalogues[entry.entry_id]["modules"][0]
    cached["notes"] = [LEGACY_NO_OUTPUT_PROFILE_NOTE, "Keep other scan warnings."]
    before = deepcopy(discovery.catalogues)
    assert discovery.status(entry)["modules"][0]["notes"] == [
        NO_OUTPUT_PROFILE_NOTE,
        "Keep other scan warnings.",
    ]
    assert discovery.catalogues == before
    apis[0].send.assert_not_awaited()


async def test_discovered_name_compares_current_configuration_without_overwriting(
    hass: HomeAssistant, apis: list
) -> None:
    """Report an existing module rename and recompute it without another scan."""
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    discovery = await completed_scan(
        hass, entry, [module_row(effective_address=0x123, model=4, pcb=5)]
    )
    inventory = deepcopy(discovery.catalogues)
    status = discovery.status(entry)
    row = status["modules"][0]
    old_name = before["ampio_config"]["devices"][0]["name"]
    assert row["differences"] == [
        {"field": "name", "configured": old_name, "discovered": "New room"}
    ]
    assert row["can_use_name"] is True
    assert status["changed_count"] == 1
    assert status["new_count"] == 0
    assert dict(entry.data) == before
    # Existing persisted catalogues without name_read retain genuine names.
    del discovery.catalogues[entry.entry_id]["modules"][0]["name_read"]
    assert discovery.status(entry)["modules"][0]["differences"] == row["differences"]
    discovery.catalogues = inventory
    updated = deepcopy(before)
    updated["ampio_config"]["devices"][0]["name"] = "New room"
    hass.config_entries.async_update_entry(entry, data=updated)
    assert discovery.status(entry)["changed_count"] == 0
    assert discovery.status(entry)["modules"][0]["can_use_name"] is False
    assert discovery.catalogues == inventory
    apis[0].send.assert_not_awaited()


@pytest.mark.parametrize("name", [None, "", "   ", "Test module", " Test module "])
async def test_no_name_difference_for_missing_or_matching_read(
    hass: HomeAssistant, apis: list, name: str | None
) -> None:
    """Missing discovery replies must not replace real names with placeholders."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(
        hass, entry, [module_row(effective_address=0x123, model=4, pcb=5, name=name)]
    )
    assert discovery.status(entry)["changed_count"] == 0
    row = discovery.catalogues[entry.entry_id]["modules"][0]
    if not name or not name.strip():
        row["name"] = f"Moduł {row['factory_id']:08X}"
        row.pop("name_read")
        assert discovery.status(entry)["changed_count"] == 0


@pytest.mark.parametrize("duplicate", [False, True])
async def test_discovered_name_cannot_be_adopted_for_ambiguous_identity(
    hass: HomeAssistant, apis: list, *, duplicate: bool
) -> None:
    """A different model or duplicate address stays visible without a copy action."""
    entry = await setup_entry(hass)
    rows = [module_row(effective_address=0x123, model=4 if duplicate else 3, pcb=5)]
    if duplicate:
        rows.append(
            module_row(factory_id=0x901, effective_address=0x123, model=4, pcb=5)
        )
    discovery = await completed_scan(hass, entry, rows)
    status = discovery.status(entry)
    assert status["changed_count"] == len(rows)
    assert all(not row["can_use_name"] for row in status["modules"])


async def test_add_compile_apply_restore_removes_only_new_module(
    hass: HomeAssistant, apis: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retain old device/entity IDs; undo cleans the new module and diagnostics."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    source = deepcopy(entry.data["ampio_config"])
    entities = dict(er.async_get(hass).entities)
    devices = {
        d.id
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    }
    discovery = await completed_scan(hass, entry, [module_row()])
    candidate = discovery.status(entry)["modules"][0]
    draft = project_for({"devices": [*source["devices"], candidate["configuration"]]})
    new = draft["modules"][-1]
    new["discoveryId"] = candidate["discovery_id"]
    for row in new["rows"][1:]:
        row["enabled"] = False
    connection = Mock(user=Mock(is_admin=True, id="admin"))
    websocket_compile(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision(source),
            "project": draft,
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    connection.send_error.assert_not_called()
    report = connection.send_result.call_args.args[1]
    assert report["summary"]["modules"] == 2
    assert report["summary"]["added"] == 2  # Module and one selected sensor.
    tx = transactions(hass)
    await tx.apply(entry, "admin", report["review_token"])
    await hass.async_block_till_done()
    assert len(entry.data["ampio_config"]["devices"]) == 2
    assert len(er.async_get(hass).entities) > len(entities)
    assert dr.async_get(hass).async_get_device_by_identifier(
        ("ampio", "00000456"), entry.entry_id
    )
    backup, record = await tx.restore_target(entry)
    await tx.apply(
        entry,
        "admin",
        tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
    )
    await hass.async_block_till_done()
    assert entry.data["ampio_config"] == source
    assert set(er.async_get(hass).entities) == set(entities)
    assert {
        d.id
        for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    } == devices
    for key, original in entities.items():
        assert er.async_get(hass).entities[key].id == original.id
    for api in apis:
        api.send.assert_not_awaited()


async def test_browser_cannot_forge_discovered_identity_or_transport(
    hass: HomeAssistant, apis: list
) -> None:
    """A forged CAN ID/model/feedback is never accepted as a discovered source."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(hass, entry, [module_row()])
    candidate = discovery.status(entry)["modules"][0]
    project = {"modules": [{"key": "00000456", "discoveryId": "forged"}]}
    with pytest.raises(DiscoveryError):
        discovery.additions(entry, project)
    project["modules"][0]["discoveryId"] = candidate["discovery_id"]
    project["modules"][0]["key"] = "00000555"
    with pytest.raises(DiscoveryError):
        discovery.additions(entry, project)
    # A connection change invalidates cached hardware metadata.
    with patch(
        "custom_components.ampio.panel_discovery.connection_revision",
        return_value="different",
    ):
        project["modules"][0]["key"] = "00000456"
        with pytest.raises(DiscoveryError):
            discovery.additions(entry, project)


async def test_duplicate_effective_address_disables_both_proposals(
    hass: HomeAssistant, apis: list
) -> None:
    """Do not arbitrarily choose one of two physical identities sharing an address."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(
        hass, entry, [module_row(), module_row(factory_id=0x901)]
    )
    assert all(r["configuration"] is None for r in discovery.status(entry)["modules"])


async def test_cancellation_keeps_previous_inventory_and_releases_locks(
    hass: HomeAssistant, apis: list
) -> None:
    """No partial scan replaces accepted inventory; repeated scans remain possible."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(hass, entry, [module_row()])
    before = deepcopy(discovery.catalogues)
    entered = threading.Event()

    def scan(_data: dict, stop: threading.Event, _progress: Any) -> None:
        entered.set()
        stop.wait(timeout=2)
        raise ScanCancelledError

    with (
        patch(
            "custom_components.ampio.panel_discovery.scan_connection", side_effect=scan
        ),
        patch.object(
            hass,
            "async_add_executor_job",
            side_effect=lambda target, *args: (
                asyncio.get_running_loop().run_in_executor(None, partial(target, *args))
            ),
        ),
    ):
        await discovery.start(entry)
        with pytest.raises(DiscoveryError):
            await discovery.start(entry)
        discovery.cancel(entry)
        await discovery.jobs[entry.entry_id]["task"]
    assert discovery.catalogues == before
    assert discovery.status(entry)["state"] == "cancelled"
    assert not transactions(hass).busy(entry.entry_id)
    assert not discovery.network_lock.locked()


async def test_new_profile_proposals_do_not_change_unselected_existing_source(
    hass: HomeAssistant, apis: list
) -> None:
    """A retained MSENS can enable another discovered profile measurement later."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(hass, entry, [module_row()])
    candidate = discovery.status(entry)["modules"][0]
    seed = candidate["configuration"]
    source = {"devices": [{**seed, "sensors": seed["sensors"][:1]}]}
    draft = project_for({"devices": [seed]})
    for r in draft["modules"][0]["rows"][1:]:
        r["enabled"] = False
    result = yaml.safe_load(compile_project(source, draft, [candidate])["yaml"])
    assert result == source
    draft["modules"][0]["rows"][1]["enabled"] = True
    result = yaml.safe_load(compile_project(source, draft, [candidate])["yaml"])
    assert len(result["devices"][0]["sensors"]) == 2


@pytest.mark.parametrize("failure", ["connection", "storage"])
async def test_failed_scan_preserves_catalogue_and_hides_credentials(
    hass: HomeAssistant, apis: list, failure: str
) -> None:
    """Transport and disk failures must not publish partial inventory."""
    entry = await setup_entry(hass)
    discovery = await completed_scan(hass, entry, [module_row()])
    before = deepcopy(discovery.catalogues)
    exception = OSError("private-password-and-host")
    with (
        patch(
            "custom_components.ampio.panel_discovery.scan_connection",
            side_effect=exception if failure == "connection" else None,
            return_value={"modules": [], "warnings": []},
        ),
        patch.object(discovery.store, "async_save", side_effect=exception),
    ):
        await discovery.start(entry)
        await discovery.jobs[entry.entry_id]["task"]
    status = discovery.status(entry)
    assert status["state"] == "error"
    assert "private-password" not in str(status)
    assert discovery.catalogues == before
    assert not transactions(hass).busy(entry.entry_id)


async def test_empty_scan_does_not_remove_existing_ha_modules(
    hass: HomeAssistant, apis: list
) -> None:
    """An empty discovery window must not delete configured modules."""
    entry = await setup_entry(hass)
    before = deepcopy(dict(entry.data))
    discovery = await completed_scan(hass, entry, [])
    assert discovery.status(entry)["modules"] == []
    assert dict(entry.data) == before


async def test_optional_dependency_missing_keeps_panel_readable(
    hass: HomeAssistant, apis: list
) -> None:
    """Default installations do not acquire a new unpublished runtime requirement."""
    entry = await setup_entry(hass)
    discovery = manager(hass)
    with patch(
        "custom_components.ampio.panel_discovery.discovery_available",
        return_value=False,
    ):
        await discovery.setup()
    assert not discovery.status(entry)["available"]
    with pytest.raises(DiscoveryError):
        await discovery.start(entry)
    assert not discovery.network_lock.locked()


async def test_new_module_cannot_take_another_entries_device(
    hass: HomeAssistant, apis: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recheck cross-entry ownership even after an otherwise valid preview."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    discovery = await completed_scan(hass, entry, [module_row()])
    candidate = discovery.status(entry)["modules"][0]
    target = deepcopy(entry.data["ampio_config"])
    target["devices"].append(candidate["configuration"])
    tx = transactions(hass)
    token = tx.prepare(entry, "admin", target)
    other = MockConfigEntry(
        domain="ampio", data={"ampio_config": {"devices": [candidate["configuration"]]}}
    )
    other.add_to_hass(hass)
    assert discovery.status(entry)["modules"][0]["configuration"] is None
    with pytest.raises(PanelSaveError, match="Adres CAN"):
        await tx.apply(entry, "admin", token)
    apis[0].stop.assert_not_awaited()
    assert len(entry.data["ampio_config"]["devices"]) == 1
