"""Exercise M-DOT-15 import, HA entities and commands without physical I/O."""

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, patch

import can
import pytest
import yaml
from aioampio import AmpioBridge
from aioampio.models import config as library_config
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from .test_config_flow import INPUT

pytestmark = pytest.mark.skipif(
    not hasattr(library_config.DeviceType, "MDOT15"),
    reason="Requires aioampio 2.7.0 M-DOT-15 support",
)


def configuration() -> dict:
    """Include the requested Salon field and the last physical field."""
    return {
        "devices": [
            {
                "can_id": 0x21E1,
                "model": 27,
                "name": "Panel Salon",
                "area": "Salon",
                "touch_buttons": [
                    {
                        "id": f"button{i}",
                        "name": f"Button {i}",
                        "states": [f"binout.{i}"],
                    }
                    for i in (10, 15)
                ],
                "panel_lights": [
                    {
                        "id": f"{surface}{i}",
                        "name": f"{surface} {i}",
                        "field": i,
                        "surface": surface,
                    }
                    for i in (10, 15)
                    for surface in ("backlight", "status")
                ],
                "panel_buzzers": [{"id": "buzzer", "name": "Buzzer"}],
            }
        ]
    }


@pytest.fixture
async def panel_entry(
    hass: HomeAssistant, apis: list[AmpioBridge]
) -> AsyncIterator[MockConfigEntry]:
    """Keep the real HA adapter and library with only gateway I/O mocked."""
    entry = MockConfigEntry(
        domain="ampio",
        version=2,
        unique_id="192.0.2.1:20001",
        data={**INPUT, "ampio_config": configuration()},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    apis[0].send.assert_not_awaited()
    try:
        yield entry
    finally:
        await apis[0].touch_buttons.reset()
        await apis[0].panel_buzzers.reset()


def entity(hass: HomeAssistant, domain: str, suffix: str) -> str:
    """Resolve stable resource IDs, independent of HA's generated names."""
    result = er.async_get(hass).async_get_entity_id(
        domain, "ampio", "000021e1_" + suffix
    )
    assert result is not None
    return result


def payloads(api: AmpioBridge) -> list[str]:
    """Reassemble actual sends and verify the Salon target and checksum."""
    groups = []
    for call in api.send.await_args_list:
        assert call.args == (0x0F000000,)
        frame = call.kwargs["data"]
        assert frame[:5] == bytes.fromhex("000021e116")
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


async def test_import_mdot15_configuration(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Pass downloaded model 27 through the actual library validation flow."""
    config = configuration()
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(config))
    with patch(
        "custom_components.ampio.async_setup_entry", new=AsyncMock(return_value=True)
    ):
        result = await hass.config_entries.flow.async_init(
            "ampio", context={"source": SOURCE_USER}, data=INPUT
        )
        await hass.async_block_till_done()
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"]["ampio_config"] == config


@pytest.mark.parametrize("field", [10, 15])
async def test_gestures_status_feedback_and_device(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
    field: int,
) -> None:
    """Keep high input bits distinct from status feedback on the owning module."""
    api = apis[0]
    target = entity(hass, "event", f"button{field}")
    registry = er.async_get(hass).async_get(target)
    device = dr.async_get(hass).async_get(registry.device_id)
    assert device.model == "MDOT15"
    assert ("ampio", "000021e1") in device.identifiers
    assert hass.states.get(target).state == "unknown"
    for mask in (0, (1 << (field - 1)) | (1 << (field + 23)), 0):
        await api._frame_processor.process(
            can.Message(
                arbitration_id=0x21E1,
                is_extended_id=True,
                data=b"\xfe\x0f" + mask.to_bytes(6, "little"),
            )
        )
        await hass.async_block_till_done()
    state = hass.states.get(target)
    assert state.attributes["event_type"] == "press_end"
    assert state.attributes["event_sequence"] == 2
    assert hass.states.get(entity(hass, "light", f"status{field}")).state == "off"
    api.send.assert_not_awaited()


@pytest.mark.parametrize(("field", "mask"), [(10, "000200"), (15, "004000")])
async def test_light_and_buzzer_services(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
    field: int,
    mask: str,
) -> None:
    """Route HA commands to a single selected field and module-wide buzzer."""
    await hass.services.async_call(
        "light",
        "turn_on",
        {
            "entity_id": entity(hass, "light", f"backlight{field}"),
            "rgb_color": [255, 0, 0],
        },
        blocking=True,
    )
    await hass.services.async_call(
        "light",
        "turn_on",
        {
            "entity_id": entity(hass, "light", f"status{field}"),
            "rgb_color": [0, 0, 255],
            "brightness": 64,
        },
        blocking=True,
    )
    await hass.services.async_call(
        "siren",
        "turn_on",
        {"entity_id": entity(hass, "siren", "buzzer"), "duration": 1},
        blocking=True,
    )
    await hass.services.async_call(
        "siren",
        "turn_off",
        {"entity_id": entity(hass, "siren", "buzzer")},
        blocking=True,
    )
    assert payloads(apis[0]) == [
        "0c07035001ff0000" + mask,
        f"30f9ff{field - 1:02x}",
        "0c07036001000040" + mask,
        "0c070370010664",
        "0c070370000600",
    ]
