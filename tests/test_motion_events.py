"""Optional Satel events retain binary state and avoid replayed detections."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

import pytest
import yaml
from aioampio import AmpioBridge
from aioampio.state_store import StateStore
from homeassistant.helpers import entity_registry as er

from custom_components.ampio.event_config import motion_event_id
from custom_components.ampio.exposure import library_configuration
from custom_components.ampio.panel_files import import_configuration
from custom_components.ampio.panel_storage import manager

from .test_integration import make_entry

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.common import MockConfigEntry


async def motion_entry(
    hass: HomeAssistant, *, enabled: bool = True, primary: bool = True
) -> MockConfigEntry:
    """Set up a source input independently of the companion's presentation."""
    entry = make_entry()
    source = deepcopy(entry.data["ampio_config"])
    source["devices"].append(
        {
            "can_id": 0x1ECC,
            "model": 25,
            "name": "Satel",
            "area": "Test room",
            "binary_sensors": [
                {
                    "id": "motion1",
                    "name": "Hall",
                    "states": ["bin.1"],
                    "device_class": "motion",
                    "ha_motion_event": enabled,
                    "ha_enabled": primary,
                }
            ],
        }
    )
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "ampio_config": source}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.skipif(
    not hasattr(AmpioBridge, "module_metrics"),
    reason="Requires library availability notifications",
)
@pytest.mark.parametrize("primary", [True, False])
async def test_motion_pulse_and_baseline(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    *,
    primary: bool,
) -> None:
    """First active reports and repeated active snapshots are not new events."""
    await motion_entry(hass, primary=primary)
    registry = er.async_get(hass)
    uid = motion_event_id("motion1", 0x1ECC)
    identifier = registry.async_get_entity_id("event", "ampio", uid)
    sensor_id = registry.async_get_entity_id(
        "binary_sensor", "ampio", "00001ecc_motion1"
    )
    assert identifier
    assert sensor_id
    assert (
        registry.async_get(identifier).device_id
        == registry.async_get(sensor_id).device_id
    )

    async def report(*, state: bool) -> None:
        await apis[0].state_store.set("00001ecc.bin.1", {"state": state})
        await hass.async_block_till_done()

    await report(state=True)
    assert hass.states.get(identifier).attributes["event_type"] is None
    await report(state=False)
    await report(state=True)
    event = hass.states.get(identifier)
    assert event.attributes["event_type"] == "motion_detected"
    assert event.attributes["event_sequence"] == 1
    await report(state=True)
    assert hass.states.get(identifier) == event
    await report(state=False)
    assert hass.states.get(identifier) == event
    if primary:
        assert hass.states.get(sensor_id).state == "off"
    else:
        assert hass.states.get(sensor_id) is None
    apis[0].send.assert_not_awaited()


