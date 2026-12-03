"""Exercise transport selection, MQTT settings, and safe transport changes."""

from unittest.mock import AsyncMock, patch

import aioampio
import pytest
import yaml
from aioampio import AmpioBridge
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from .conftest import CONFIG
from .test_config_flow import INPUT, discovery
from .test_integration import setup_entry

pytestmark = pytest.mark.skipif(
    not hasattr(aioampio, "MqttBus"),
    reason="MQTT requires aioampio 2.8.0",
)

MQTT_INPUT = {
    "transport": "mqtt",
    "host": "192.0.2.1",
    "port": 1883,
    "config_url": INPUT["config_url"],
    "username": "test-user",
    "password": "test-secret",
    "mqtt_tls": False,
    "receive_topic": "hw/in",
    "send_topic": "hw/out",
}


async def mqtt_form(hass: HomeAssistant) -> dict:
    """Select MQTT through the actual two-stage manual flow."""
    result = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_USER}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"transport": "mqtt"}
    )


async def test_mqtt_setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_apis: list[AmpioBridge],
) -> None:
    """Validate the real library with the chosen backend and persist all settings."""
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    result = await mqtt_form(hass)
    defaults = result["data_schema"]({"host": "broker", "config_url": ""})
    assert defaults["port"] == 1883
    assert defaults["receive_topic"] == "hw/in"
    assert defaults["send_topic"] == "hw/out"
    assert "gateway_mac" not in defaults
    with patch(
        "custom_components.ampio.async_setup_entry", new=AsyncMock(return_value=True)
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {**MQTT_INPUT, "mqtt_tls": True, "port": 8883}
        )
        await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"]["password"] == MQTT_INPUT["password"]
    api = config_apis[-1]
    assert api._interface == "ampio_mqtt"
    assert api._channel == "hw/in"
    assert api._bus_kwargs == {
        "host": "192.0.2.1",
        "port": 8883,
        "username": "test-user",
        "password": "test-secret",
        "tls": True,
        "send_topic": "hw/out",
        "ignore_config": True,
    }
    api.send.assert_not_awaited()
    api.stop.assert_awaited_once()
    assert "mqtts / hw/in" in result["title"]
    assert "test-secret" not in result["title"]


@pytest.mark.parametrize(
    ("updates", "errors"),
    [
        ({"receive_topic": "hw/#"}, {"receive_topic": "invalid_topic"}),
        ({"send_topic": ""}, {"send_topic": "invalid_topic"}),
        ({"send_topic": "hw/+"}, {"send_topic": "invalid_topic"}),
        ({"send_topic": "hw/in"}, {"send_topic": "same_topic"}),
        ({"username": ""}, {"username": "username_required"}),
    ],
)
async def test_invalid_mqtt_settings(
    hass: HomeAssistant, updates: dict, errors: dict
) -> None:
    """Reject unsafe topic configurations before downloading or connecting."""
    result = await mqtt_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**MQTT_INPUT, **updates}
    )
    assert result["errors"] == errors
    assert not hass.config_entries.async_entries("ampio")


async def test_mqtt_validation_failure(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_connection: AsyncMock,
    config_apis: list[AmpioBridge],
) -> None:
    """Connection and subscription failures leave a recoverable form."""
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    config_connection.return_value = False
    result = await mqtt_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MQTT_INPUT
    )
    assert result["errors"] == {"base": "cannot_connect"}
    config_apis[0].stop.assert_awaited_once()
    config_apis[0].send.assert_not_awaited()


async def test_mqtt_retry_keeps_password_without_exposing_it(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_connection: AsyncMock,
) -> None:
    """Keep a submitted secret for retry without returning it in the form."""
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    config_connection.return_value = False
    result = await mqtt_form(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MQTT_INPUT
    )
    assert result["errors"] == {"base": "cannot_connect"}
    assert MQTT_INPUT["password"] not in str(result["data_schema"].schema)
    config_connection.return_value = True
    retry = {key: value for key, value in MQTT_INPUT.items() if key != "password"}
    with patch(
        "custom_components.ampio.async_setup_entry", new=AsyncMock(return_value=True)
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], retry
        )
        await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    assert result["data"]["password"] == MQTT_INPUT["password"]


