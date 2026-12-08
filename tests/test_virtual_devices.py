"""Virtual configuration, reviewed persistence and real HA state/CAN boundaries."""

from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock

import aioampio
import can
import pytest
from homeassistant.helpers import entity_registry as er
from pydantic import ValidationError

from custom_components.ampio.exposure import library_configuration
from custom_components.ampio.panel import location_review, panel_configuration
from custom_components.ampio.panel_project import compile_project
from custom_components.ampio.virtual_device_config import virtual_device_definitions
from custom_components.ampio.virtual_devices import (
    VirtualDeviceRuntime,
    validate_virtual_sources,
)

from .test_panel_project import project_for

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from homeassistant.core import HomeAssistant, ServiceCall

type Runtime = tuple[VirtualDeviceRuntime, aioampio.AmpioBridge]

ADDRESS = 0x11001000
FEATURE = pytest.mark.skipif(
    not hasattr(aioampio.AmpioBridge, "virtual_devices"),
    reason="Requires the experimental virtual-device library API",
)


def configuration(*, enabled: bool = True) -> dict:
    """Use a mixed virtual device bound to external HA entities."""
    return {
        "devices": [],
        "virtual_devices": [
            {
                "id": "ventilation",
                "name": "Rekuperator",
                "can_id": ADDRESS,
                "enabled": enabled,
                "refresh_seconds": 60,
                "channels": [
                    {
                        "id": "temp",
                        "name": "Nawiew",
                        "kind": "temperature",
                        "number": 1,
                        "entity_id": "sensor.supply",
                    },
                    {
                        "id": "motion",
                        "name": "Ruch",
                        "kind": "binary_sensor",
                        "number": 1,
                        "entity_id": "binary_sensor.motion",
                    },
                    {
                        "id": "lamp",
                        "name": "Lampa",
                        "kind": "light",
                        "number": 1,
                        "entity_id": "light.external",
                        "control": True,
                    },
                    {
                        "id": "fan",
                        "name": "Wentylator",
                        "kind": "switch",
                        "number": 2,
                        "entity_id": "switch.fan",
                        "control": False,
                    },
                ],
            }
        ],
    }


def test_virtual_definitions_are_separate_from_library_configuration() -> None:
    """Virtual definitions are separate from library configuration."""
    cfg = configuration()
    assert library_configuration(cfg) == {"devices": []}
    assert "virtual_devices" in cfg
    projected = panel_configuration(cfg)
    assert (
        projected["virtual_devices"][0]["channels"][0]["entity_id"] == "sensor.supply"
    )


def test_empty_disabled_draft_is_valid_but_enabling_needs_sources() -> None:
    """Empty disabled draft is valid but enabling needs sources."""
    cfg = configuration(enabled=False)
    cfg["virtual_devices"][0]["channels"] = []
    assert not virtual_device_definitions(cfg)[0].enabled
    cfg["virtual_devices"][0]["enabled"] = True
    with pytest.raises(ValidationError):
        virtual_device_definitions(cfg)


@pytest.mark.parametrize(
    "mutation",
    [
        "duplicate_address",
        "duplicate_slot",
        "gap",
        "source_domain",
        "nan_interval",
        "physical_collision",
    ],
)
def test_invalid_or_ambiguous_mappings_are_rejected(mutation: str) -> None:
    """Invalid or ambiguous mappings are rejected."""
    cfg = configuration()
    device = cfg["virtual_devices"][0]
    if mutation == "duplicate_address":
        cfg["virtual_devices"].append({**deepcopy(device), "id": "other"})
    elif mutation == "duplicate_slot":
        device["channels"][3]["number"] = 1
    elif mutation == "gap":
        device["channels"][0]["number"] = 2
    elif mutation == "source_domain":
        device["channels"][0]["entity_id"] = "light.external"
    elif mutation == "nan_interval":
        device["refresh_seconds"] = float("nan")
    elif mutation == "physical_collision":
        cfg["devices"] = [{"can_id": ADDRESS, "name": "Physical", "model": 4}]
    with pytest.raises(ValueError, match=r".+"):
        virtual_device_definitions(cfg)


