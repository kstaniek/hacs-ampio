"""Verify panel buzzer service behavior with real HA and native CAN encoding."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from aioampio import AmpioBridge
from homeassistant.components.siren import SirenEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from .test_panel_lights import payloads

pytestmark = pytest.mark.skipif(
    not hasattr(AmpioBridge, "panel_buzzers"),
    reason="Requires aioampio 2.6.0 panel outputs",
)


@pytest.fixture
async def buzzer_entry(
    hass: HomeAssistant, apis: list[AmpioBridge], tmp_path: Path
) -> AsyncIterator[MockConfigEntry]:
    """Set up a buzzer beside a touch input and a symbol light on one panel."""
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
                        "id": "symbol2",
                        "name": "Symbol 2",
                        "surface": "backlight",
                        "field": 2,
                    }
                ],
                "panel_buzzers": [{"id": "buzzer", "name": "Study buzzer"}],
            }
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
    try:
        yield entry
    finally:
        await apis[0].panel_buzzers.reset()


def entity(hass: HomeAssistant) -> str:
    """Find the configured buzzer by its stable resource identifier."""
    result = er.async_get(hass).async_get_entity_id("siren", "ampio", "00000123_buzzer")
    assert result is not None
    return result


async def test_buzzer_is_module_siren_without_startup_sound(
    hass: HomeAssistant, apis: list[AmpioBridge], buzzer_entry: MockConfigEntry
) -> None:
    """Expose pitch and duration without advertising unsupported volume."""
    target = entity(hass)
    state = hass.states.get(target)
    assert state.state == "unknown"
    assert state.attributes["assumed_state"] is True
    assert state.attributes["available_tones"] == list(range(1, 33))
    features = state.attributes["supported_features"]
    assert features == (
        SirenEntityFeature.TURN_ON
        | SirenEntityFeature.TURN_OFF
        | SirenEntityFeature.TONES
        | SirenEntityFeature.DURATION
    )
    assert not features & SirenEntityFeature.VOLUME_SET
    registry_entry = er.async_get(hass).async_get(target)
    assert registry_entry.device_id is not None
    module = dr.async_get(hass).async_get(registry_entry.device_id)
    assert module is not None
    assert ("ampio", "00000123") in module.identifiers
    assert len(apis[0].touch_buttons) == 1
    assert len(apis[0].panel_lights) == 1
    apis[0].send.assert_not_awaited()


async def test_default_short_beep_expires_without_host_stop(
    hass: HomeAssistant, apis: list[AmpioBridge], buzzer_entry: MockConfigEntry
) -> None:
    """Predict the end of the default beep without transmitting again."""
    target = entity(hass)
    await hass.services.async_call(
        "siren", "turn_on", {"entity_id": target}, blocking=True
    )
    assert payloads(apis[0]) == ["0c070370010614"]
    assert hass.states.get(target).state == "on"
    await asyncio.sleep(0.25)
    await hass.async_block_till_done()
    assert hass.states.get(target).state == "off"
    assert len(payloads(apis[0])) == 1


async def test_selected_tone_duration_and_native_stop(
    hass: HomeAssistant, apis: list[AmpioBridge], buzzer_entry: MockConfigEntry
) -> None:
    """Use selected pitch and native duration, then send the explicit OFF."""
    target = entity(hass)
    await hass.services.async_call(
        "siren",
        "turn_on",
        {
            "entity_id": target,
            "tone": 32,
            "duration": 1,
        },
        blocking=True,
    )
    assert payloads(apis[0]) == ["0c070370012064"]
    assert hass.states.get(target).state == "on"
    apis[0].send.reset_mock()
    await hass.services.async_call(
        "siren", "turn_off", {"entity_id": target}, blocking=True
    )
    assert payloads(apis[0]) == ["0c070370000600"]
    assert hass.states.get(target).state == "off"
    assert not apis[0].panel_buzzers._timers


@pytest.mark.parametrize(
    "data", [{"tone": 33}, {"tone": 0}, {"duration": 0}, {"duration": 656}]
)
async def test_invalid_service_values_send_nothing(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    buzzer_entry: MockConfigEntry,
    data: dict[str, int],
) -> None:
    """Reject invalid service values before sending any fragments."""
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "siren",
            "turn_on",
            {
                "entity_id": entity(hass),
                **data,
            },
            blocking=True,
        )
    apis[0].send.assert_not_awaited()


async def test_transport_failure_does_not_claim_playing(
    hass: HomeAssistant, apis: list[AmpioBridge], buzzer_entry: MockConfigEntry
) -> None:
    """Surface CAN failures and leave the prediction unknown."""
    target = entity(hass)
    apis[0].send.side_effect = [None, OSError("partial CAN transfer")]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "siren", "turn_on", {"entity_id": target}, blocking=True
        )
    assert hass.states.get(target).state == "unknown"
    assert not apis[0].panel_buzzers._timers


async def test_disconnect_forgets_prediction_without_sound(
    hass: HomeAssistant, apis: list[AmpioBridge], buzzer_entry: MockConfigEntry
) -> None:
    """Invalidate expected playback on disconnect without a new command."""
    target = entity(hass)
    await hass.services.async_call(
        "siren",
        "turn_on",
        {
            "entity_id": target,
            "duration": 2,
        },
        blocking=True,
    )
    apis[0].send.reset_mock()
    await apis[0].panel_buzzers.reset()
    await hass.async_block_till_done()
    assert hass.states.get(target).state == "unknown"
    apis[0].send.assert_not_awaited()


async def test_long_service_duration_is_bounded_and_can_be_stopped(
    hass: HomeAssistant, apis: list[AmpioBridge], buzzer_entry: MockConfigEntry
) -> None:
    """Return after initial TX and cancel host renewal when siren.turn_off runs."""
    target = entity(hass)
    await hass.services.async_call(
        "siren", "turn_on", {"entity_id": target, "duration": 10}, blocking=True
    )
    assert payloads(apis[0]) == ["0c0703700106ff"]
    assert hass.states.get(target).state == "on"
    task = apis[0].panel_buzzers._playbacks["00000123_buzzer"]
    await hass.services.async_call(
        "siren", "turn_off", {"entity_id": target}, blocking=True
    )
    assert payloads(apis[0]) == ["0c0703700106ff", "0c070370000600"]
    assert task.cancelled()
    assert hass.states.get(target).state == "off"