@pytest.mark.parametrize("existing_transport", ["waveshare", "mqtt"])
async def test_mqtt_endpoint_deduplication(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    existing_transport: str,
) -> None:
    """A broker endpoint is distinct from a TCP gateway on the same host/port."""
    other = MockConfigEntry(
        domain="ampio",
        version=3,
        data={
            **MQTT_INPUT,
            "transport": existing_transport,
            "ampio_config": CONFIG,
        },
    )
    other.add_to_hass(hass)
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    result = await mqtt_form(hass)
    with patch(
        "custom_components.ampio.async_setup_entry", new=AsyncMock(return_value=True)
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], MQTT_INPUT
        )
        await hass.async_block_till_done()
    assert result["type"] == (
        "abort" if existing_transport == "mqtt" else "create_entry"
    )
    if existing_transport == "mqtt":
        assert result["reason"] == "already_configured"


async def test_switch_transport_preserves_entities(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Switch both ways, retaining registry IDs and clearing obsolete secrets."""
    entry = await setup_entry(hass)
    entities = er.async_get(hass)
    before = {
        item.id for item in er.async_entries_for_config_entry(entities, entry.entry_id)
    }
    devices = dr.async_get(hass)
    gateway = devices.async_get_device_by_identifier(
        ("ampio", entry.entry_id), entry.entry_id
    )
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**INPUT, "transport": "mqtt"}
    )
    assert result["type"] == "form"
    assert entry.data.get("transport", "waveshare") == "waveshare"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MQTT_INPUT
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.runtime_data.interface == "ampio_mqtt"
    assert entry.title == "CAN Bridge (mqtt / hw/in, 192.0.2.1:1883)"
    assert devices.async_get(gateway.id).manufacturer is None
    assert {
        item.id for item in er.async_entries_for_config_entry(entities, entry.entry_id)
    } == before
    result = await entry.start_reconfigure_flow(hass)
    assert "test-secret" not in str(result["data_schema"].schema)
    unchanged = {key: value for key, value in MQTT_INPUT.items() if key != "password"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], unchanged
    )
    await hass.async_block_till_done()
    assert entry.data["password"] == MQTT_INPUT["password"]
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**unchanged, "transport": "waveshare"}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert "password" not in entry.data
    assert "username" not in entry.data
    assert entry.runtime_data.interface == "waveshare"
    assert devices.async_get(gateway.id).manufacturer == "Waveshare"
    assert {
        item.id for item in er.async_entries_for_config_entry(entities, entry.entry_id)
    } == before


async def test_mqtt_reconfigure_failure_keeps_running_entry(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    aioclient_mock: AiohttpClientMocker,
    config_connection: AsyncMock,
) -> None:
    """A failed switch leaves the old transport connected and data unchanged."""
    entry = await setup_entry(hass)
    before = dict(entry.data)
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**INPUT, "transport": "mqtt"}
    )
    config_connection.return_value = False
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], MQTT_INPUT
    )
    assert result["errors"] == {"base": "cannot_connect"}
    assert dict(entry.data) == before
    apis[0].stop.assert_not_awaited()


async def test_discovery_does_not_update_mqtt_broker(hass: HomeAssistant) -> None:
    """CAN gateway discovery cannot reinterpret a broker as gateway hardware."""
    entry = MockConfigEntry(
        domain="ampio",
        version=3,
        unique_id="d4:ad:20:8c:64:a0_1883",
        data={
            **MQTT_INPUT,
            "gateway_mac": "d4:ad:20:8c:64:a0",
            "ampio_config": CONFIG,
        },
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        "ampio",
        context={"source": "zeroconf"},
        data=discovery(port=1883, properties={"mac": "d4:ad:20:8c:64:a0"}),
    )
    assert result["type"] == "form"
    assert result["step_id"] == "discovery_confirm"
    assert entry.data["transport"] == "mqtt"