def test_project_roundtrip_retains_definitions_and_reviews_channels_separately() -> (
    None
):
    """Project roundtrip retains definitions and reviews channels separately."""
    cfg = configuration(enabled=False)
    draft = project_for(panel_configuration(cfg))
    draft["virtualDevices"] = panel_configuration(cfg)["virtual_devices"]
    result = compile_project(cfg, draft)
    assert not result["changes"]
    draft["virtualDevices"][0]["channels"][0]["name"] = "Temperatura nawiewu"
    result = compile_project(cfg, draft)
    changes = [c for c in result["changes"] if c["kind"] == "virtual_channels"]
    assert len(changes) == 1
    assert changes[0]["fields"] == [
        {"field": "name", "before": "Nawiew", "after": "Temperatura nawiewu"}
    ]
    assert changes[0]["can_id"] == ADDRESS


def test_legacy_browser_draft_omission_preserves_virtual_devices() -> None:
    """Legacy browser draft omission preserves virtual devices."""
    cfg = configuration(enabled=False)
    draft = project_for(panel_configuration(cfg))
    draft["virtualDevices"] = panel_configuration(cfg)["virtual_devices"]
    draft.pop("virtualDevices")
    assert not compile_project(cfg, draft)["changes"]


def test_ampio_entities_cannot_feed_back_into_virtual_channels(
    hass: HomeAssistant,
) -> None:
    """Ampio entities cannot feed back into virtual channels."""
    row = er.async_get(hass).async_get_or_create("sensor", "ampio", "real-temperature")
    cfg = configuration()
    cfg["virtual_devices"][0]["channels"][0]["entity_id"] = row.entity_id
    with pytest.raises(ValueError, match="pętli"):
        validate_virtual_sources(hass, cfg)


