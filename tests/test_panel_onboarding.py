"""Start with a connection and no YAML, preserving ordinary import/reconfigure."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import aioampio
import pytest
import yaml
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    SOURCE_ZEROCONF,
    ConfigEntryState,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from . import test_config_flow_http
from .conftest import CONFIG
from .test_config_flow import INPUT, discovery
from .test_config_flow_http import FLOW_URL
from .test_mqtt_flow import MQTT_INPUT

config_client = test_config_flow_http.config_client

pytestmark = pytest.mark.skipif(
    not hasattr(aioampio, "MqttBus"),
    reason="Connection-only fixtures use the library MQTT transport",
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from aiohttp.test_utils import TestClient
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker


@pytest.fixture
def panel_setup(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Opt into onboarding without starting a browser/static HTTP server."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL", "1")
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    with (
        patch("custom_components.ampio.panel.async_setup_panel", new=AsyncMock()),
        patch(
            "custom_components.ampio.config_flow.importlib.util.find_spec",
            return_value=object(),
        ),
    ):
        yield


async def open_panel_flow(hass: HomeAssistant, transport: str = "mqtt") -> dict:
    """Choose connection-only onboarding using the real HA flow manager."""
    result = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "setup"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"transport": transport, "configuration_method": "panel"}
    )


@pytest.mark.usefixtures("panel_setup")
@pytest.mark.parametrize("transport", ["mqtt", "waveshare"])
async def test_connection_only_setup_and_reload(
    hass: HomeAssistant,
    apis: list,
    config_apis: list,
    aioclient_mock: AiohttpClientMocker,
    transport: str,
) -> None:
    """Validate/start a real empty library config, without YAML, scans, or commands."""
    form = await open_panel_flow(hass, transport)
    assert form["step_id"] == "connection"
    fields = {field.schema for field in form["data_schema"].schema}
    assert "config_url" not in fields
    data = dict(MQTT_INPUT if transport == "mqtt" else INPUT)
    data.pop("config_url")
    result = await hass.config_entries.flow.async_configure(form["flow_id"], data)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["ampio_config"] == {"devices": []}
    assert entry.data["configuration_source"] == "panel"
    assert entry.data["config_url"] == ""
    assert entry.data["panel_setup_id"] == form["flow_id"]
    assert result["description"] == "panel_setup"
    assert (
        result["description_placeholders"]["panel_url"]
        == f"/ampio-configuration?setup={form['flow_id']}"
    )
    assert aioclient_mock.call_count == 0
    assert (
        len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1
    )
    assert not entry.runtime_data.api.devices
    before = {
        e.id: e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }
    assert ("ampio", f"config_required_{entry.entry_id}") not in ir.async_get(
        hass
    ).issues
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert {
        e.id: e.entity_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    } == before
    for api in [*apis, *config_apis]:
        api.send.assert_not_awaited()


@pytest.mark.usefixtures("panel_setup")
async def test_no_yaml_connection_failure_creates_no_entry(
    hass: HomeAssistant,
    config_connection: AsyncMock,
    config_apis: list,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """No half-configured endpoint is saved when authentication/connectivity fails."""
    config_connection.return_value = False
    form = await open_panel_flow(hass)
    data = {k: v for k, v in MQTT_INPUT.items() if k != "config_url"}
    result = await hass.config_entries.flow.async_configure(form["flow_id"], data)
    assert result["errors"] == {"base": "cannot_connect"}
    assert not hass.config_entries.async_entries("ampio")
    assert aioclient_mock.call_count == 0
    config_apis[0].stop.assert_awaited_once()
    config_apis[0].send.assert_not_awaited()
    assert "config_url" not in {f.schema for f in result["data_schema"].schema}


@pytest.mark.usefixtures("panel_setup")
async def test_yaml_import_remains_explicit_alternative(
    hass: HomeAssistant, apis: list, aioclient_mock: AiohttpClientMocker
) -> None:
    """The experimental entry point still permits existing full YAML imports."""
    aioclient_mock.get(INPUT["config_url"], text=yaml.safe_dump(CONFIG))
    start = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_USER}
    )
    form = await hass.config_entries.flow.async_configure(
        start["flow_id"], {"transport": "waveshare", "configuration_method": "yaml"}
    )
    assert "config_url" in {f.schema for f in form["data_schema"].schema}
    result = await hass.config_entries.flow.async_configure(form["flow_id"], INPUT)
    await hass.async_block_till_done()
    assert result["result"].data["ampio_config"] == CONFIG
    assert "configuration_source" not in result["result"].data
    assert aioclient_mock.call_count == 1


@pytest.mark.usefixtures("panel_setup")
async def test_missing_dependency_stays_on_method_selection(
    hass: HomeAssistant,
) -> None:
    """Explain a missing optional local dependency before persisting a connection."""
    start = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_USER}
    )
    with (
        patch("custom_components.ampio.config_flow.supports_panel", return_value=False),
        patch(
            "custom_components.ampio.config_flow.importlib.util.find_spec",
            return_value=None,
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            start["flow_id"], {"transport": "mqtt", "configuration_method": "panel"}
        )
    assert result["step_id"] == "setup"
    assert result["errors"] == {"base": "panel_unavailable"}
    assert not hass.config_entries.async_entries("ampio")


@pytest.mark.parametrize(
    "missing_flag", ["AMPIO_EXPERIMENTAL_PANEL", "AMPIO_EXPERIMENTAL_PANEL_WRITE"]
)
async def test_onboarding_requires_both_flags(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, missing_flag: str
) -> None:
    """Released/default installs retain the original YAML setup path."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL", "1")
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    monkeypatch.delenv(missing_flag)
    monkeypatch.setattr(
        "custom_components.ampio.config_flow.supports_panel", lambda: False
    )
    form = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_USER}
    )
    assert form["step_id"] == "user"
    assert {f.schema for f in form["data_schema"].schema} == {"transport"}


