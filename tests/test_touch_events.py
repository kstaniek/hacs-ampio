"""Verify physical panel events through real HA entities and library callbacks."""

import asyncio
from copy import deepcopy
from typing import Any
from unittest.mock import Mock

import pytest
from aioampio import AmpioBridge
from aioampio.controllers.events import EventType
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.trigger import (
    async_initialize_triggers,
    async_validate_trigger_config,
)
from pytest_homeassistant.common import MockConfigEntry

from .test_integration import make_entry

pytestmark = pytest.mark.skipif(
    not hasattr(AmpioBridge, "touch_buttons"), reason="Requires aioampio touch inputs"
)


@pytest.fixture
async def panel_entry(hass: HomeAssistant, apis: list[AmpioBridge]) -> MockConfigEntry:
    """Add the verified M-DOT-4 alongside the existing test module."""
    entry = make_entry()
    data = deepcopy(dict(entry.data))
    data["ampio_config"]["devices"].append(
        {
            "can_id": 0x1F3E,
            "model": 8,
            "name": "Study panel",
            "area": "Study",
            "touch_buttons": [
                {
                    "id": f"button{i}",
                    "name": f"Button {i}",
                    "states": [f"binout.{i}"],
                    "long_press_ms": 20,
                }
                for i in range(1, 5)
            ],
        }
    )
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data=data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    # The test I/O fixture mocks stop, so explicitly cancel gesture timers.
    for api in apis:
        await api.touch_buttons.reset()


def event_id(hass: HomeAssistant, number: int = 1) -> str:
    """Resolve an event entity by stable resource identity."""
    result = er.async_get(hass).async_get_entity_id(
        Platform.EVENT, "ampio", f"00001f3e_button{number}"
    )
    assert result is not None
    return result


async def report(api: AmpioBridge, *, value: bool, number: int = 1) -> None:
    """Deliver a decoded physical input state."""
    await api.state_store.set(f"00001f3e.binout.{number}", {"state": value})


async def test_panel_entities_and_baselines(
    hass: HomeAssistant, apis: list[AmpioBridge], panel_entry: MockConfigEntry
) -> None:
    """Expose four event entities on the physical panel, never the touch domain."""
    device = dr.async_get(hass).async_get_device_by_identifier(
        ("ampio", "00001f3e"), panel_entry.entry_id
    )
    assert device is not None
    assert device.model == "MDOT4"
    for number in range(1, 5):
        target = event_id(hass, number)
        assert target == f"event.study_button_{number}"
        registry_entry = er.async_get(hass).async_get(target)
        assert registry_entry.device_id == device.id
        state = hass.states.get(target)
        assert state.state == STATE_UNKNOWN
        assert state.attributes["device_class"] == "button"
        assert state.attributes["event_types"] == [
            "press_start",
            "press_end",
            "long_press",
            "double_press",
        ]
        await report(apis[0], value=False, number=number)
    await hass.async_block_till_done()
    assert all(
        hass.states.get(event_id(hass, i)).state == STATE_UNKNOWN for i in range(1, 5)
    )
    apis[0].send.assert_not_awaited()


