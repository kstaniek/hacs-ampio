"""Verify M-DOT-2/6/9 import and HA services with real library resources."""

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
from .test_mdot15 import entity, payloads

pytestmark = pytest.mark.skipif(
    not all(
        hasattr(library_config.DeviceType, name) for name in ("MDOT2", "MDOT6", "MDOT9")
    ),
    reason="Requires aioampio 2.7.0 M-DOT-2/6/9 support",
)


@pytest.fixture(
    params=[
        (33, 2, "MDOT2", "020000", 1),
        (32, 6, "MDOT6", "200000", 5),
        (11, 9, "MDOT9", "000100", 8),
    ]
)
def panel_spec(request: pytest.FixtureRequest) -> tuple[int, int, str, str, int]:
    """Independent model IDs, field counts and terminal output addresses."""
    return request.param


def configuration(model: int, field: int) -> dict:
    """Configure the last physical touch input, both RGB surfaces and buzzer."""
    return {
        "devices": [
            {
                "can_id": 0x21E1,
                "model": model,
                "name": "Test panel",
                "touch_buttons": [
                    {
                        "id": f"button{field}",
                        "name": "Button",
                        "states": [f"binout.{field}"],
                    }
                ],
                "panel_lights": [
                    {
                        "id": f"{surface}{field}",
                        "name": surface,
                        "field": field,
                        "surface": surface,
                    }
                    for surface in ("backlight", "status")
                ],
                "panel_buzzers": [{"id": "buzzer", "name": "Buzzer"}],
            }
        ]
    }


@pytest.fixture
async def panel_entry(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_spec: tuple[int, int, str, str, int],
) -> AsyncIterator[MockConfigEntry]:
    """Keep the real HA adapter and library with only gateway I/O mocked."""
    model, field, *_ = panel_spec
    entry = MockConfigEntry(
        domain="ampio",
        version=2,
        unique_id="192.0.2.1:20001",
        data={**INPUT, "ampio_config": configuration(model, field)},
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


async def test_import_each_panel_model(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    panel_spec: tuple[int, int, str, str, int],
) -> None:
    """Pass each model through the actual downloaded-YAML validation flow."""
    model, field, *_ = panel_spec
    config = configuration(model, field)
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


async def test_input_feedback_and_services(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    panel_entry: MockConfigEntry,
    panel_spec: tuple[int, int, str, str, int],
) -> None:
    """Verify owning device, terminal input/output bits and native HA commands."""
    _, field, name, mask, index = panel_spec
    api = apis[0]
    target = entity(hass, "event", f"button{field}")
    registry = er.async_get(hass).async_get(target)
    device = dr.async_get(hass).async_get(registry.device_id)
    assert device.model == name
    assert ("ampio", "000021e1") in device.identifiers
    for bits in (0, (1 << (field - 1)) | (1 << (field + 23)), 0):
        await api._frame_processor.process(
            can.Message(
                arbitration_id=0x21E1,
                is_extended_id=True,
                data=b"\xfe\x0f" + bits.to_bytes(6, "little"),
            )
        )
        await hass.async_block_till_done()
    state = hass.states.get(target)
    assert state.attributes["event_type"] == "press_end"
    assert state.attributes["event_sequence"] == 2
    assert hass.states.get(entity(hass, "light", f"status{field}")).state == "off"
    api.send.assert_not_awaited()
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
    assert payloads(api) == [
        "0c07035001ff0000" + mask,
        f"30f9ff{index:02x}",
        "0c07036001000040" + mask,
        "0c070370010664",
        "0c070370000600",
    ]