@pytest.mark.usefixtures("panel_setup")
async def test_discovered_gateway_can_start_without_yaml(
    hass: HomeAssistant, apis: list
) -> None:
    """Zeroconf uses the same explicit method choice and retains gateway defaults."""
    start = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_ZEROCONF}, data=discovery()
    )
    assert start["step_id"] == "setup"
    form = await hass.config_entries.flow.async_configure(
        start["flow_id"], {"transport": "waveshare", "configuration_method": "panel"}
    )
    assert form["data_schema"]({})["host"] == "192.0.2.1"
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {k: v for k, v in INPUT.items() if k != "config_url"}
    )
    await hass.async_block_till_done()
    assert result["result"].data["ampio_config"] == {"devices": []}


@pytest.mark.usefixtures("panel_setup")
async def test_reconfigure_connection_retains_panel_configuration_without_url(
    hass: HomeAssistant,
    apis: list,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Omitting/clearing a source URL never resets configured modules to empty."""
    form = await open_panel_flow(hass)
    data = {k: v for k, v in MQTT_INPUT.items() if k != "config_url"}
    created = await hass.config_entries.flow.async_configure(form["flow_id"], data)
    await hass.async_block_till_done()
    entry = created["result"]
    # Simulate already accepted panel metadata through the ordinary update path.
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "ampio_config": deepcopy(CONFIG)}
    )
    await hass.async_block_till_done()
    before = deepcopy(entry.data["ampio_config"])
    form = await hass.config_entries.flow.async_init(
        "ampio", context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {**data, "host": "192.0.2.2"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["ampio_config"] == before
    assert entry.data["panel_setup_id"] == created["flow_id"]
    assert aioclient_mock.call_count == 0


@pytest.mark.usefixtures("panel_setup")
async def test_new_flow_serializes_no_url_and_finish_link_over_http(
    hass: HomeAssistant, config_client: TestClient, apis: list
) -> None:
    """Actual frontend endpoints serialize method selection, credentials and finish."""
    response = await config_client.post(FLOW_URL, json={"handler": "ampio"})
    start = await response.json()
    assert start["step_id"] == "setup"
    response = await config_client.post(
        f"{FLOW_URL}/{start['flow_id']}",
        json={"transport": "mqtt", "configuration_method": "panel"},
    )
    form = await response.json()
    fields = {f["name"]: f for f in form["data_schema"]}
    assert "config_url" not in fields
    assert fields["password"]["selector"]["text"]["type"] == "password"
    response = await config_client.post(
        f"{FLOW_URL}/{start['flow_id']}",
        json={k: v for k, v in MQTT_INPUT.items() if k != "config_url"},
    )
    result = await response.json()
    assert result["type"] == "create_entry"
    assert result["description"] == "panel_setup"
    assert "?setup=" in result["description_placeholders"]["panel_url"]
    assert MQTT_INPUT["password"] not in str(result)