async def test_gestures_change_ha_event_state(
    hass: HomeAssistant, apis: list[AmpioBridge], panel_entry: MockConfigEntry
) -> None:
    """Retain every action, including repeated event types and local gestures."""
    api = apis[0]
    target = event_id(hass)
    changes: list[dict[str, Any]] = []

    # Keep observations in bus order instead of scheduling worker threads.
    @callback
    def changed(event: Event) -> None:
        state = event.data.get("new_state")
        if (
            event.data["entity_id"] == target
            and state is not None
            and state.attributes.get("event_sequence")
        ):
            changes.append(dict(state.attributes))

    unsubscribe = hass.bus.async_listen("state_changed", changed)
    try:
        await report(api, value=False)
        for _ in range(2):
            await report(api, value=True)
            await report(api, value=False)
        await hass.async_block_till_done()
        assert hass.states.get(target).attributes["event_type"] == "double_press"
        assert hass.states.get(target).attributes["event_sequence"] == 5
        assert [change["event_type"] for change in changes] == [
            "press_start",
            "press_end",
            "press_start",
            "press_end",
            "double_press",
        ]
        await report(api, value=True)
        await asyncio.sleep(0.05)
        await hass.async_block_till_done()
        held = hass.states.get(target)
        assert held.attributes["event_type"] == "long_press"
        assert held.attributes["pressed"] is True
        await report(api, value=False)
        await hass.async_block_till_done()
        released = hass.states.get(target)
        assert released.attributes["event_type"] == "press_end"
        assert released.attributes["event_sequence"] == 8
        assert released.attributes["pressed"] is False
        api.send.assert_not_awaited()
    finally:
        unsubscribe()


async def test_native_button_pressed_runs_once_on_release(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
) -> None:
    """Use the released HA trigger engine, not only an event-attribute assertion."""
    target = event_id(hass)
    calls = []

    @callback
    def action(variables: dict, context: Context | None = None) -> None:
        calls.append(variables)

    config = await async_validate_trigger_config(
        hass,
        [
            {
                "platform": "button.pressed",
                "target": {"entity_id": target},
                "options": {"press_count": 1},
            }
        ],
    )
    unsub = await async_initialize_triggers(
        hass, config, action, domain="test", name="physical press", log_cb=Mock()
    )
    assert unsub
    try:
        await report(apis[0], value=False)
        await report(apis[0], value=True)
        await hass.async_block_till_done()
        assert not calls
        await report(apis[0], value=False)
        await hass.async_block_till_done()
        assert len(calls) == 1
        await report(apis[0], value=False)
        await hass.async_block_till_done()
        assert len(calls) == 1
        apis[0].send.assert_not_awaited()
    finally:
        unsub()


async def test_unload_removes_gesture_subscription(
    hass: HomeAssistant, apis: list[AmpioBridge], panel_entry: MockConfigEntry
) -> None:
    """A removed event entity cannot receive or replay new button actions."""
    api = apis[0]
    target = event_id(hass)
    await report(api, value=False)
    await report(api, value=True)
    await report(api, value=False)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(panel_entry.entry_id)
    await hass.async_block_till_done()
    unloaded = hass.states.get(target)
    assert unloaded is None or unloaded.state == STATE_UNAVAILABLE
    assert not api.touch_buttons._subscribers.get("00001f3e_button1")
    await report(api, value=True)
    await report(api, value=False)
    await hass.async_block_till_done()
    assert hass.states.get(target) == unloaded


async def test_resource_deletion_removes_event_entity(
    hass: HomeAssistant, apis: list[AmpioBridge], panel_entry: MockConfigEntry
) -> None:
    """Keep the shared device/resource deletion behavior on the event platform."""
    target = event_id(hass)
    await apis[0].touch_buttons._handle_event(
        EventType.RESOURCE_DELETED, {"id": "00001f3e_button1"}
    )
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get(target) is None
    assert hass.states.get(target) is None


async def test_renamed_event_entity_retains_registry_identity(
    hass: HomeAssistant, apis: list[AmpioBridge], panel_entry: MockConfigEntry
) -> None:
    """Allow user-selected event entity IDs to survive a config-entry reload."""
    registry = er.async_get(hass)
    original = registry.async_get(event_id(hass))
    registry.async_update_entity(
        original.entity_id, new_entity_id="event.my_panel_button"
    )
    assert await hass.config_entries.async_reload(panel_entry.entry_id)
    await hass.async_block_till_done()
    assert event_id(hass) == "event.my_panel_button"
    assert registry.async_get("event.my_panel_button").id == original.id
    assert hass.states.get("event.my_panel_button").attributes["event_type"] is None