def test_activation_requires_the_virtual_device_library_api(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject activation during review instead of saving an unusable configuration."""
    monkeypatch.setattr(aioampio, "AmpioBridge", object)
    with pytest.raises(ValueError, match=r"aioampio 2\.12\.0"):
        validate_virtual_sources(hass, configuration())
    validate_virtual_sources(hass, configuration(enabled=False))


async def test_import_and_restore_review_also_reject_source_loops(
    hass: HomeAssistant,
) -> None:
    """All preview routes validate external sources before creating a save token."""
    from pytest_homeassistant.common import MockConfigEntry  # noqa: PLC0415

    row = er.async_get(hass).async_get_or_create("sensor", "ampio", "loop-source")
    target = configuration()
    target["virtual_devices"][0]["channels"][0]["entity_id"] = row.entity_id
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": {"devices": []}})
    with pytest.raises(ValueError, match="pętli"):
        await location_review(hass, entry, {"devices": []}, target)


@pytest.fixture
async def runtime(hass: HomeAssistant) -> AsyncGenerator[Runtime]:
    """Use real HA state handling with the final CAN send mocked."""
    if not hasattr(aioampio.AmpioBridge, "virtual_devices"):
        pytest.skip("Requires virtual-device API")
    hass.states.async_set(
        "sensor.supply",
        "22.6",
        {"unit_of_measurement": "°C", "device_class": "temperature"},
    )
    hass.states.async_set("binary_sensor.motion", "on")
    hass.states.async_set("light.external", "off")
    hass.states.async_set("switch.fan", "on")
    api = aioampio.AmpioBridge(
        {"devices": []}, interface="virtual", channel="ha-virtual-devices-test"
    )
    await api.initialize()
    api._connection_state = type(api.connection_state).CONNECTED
    api.send = AsyncMock()
    bridge = SimpleNamespace(
        hass=hass, api=api, ampio_config=configuration(), logger=Mock()
    )
    manager = VirtualDeviceRuntime(bridge)
    await manager.start()
    try:
        yield manager, api
    finally:
        await manager.stop()
        await api.stop()


@FEATURE
async def test_real_states_generate_native_temperature_and_binary_frames(
    runtime: Runtime,
) -> None:
    """Real states generate native temperature and binary frames."""
    manager, api = runtime
    api.send.assert_not_awaited()  # Defining mappings is silent.
    await manager.publish(force=True)
    assert [c.args for c in api.send.await_args_list] == [
        (ADDRESS, bytes.fromhex("fe0f010000020000")),
        (ADDRESS, bytes.fromhex("fe06ca04")),
    ]
    assert not manager.status["ventilation"]["error"]
    api.send.reset_mock()
    await manager.publish()
    api.send.assert_not_awaited()


@FEATURE
async def test_unknown_sources_never_publish_false_or_zero(
    runtime: Runtime, hass: HomeAssistant
) -> None:
    """Unknown sources never publish false or zero."""
    manager, api = runtime
    hass.states.async_set(
        "sensor.supply",
        "unavailable",
        {"unit_of_measurement": "°C", "device_class": "temperature"},
    )
    hass.states.async_set("switch.fan", "unknown")
    await manager.publish(force=True)
    api.send.assert_not_awaited()
    assert "niedostępna" in manager.status["ventilation"]["error"]


@FEATURE
@pytest.mark.parametrize(("value", "unit"), [(72.68, "°F"), (295.75, "K")])
async def test_temperature_units_are_converted_before_can_encoding(
    runtime: Runtime, hass: HomeAssistant, value: float, unit: str
) -> None:
    """Temperature units are converted before can encoding."""
    manager, api = runtime
    hass.states.async_set(
        "sensor.supply",
        str(value),
        {"unit_of_measurement": unit, "device_class": "temperature"},
    )
    await manager.publish(force=True)
    assert api.send.await_args_list[-1].args == (ADDRESS, bytes.fromhex("fe06ca04"))


@FEATURE
async def test_legacy_control_flags_never_accept_commands_but_publish_real_state(
    runtime: Runtime, hass: HomeAssistant
) -> None:
    """Old beta control flags cannot enable any HA service calls."""
    manager, api = runtime
    calls = []

    async def turned_on(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register("light", "turn_on", turned_on)
    hass.services.async_register("switch", "turn_off", turned_on)
    await manager.publish(force=True)
    api.send.reset_mock()

    def request(payload: str) -> can.Message:
        return can.Message(
            arbitration_id=1,
            is_extended_id=True,
            data=ADDRESS.to_bytes(4, "big") + bytes.fromhex(payload),
        )

    await api._on_frame(request("30f90001"))
    await api._on_frame(request("30f90100"))
    await hass.async_block_till_done()
    assert calls == []
    assert not api.virtual_devices.listening
    assert hass.states.get("light.external").state == "off"
    api.send.assert_not_awaited()  # No invented confirmation.
    hass.states.async_set("light.external", "on")
    await manager.publish()
    api.send.assert_awaited_once_with(ADDRESS, bytes.fromhex("fe0f010000030000"))


@FEATURE
async def test_disconnect_and_reconnect_publish_current_state_without_command_replay(
    runtime: Runtime, hass: HomeAssistant
) -> None:
    """Disconnect and reconnect publish current state without command replay."""
    manager, api = runtime
    api._connection_state = type(api.connection_state).DISCONNECTED
    await manager.publish(force=True)
    api.send.assert_not_awaited()
    hass.states.async_set(
        "sensor.supply",
        "19.5",
        {"unit_of_measurement": "°C", "device_class": "temperature"},
    )
    api._connection_state = type(api.connection_state).CONNECTED
    manager._reconnected(2)
    await manager.publish(force=True)
    assert api.send.await_args_list[-1].args == (ADDRESS, bytes.fromhex("fe06ab04"))
    assert not api.virtual_devices.listening


@FEATURE
async def test_unload_removes_listeners_and_owned_tasks(
    runtime: Runtime, hass: HomeAssistant
) -> None:
    """Unload removes listeners and owned tasks."""
    manager, api = runtime
    await manager.stop()
    assert not api.virtual_devices.listening
    hass.states.async_set("light.external", "on")
    await hass.async_block_till_done()
    api.send.assert_not_awaited()


@pytest.mark.parametrize(
    ("entity_id", "attributes"),
    [
        ("sensor.supply", {"device_class": "humidity", "unit_of_measurement": "%"}),
        ("sensor.supply", {"unit_of_measurement": "°C"}),
        ("input_number.supply", {"unit_of_measurement": "°C"}),
    ],
)
def test_review_rejects_temperature_sources_without_the_required_domain_and_class(
    hass: HomeAssistant, entity_id: str, attributes: dict
) -> None:
    """Typing an ID or importing YAML must not bypass the picker constraints."""
    cfg = configuration()
    cfg["virtual_devices"][0]["channels"][0]["entity_id"] = entity_id
    hass.states.async_set(entity_id, "22.6", attributes)
    with pytest.raises(ValueError, match="sensor z klasą temperatura"):
        validate_virtual_sources(hass, cfg)


@FEATURE
async def test_a_source_losing_its_temperature_class_stops_temperature_publication(
    runtime: Runtime, hass: HomeAssistant
) -> None:
    """A changed source is revalidated at runtime without inventing a value."""
    manager, api = runtime
    hass.states.async_set("sensor.supply", "22.6", {"unit_of_measurement": "°C"})
    await manager.publish(force=True)
    assert all(
        call.args[1][:2] != bytes.fromhex("fe06") for call in api.send.await_args_list
    )
    assert "sensor z klasą temperatura" in manager.status["ventilation"]["error"]
