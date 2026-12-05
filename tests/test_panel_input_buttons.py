"""Convert existing input definitions without changing physical bindings."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel_inputs import input_events_supported
from custom_components.ampio.panel_project import compile_project
from custom_components.ampio.panel_storage import manager

from .test_panel_project import project_for

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant

pytestmark = pytest.mark.skipif(
    not input_events_supported(), reason="Requires local aioampio input-button support"
)


def configuration() -> dict:
    """Use the user's MROL address with independent motor and input mappings."""
    return {
        "devices": [
            {
                "can_id": 0x196A,
                "model": 3,
                "pcb": 2,
                "name": "MROL",
                "covers": [
                    {
                        "id": "cover1",
                        "name": "Blind",
                        "states": ["aout.1", "aout.7", "binout.25", "binout.26"],
                    }
                ],
                "binary_sensors": [
                    {
                        "id": "input1",
                        "name": "Input 1",
                        "area": "Bath",
                        "states": ["binout.1"],
                        "device_class": "motion",
                    },
                    {"id": "input2", "name": "Input 2", "states": ["bin.2"]},
                ],
            }
        ]
    }


def test_conversion_retains_identity_and_binding_and_can_be_reversed_in_draft() -> None:
    """A mode choice changes one domain without repurposing motor output states."""
    source = configuration()
    draft = project_for(source)
    row = next(r for r in draft["modules"][0]["rows"] if r["nativeId"] == "input1")
    row["inputMode"] = "binary_sensor"
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source
    row["inputMode"] = "touch_button"
    report = compile_project(source, draft)
    target = yaml.safe_load(report["yaml"])
    device = target["devices"][0]
    assert device["touch_buttons"] == [
        {"id": "input1", "name": "Input 1", "area": "Bath", "states": ["binout.1"]}
    ]
    assert device["binary_sensors"] == source["devices"][0]["binary_sensors"][1:]
    assert device["covers"] == source["devices"][0]["covers"]
    assert report["summary"]["added"] == report["summary"]["removed"] == 1
    row["inputMode"] = "binary_sensor"
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source
    assert source == configuration()


def test_reverse_conversion_removes_gesture_fields_but_unchanged_events_keep_them() -> (
    None
):
    """Hidden custom timing survives metadata/no-op edits in the event domain."""
    source = configuration()
    old = source["devices"][0]["binary_sensors"].pop(0)
    old.pop("device_class")
    source["devices"][0]["touch_buttons"] = [
        {**old, "long_press_ms": 1200, "double_press_ms": 650}
    ]
    draft = project_for(source)
    row = next(r for r in draft["modules"][0]["rows"] if r["nativeId"] == "input1")
    row["inputMode"] = "touch_button"
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source
    row.update(inputMode="binary_sensor", deviceClass="motion")
    target = yaml.safe_load(compile_project(source, draft)["yaml"])["devices"][0]
    assert target["touch_buttons"] == []
    sensor = next(r for r in target["binary_sensors"] if r["id"] == "input1")
    assert sensor == {**old, "device_class": "motion"}


@pytest.mark.parametrize(
    "states", [["flag.1"], ["binout.25"], ["binout.1", "binout.2"], ["aout.1"]]
)
def test_invalid_or_non_input_bindings_cannot_be_forged(states: list[str]) -> None:
    """Only one bounded existing input can be selected as an event source."""
    source = configuration()
    source["devices"][0]["binary_sensors"][0]["states"] = states
    draft = project_for(source)
    row = next(
        r
        for r in [*draft["modules"][0]["rows"], *draft["modules"][0]["flags"]]
        if r["nativeId"] == "input1"
    )
    if row in draft["modules"][0]["flags"]:
        draft["modules"][0]["flags"].remove(row)
        draft["modules"][0]["rows"].append(row)
    row["inputMode"] = "touch_button"
    with pytest.raises(ValueError, match="pojedynczego wejścia"):
        compile_project(source, draft)


def test_existing_event_and_older_library_are_protected() -> None:
    """Do not create a second event owner or bypass the installed library."""
    source = configuration()
    source["devices"][0]["touch_buttons"] = [
        {"id": "other", "name": "Other", "states": ["binout.1"]}
    ]
    draft = project_for(source)
    row = next(r for r in draft["modules"][0]["rows"] if r["nativeId"] == "input1")
    row["inputMode"] = "touch_button"
    with pytest.raises(ValueError, match="istnieje już"):
        compile_project(source, draft)
    source["devices"][0].pop("touch_buttons")
    with (
        patch(
            "custom_components.ampio.panel_project.input_events_supported",
            return_value=False,
        ),
        pytest.raises(ValueError, match="aioampio"),
    ):
        compile_project(source, draft)


async def test_real_ha_event_after_conversion_and_undo_preserve_registry(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test the transaction and actual event controller without physical I/O."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL", "1")
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    source = configuration()
    entry = MockConfigEntry(
        domain="ampio",
        version=3,
        data={"host": "192.0.2.1", "port": 20001, "ampio_config": source},
    )
    entry.add_to_hass(hass)
    with patch("custom_components.ampio.panel.async_setup_panel", new=AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        registry = er.async_get(hass)
        sensor = registry.async_get_entity_id(
            "binary_sensor", "ampio", "0000196a_input1"
        )
        registry.async_update_entity(
            sensor, new_entity_id="binary_sensor.custom_input", name="Custom input"
        )
        before = {
            r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
        }
        draft = project_for(source)
        next(
            r for r in draft["modules"][0]["rows"] if r["nativeId"] == "input1"
        ).update(inputMode="touch_button", longPressMs=1400, doublePressMs=700)
        target = yaml.safe_load(compile_project(source, draft)["yaml"])
        tx = manager(hass)
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
        await hass.async_block_till_done()
        event_id = registry.async_get_entity_id("event", "ampio", "0000196a_input1")
        assert event_id
        button = next(iter(apis[-1].touch_buttons))
        assert (button.long_press_ms, button.double_press_ms) == (1400, 700)
        assert hass.states.get(event_id).attributes["event_types"] == [
            "press_start",
            "press_end",
            "long_press",
            "double_press",
        ]
        for value in (False, True, False):
            await apis[-1].state_store.set("0000196a.binout.1", {"state": value})
            await hass.async_block_till_done()
        assert hass.states.get(event_id).attributes["event_type"] == "press_end"
        assert (
            entry.data["ampio_config"]["devices"][0]["covers"]
            == source["devices"][0]["covers"]
        )
        backup, record = await tx.restore_target(entry)
        await tx.apply(
            entry,
            "admin",
            tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
        )
        assert entry.data["ampio_config"] == source
        assert {
            r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
        } == before
        for api in apis:
            await api.touch_buttons.reset()
            api.send.assert_not_awaited()
