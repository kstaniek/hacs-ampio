"""Exercise RGB panel entities through real HA services and automations."""

from pathlib import Path

import can
import pytest
from aioampio import AmpioBridge
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

pytestmark = pytest.mark.skipif(
    not hasattr(AmpioBridge, "panel_lights"),
    reason="Requires aioampio 2.6.0 panel outputs",
)


@pytest.fixture
async def panel_entry(
    hass: HomeAssistant, apis: list[AmpioBridge], tmp_path: Path
) -> MockConfigEntry:
    """Set up eight lights alongside a physical input and an ordinary lamp."""
    hass.config.config_dir = str(tmp_path)
    config = {
        "devices": [
            {
                "can_id": 0x123,
                "model": 8,
                "name": "Touch panel",
                "touch_buttons": [
                    {"id": "button2", "name": "Button 2", "states": ["binout.2"]}
                ],
                "panel_lights": [
                    {
                        "id": f"{surface}{field}",
                        "name": f"{surface} {field}",
                        "surface": surface,
                        "field": field,
                    }
                    for field in range(1, 5)
                    for surface in ("backlight", "status")
                ],
            },
            {
                "can_id": 0x124,
                "model": 17,
                "name": "Source lamp",
                "lights": [{"id": "light1", "name": "Lamp", "states": ["aout.1"]}],
            },
        ]
    }
    entry = MockConfigEntry(
        domain="ampio",
        version=2,
        unique_id="192.0.2.1:20001",
        data={
            "host": "192.0.2.1",
            "port": 20001,
            "config_url": "https://example.invalid/config.yaml",
            "ampio_config": config,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    apis[0].send.assert_not_awaited()
    return entry


def entity(hass: HomeAssistant, suffix: str) -> str:
    """Find one resource's stable HA identity."""
    result = er.async_get(hass).async_get_entity_id(
        "light", "ampio", "00000123_" + suffix
    )
    assert result is not None
    return result


def payloads(api: AmpioBridge) -> list[str]:
    """Reassemble actual sends and verify the target panel and checksum."""
    groups = []
    for call in api.send.await_args_list:
        assert call.args == (0x0F000000,)
        frame = call.kwargs["data"]
        assert frame[:5] == bytes.fromhex("0000012316")
        if frame[5] == 0:
            groups.append([])
        groups[-1].append(frame)
    commands = []
    for group in groups:
        assert [f[5] for f in group] == list(range(len(group)))
        command = b"".join(f[6:] for f in group[1:])
        assert group[0][7] == sum(command) & 255
        commands.append(command.hex())
    return commands


async def test_eight_rgb_assumed_lights_and_touch_input_coexist(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
) -> None:
    """Do not advertise RGBW, change ordinary lights, or transmit during setup."""
    for surface in ("backlight", "status"):
        for field in range(1, 5):
            state = hass.states.get(entity(hass, f"{surface}{field}"))
            assert state.state == "unknown"
            assert state.attributes["supported_color_modes"] == ["rgb"]
            assert state.attributes["assumed_state"] is True
    assert len(apis[0].touch_buttons) == 1
    assert len(apis[0].lights) == 1
    apis[0].send.assert_not_awaited()


async def test_panel_rgb_services_scale_individually_and_restore(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
) -> None:
    """HA brightness affects selected RGB only and remembers it across off/on."""
    target = entity(hass, "backlight2")
    await hass.services.async_call(
        "light",
        "turn_on",
        {
            "entity_id": target,
            "rgb_color": (255, 128, 0),
            "brightness": 128,
        },
        blocking=True,
    )
    assert payloads(apis[0]) == ["0c07035001804000020000"]
    state = hass.states.get(target)
    assert state.state == "on"
    assert state.attributes["brightness"] == 128
    assert state.attributes["rgb_color"] == (255, 128, 0)
    assert hass.states.get(entity(hass, "backlight1")).state == "unknown"
    apis[0].send.reset_mock()
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": target}, blocking=True
    )
    assert payloads(apis[0]) == ["0c07035001000000020000"]
    assert hass.states.get(target).state == "off"
    apis[0].send.reset_mock()
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": target}, blocking=True
    )
    assert payloads(apis[0]) == ["0c07035001804000020000"]


async def test_status_services_and_real_binary_feedback(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
) -> None:
    """Use output 2 power and preserve requested RGB when external power changes."""
    target = entity(hass, "status2")
    await hass.services.async_call(
        "light",
        "turn_on",
        {
            "entity_id": target,
            "rgb_color": (0, 0, 255),
            "brightness": 64,
        },
        blocking=True,
    )
    assert payloads(apis[0]) == ["30f9ff01", "0c07036001000040020000"]
    await apis[0]._frame_processor.process(
        can.Message(
            arbitration_id=0x123,
            is_extended_id=True,
            data=bytes.fromhex("fe0f000000000000"),
        )
    )
    await hass.async_block_till_done()
    state = hass.states.get(target)
    assert state.state == "off"
    # HA suppresses color/brightness attributes while off. The library keeps
    # the requested values so the next on can restore them without new input.
    resource = apis[0].panel_lights["00000123_status2"]
    assert resource.rgb_color == (0, 0, 255)
    assert resource.brightness == 64
    apis[0].send.reset_mock()
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": target}, blocking=True
    )
    assert payloads(apis[0]) == ["30f9ff01", "0c07036001000040020000"]
    assert hass.states.get(target).attributes["rgb_color"] == (0, 0, 255)


async def test_failed_rgb_submission_does_not_claim_success(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
) -> None:
    """Surface gateway errors without optimistic on state after a partial send."""
    target = entity(hass, "backlight2")
    apis[0].send.side_effect = OSError("test failure")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "light",
            "turn_on",
            {
                "entity_id": target,
                "rgb_color": (255, 0, 0),
            },
            blocking=True,
        )
    assert hass.states.get(target).state == "unknown"


async def test_real_automation_mirrors_another_lamp(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
) -> None:
    """A lamp's received on/brightness and off drive only the selected panel LED."""
    source = er.async_get(hass).async_get_entity_id("light", "ampio", "00000124_light1")
    target = entity(hass, "status2")
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "alias": "Mirror source lamp to panel indicator",
                    "triggers": [{"trigger": "state", "entity_id": source}],
                    "actions": [
                        {
                            "choose": [
                                {
                                    "conditions": [
                                        {
                                            "condition": "state",
                                            "entity_id": source,
                                            "state": "on",
                                        }
                                    ],
                                    "sequence": [
                                        {
                                            "action": "light.turn_on",
                                            "target": {"entity_id": target},
                                            "data": {
                                                "rgb_color": [0, 255, 0],
                                                "brightness": "{{ state_attr('"
                                                + source
                                                + "', 'brightness') | int(255) }}",
                                            },
                                        }
                                    ],
                                }
                            ],
                            "default": [
                                {
                                    "action": "light.turn_off",
                                    "target": {"entity_id": target},
                                }
                            ],
                        }
                    ],
                    "mode": "restart",
                }
            ]
        },
    )
    await hass.async_block_till_done()
    await apis[0].state_store.set("00000124.aout.1", {"value": 64})
    await hass.async_block_till_done()
    assert payloads(apis[0]) == ["30f9ff01", "0c07036001004000020000"]
    assert hass.states.get(target).state == "on"
    apis[0].send.reset_mock()
    await apis[0].state_store.set("00000124.aout.1", {"value": 0})
    await hass.async_block_till_done()
    assert payloads(apis[0]) == ["30f90001"]
    assert hass.states.get(target).state == "off"
