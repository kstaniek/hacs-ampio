"""Native Ampio events survive configuration and are never replayed or collapsed."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

import can
import pytest
import voluptuous as vol
import yaml
from aioampio import AmpioBridge
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er

from custom_components.ampio.exposure import library_configuration
from custom_components.ampio.native_event_config import (
    native_event_definitions,
    native_event_uid,
)
from custom_components.ampio.native_events import EVENT_RECEIVED
from custom_components.ampio.panel import panel_configuration
from custom_components.ampio.panel_files import import_configuration
from custom_components.ampio.panel_project import compile_project
from custom_components.ampio.panel_storage import manager

from .test_integration import make_entry

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry

EVENTS = [
    {
        "id": "scene",
        "name": "Evening scene",
        "number": 34,
        "receive": True,
        "send": True,
        "area": "Hall",
    },
    {
        "id": "level",
        "name": "Scene level",
        "number": 290,
        "format": "valued",
        "value": 0,
        "send": True,
    },
]
NATIVE = pytest.mark.skipif(
    not hasattr(AmpioBridge, "native_events"), reason="Requires aioampio 2.11.0"
)


async def configured(
    hass: HomeAssistant, events: list[dict] | None = None
) -> MockConfigEntry:
    """Set up real HA platforms with a cached native event list."""
    entry = make_entry()
    entry.add_to_hass(hass)
    config = deepcopy(entry.data["ampio_config"])
    config["native_events"] = deepcopy(EVENTS if events is None else events)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "ampio_config": config}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def identifier(
    hass: HomeAssistant, entry: MockConfigEntry, name: str, domain: str = "event"
) -> str:
    """Resolve identity independently of HA object ID suggestions."""
    return er.async_get(hass).async_get_entity_id(
        domain, "ampio", native_event_uid(entry.entry_id, name, domain)
    )


async def receive(hass: HomeAssistant, api: AmpioBridge, payload: str) -> None:
    """Inject an actual decoded CAN frame without transmitting anything."""
    await api._on_frame(
        can.Message(
            arbitration_id=0x456, is_extended_id=True, data=bytes.fromhex(payload)
        )
    )
    await hass.async_block_till_done()


@NATIVE
async def test_live_occurrences_named_entities_bus_and_reload(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Repeated frames fire repeatedly; reload retains only the last timestamp."""
    entry = await configured(hass)
    events = []
    remove = hass.bus.async_listen(EVENT_RECEIVED, events.append)
    classic = identifier(hass, entry, "scene")
    valued = identifier(hass, entry, "level")
    assert hass.states.get(classic).attributes["event_type"] is None
    registry = er.async_get(hass)
    assert (
        ar.async_get(hass).async_get_area(registry.async_get(classic).area_id).name
        == "Hall"
    )
    await receive(hass, apis[0], "fe2b2200")
    first = hass.states.get(classic)
    await receive(hass, apis[0], "fe2b2200")
    assert len(events) == 2
    assert hass.states.get(classic).state != first.state
    assert hass.states.get(classic).attributes["sequence"] == 2
    assert events[0].data["value"] is None
    assert events[0].data["source_can_id"] == 0x456
    assert events[0].data["entry_id"] == entry.entry_id
    await receive(hass, apis[0], "fe8b220100")
    assert hass.states.get(valued).attributes["value"] == 0
    await receive(hass, apis[0], "fe2b2201ff")
    assert hass.states.get(valued).attributes["value"] == 255
    await receive(hass, apis[0], "fe2bffff")
    assert len(events) == 5  # Unknown numbers still reach the bus.
    old_api = apis[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert not old_api.native_events.listening
    assert len(events) == 5
    assert identifier(hass, entry, "scene") == classic
    assert hass.states.get(classic).attributes["sequence"] == 2
    await receive(hass, apis[-1], "fe2b2200")
    assert len(events) == 6
    apis[-1].send.assert_not_awaited()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not apis[-1].native_events.listening
    remove()


@NATIVE
async def test_actions_and_buttons_send_only_on_request(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Both action and named buttons send one frame without a synthetic receipt."""
    entry = await configured(hass)
    observed = []
    remove = hass.bus.async_listen(EVENT_RECEIVED, observed.append)
    apis[0].send.assert_not_awaited()
    await hass.services.async_call(
        "ampio", "send_event", {"event_number": 65535}, blocking=True
    )
    await hass.services.async_call(
        "ampio",
        "send_event",
        {
            "entry_id": entry.entry_id,
            "event_number": 0,
            "value": 255,
            "source_can_id": 0x123,
        },
        blocking=True,
    )
    for key in ("scene", "level"):
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": identifier(hass, entry, key, "button")},
            blocking=True,
        )
    assert [call.args for call in apis[0].send.await_args_list] == [
        (0x0F000000, bytes.fromhex("fe2bffff")),
        (0x123, bytes.fromhex("fe2b0000ff")),
        (0x0F000000, bytes.fromhex("fe2b2200")),
        (0x0F000000, bytes.fromhex("fe2b220100")),
    ]
    assert not observed
    apis[0].send.side_effect = OSError("offline")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "ampio", "send_event", {"event_number": 34}, blocking=True
        )
    assert apis[0].send.await_count == 5
    remove()


@pytest.mark.parametrize(
    "data",
    [
        {"event_number": True},
        {"event_number": 1.5},
        {"event_number": -1},
        {"event_number": 65536},
        {"event_number": 1, "value": None},
        {"event_number": 1, "value": 256},
        {"event_number": 1, "value": False},
        {"event_number": 1, "source_can_id": 0x20000000},
    ],
)
async def test_invalid_action_never_reaches_transport(
    hass: HomeAssistant, apis: list[AmpioBridge], data: dict
) -> None:
    """Reject invalid values before executing any transport call."""
    await configured(hass, [])
    with pytest.raises(vol.Invalid):
        await hass.services.async_call("ampio", "send_event", data, blocking=True)
    apis[0].send.assert_not_awaited()


@NATIVE
async def test_action_connection_selection(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> None:
    """Require an explicit bridge when multiple connections are loaded."""
    first = await configured(hass, [])
    second = make_entry("Second")
    second.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        second,
        unique_id="192.0.2.2:20001",
        data={**second.data, "host": "192.0.2.2", "ampio_config": {"devices": []}},
    )
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(HomeAssistantError, match="exactly one"):
        await hass.services.async_call(
            "ampio", "send_event", {"event_number": 1}, blocking=True
        )
    await hass.services.async_call(
        "ampio",
        "send_event",
        {"entry_id": second.entry_id, "event_number": 1},
        blocking=True,
    )
    apis[0].send.assert_not_awaited()
    apis[1].send.assert_awaited_once()
    await hass.config_entries.async_unload(first.entry_id)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "ampio",
            "send_event",
            {"entry_id": first.entry_id, "event_number": 1},
            blocking=True,
        )


@pytest.mark.parametrize(
    "patch",
    [
        {"number": True},
        {"number": 65536},
        {"value": 256},
        {"value": -1},
        {"send": "true"},
        {"format": "new"},
        {"name": " "},
        {"password": "secret"},
        {"id": "bad.id"},
    ],
)
def test_invalid_metadata_is_not_stripped_before_validation(patch: dict) -> None:
    """Reject invalid HA metadata before removing it from the library config."""
    with pytest.raises(ValueError, match="validation error"):
        library_configuration(
            {"devices": [], "native_events": [{**EVENTS[0], **patch}]}
        )


def test_compile_import_and_older_draft_preserve_events() -> None:
    """Preserve older draft omissions and retain native events in YAML backups."""
    source = {"devices": [], "native_events": deepcopy(EVENTS)}
    assert library_configuration(source) == {"devices": []}
    report = compile_project(source, {"version": 1, "modules": []})
    assert yaml.safe_load(report["yaml"]) == source
    assert not report["changes"]
    projected = panel_configuration(source)
    edited = projected["native_events"]
    edited[0]["name"] = "New scene"
    report = compile_project(
        source, {"version": 1, "modules": [], "nativeEvents": edited}
    )
    assert report["summary"]["changed"] == 1
    target, preview = import_configuration(report["yaml"], source)
    assert target["native_events"][0]["name"] == "New scene"
    assert all(c["kind"] == "native_events" for c in preview["changes"])
    with pytest.raises(ValueError, match="Powielony"):
        native_event_definitions({"native_events": [EVENTS[0], EVENTS[0]]})


@NATIVE
async def test_reviewed_exposure_areas_restore_and_cleanup(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reviewed edits retain IDs and user disables while updating native areas."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await configured(hass, [])
    tx = manager(hass)
    target = deepcopy(entry.data["ampio_config"])
    target["native_events"] = deepcopy(EVENTS)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    receiver = identifier(hass, entry, "scene")
    sender = identifier(hass, entry, "scene", "button")
    original_id = er.async_get(hass).async_get(receiver).id
    assert hass.states.get(receiver)
    assert hass.states.get(sender)
    ar.async_get(hass).async_create("Kitchen")
    second = deepcopy(target)
    second["native_events"][0].update(receive=False, send=False, area="Kitchen")
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", second))
    registry = er.async_get(hass)
    assert (
        registry.async_get(receiver).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    )
    assert (
        registry.async_get(sender).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    )
    assert (
        ar.async_get(hass).async_get_area(registry.async_get(receiver).area_id).name
        == "Kitchen"
    )
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert registry.async_get(receiver).id == original_id
    assert registry.async_get(receiver).disabled_by is None
    # A user disable must survive subsequent exposure changes.
    registry.async_update_entity(sender, disabled_by=er.RegistryEntryDisabler.USER)
    await hass.async_block_till_done()
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", second))
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert registry.async_get(sender).disabled_by is er.RegistryEntryDisabler.USER
    assert not any(api.send.await_count for api in apis)


@NATIVE
async def test_restoring_pre_addition_snapshot_removes_only_new_entities(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Undo a reviewed addition without leaving its event/button registry rows."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await configured(hass, [])
    tx = manager(hass)
    target = deepcopy(entry.data["ampio_config"])
    target["native_events"] = deepcopy(EVENTS)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    receiver = identifier(hass, entry, "scene")
    sender = identifier(hass, entry, "scene", "button")
    assert receiver
    assert sender
    backup, record = await tx.restore_target(entry)
    await tx.apply(
        entry,
        "admin",
        tx.prepare(entry, "admin", backup, cleanup=record, operation="restore"),
    )
    assert identifier(hass, entry, "scene") is None
    assert identifier(hass, entry, "scene", "button") is None
    assert hass.states.get(receiver) is None
    assert hass.states.get(sender) is None
    assert not any(api.send.await_count for api in apis)