async def test_motion_opt_in_undo_and_reenable(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reviewed addition/undo and exclusion retain the primary identity."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await motion_entry(hass, enabled=False)
    registry = er.async_get(hass)
    sensor = registry.async_get_entity_id("binary_sensor", "ampio", "00001ecc_motion1")
    original = registry.async_get(sensor)
    uid = motion_event_id("motion1", 0x1ECC)
    assert registry.async_get_entity_id("event", "ampio", uid) is None
    source = deepcopy(entry.data["ampio_config"])
    target = deepcopy(source)
    target["devices"][-1]["binary_sensors"][0]["ha_motion_event"] = True
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    identifier = registry.async_get_entity_id("event", "ampio", uid)
    assert identifier
    assert hass.states.get(identifier)
    backup, record = await tx.restore_target(entry)
    await tx.apply(
        entry,
        "admin",
        tx.prepare(entry, "admin", backup, cleanup=record, operation="restore"),
    )
    assert registry.async_get_entity_id("event", "ampio", uid) is None
    assert registry.async_get(sensor).id == original.id
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    before = registry.async_get(identifier)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", source))
    assert (
        registry.async_get(identifier).disabled_by
        is er.RegistryEntryDisabler.INTEGRATION
    )
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    assert registry.async_get(identifier).id == before.id
    assert registry.async_get(identifier).disabled_by is None


@pytest.mark.skipif(
    not hasattr(AmpioBridge, "module_metrics"),
    reason="Requires library availability notifications",
)
async def test_motion_gap_requires_fresh_baseline(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
) -> None:
    """Recovery while active never invents a rising edge from stale state."""
    entry = await motion_entry(hass)
    registry = er.async_get(hass)
    identifier = registry.async_get_entity_id(
        "event", "ampio", motion_event_id("motion1", 0x1ECC)
    )
    traffic = entry.runtime_data.traffic

    async def report(*, state: bool) -> None:
        await apis[0].state_store.set("00001ecc.bin.1", {"state": state})
        await hass.async_block_till_done()

    await report(state=False)
    traffic._available[0x1ECC] = False
    for listener in tuple(traffic._listeners[0x1ECC]):
        listener()
    await report(state=True)
    traffic._available[0x1ECC] = True
    for listener in tuple(traffic._listeners[0x1ECC]):
        listener()
    await hass.async_block_till_done()
    assert hass.states.get(identifier).attributes["event_type"] is None
    await report(state=False)
    await report(state=True)
    assert hass.states.get(identifier).attributes["event_sequence"] == 1


@pytest.mark.skipif(
    not hasattr(AmpioBridge, "module_metrics") or not hasattr(StateStore, "invalidate"),
    reason="Requires library decoded-state invalidation",
)
async def test_fresh_clear_snapshot_after_gap_is_not_deduplicated(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
) -> None:
    """The first real activation after an unchanged clear baseline must work."""
    entry = await motion_entry(hass)
    traffic = entry.runtime_data.traffic
    identifier = er.async_get(hass).async_get_entity_id(
        "event", "ampio", motion_event_id("motion1", 0x1ECC)
    )
    await apis[0].state_store.set("00001ecc.bin.1", {"state": False})
    traffic._available[0x1ECC] = False
    for listener in tuple(traffic._listeners[0x1ECC]):
        listener()
    await hass.async_block_till_done()
    # This is identical to the last pre-gap payload but establishes a fresh
    # clear baseline; it must not be discarded by the decoded-state cache.
    await apis[0].state_store.set("00001ecc.bin.1", {"state": False})
    traffic._available[0x1ECC] = True
    for listener in tuple(traffic._listeners[0x1ECC]):
        listener()
    await apis[0].state_store.set("00001ecc.bin.1", {"state": True})
    await hass.async_block_till_done()
    assert hass.states.get(identifier).attributes["event_sequence"] == 1


def test_motion_metadata_roundtrip_and_qualified_identity() -> None:
    """HA-only options survive backups and do not reach library validation."""
    source = {
        "devices": [
            {
                "can_id": 0x1ECC,
                "model": 25,
                "name": "Satel",
                "binary_sensors": [
                    {
                        "id": "motion1",
                        "name": "Hall",
                        "states": ["bin.1"],
                        "device_class": "motion",
                        "ha_motion_event": True,
                    }
                ],
            }
        ]
    }
    restored, _ = import_configuration(yaml.safe_dump(source), source)
    assert restored == source
    assert (
        "ha_motion_event"
        not in library_configuration(source)["devices"][0]["binary_sensors"][0]
    )
    assert (
        motion_event_id("00001ecc_motion1", 0x1ECC) == "00001ecc_motion_event_motion1"
    )


@pytest.mark.parametrize(
    "patch",
    [
        {"device_class": "door"},
        {"ha_motion_event": "true"},
        {"states": ["bin.1", "bin.2"]},
        {"states": ["flag.1"]},
    ],
)
def test_motion_metadata_rejects_unsupported_source(patch: dict) -> None:
    """A motion class alone never turns an arbitrary resource into an event."""
    resource = {
        "id": "motion1",
        "name": "Hall",
        "states": ["bin.1"],
        "device_class": "motion",
        "ha_motion_event": True,
        **patch,
    }
    with pytest.raises(ValueError, match="ha_motion_event"):
        library_configuration(
            {
                "devices": [
                    {
                        "can_id": 0x1ECC,
                        "model": 25,
                        "name": "Satel",
                        "binary_sensors": [resource],
                    }
                ]
            }
        )


def test_motion_identity_conflict_is_rejected() -> None:
    """A companion cannot replace an existing button event by unique ID."""
    with pytest.raises(ValueError, match="identity conflicts"):
        library_configuration(
            {
                "devices": [
                    {
                        "can_id": 0x1ECC,
                        "model": 25,
                        "name": "Satel",
                        "binary_sensors": [
                            {
                                "id": "motion1",
                                "name": "Hall",
                                "states": ["bin.1"],
                                "device_class": "motion",
                                "ha_motion_event": True,
                            }
                        ],
                        "touch_buttons": [
                            {
                                "id": "motion_event_motion1",
                                "name": "Other",
                                "states": ["binout.1"],
                            }
                        ],
                    }
                ]
            }
        )
