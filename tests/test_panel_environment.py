"""Exercise researched module seeds, browser compilation, and HA feedback."""

from __future__ import annotations

import json
import shutil
import subprocess
from copy import deepcopy
from typing import TYPE_CHECKING

import can
import pytest
import yaml
from aioampio.models.config import DeviceType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel_discovery import module_seed
from custom_components.ampio.panel_environment import telemetry_slots
from custom_components.ampio.panel_inputs import input_binding
from custom_components.ampio.panel_project import compile_project

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

pytestmark = pytest.mark.skipif(
    not hasattr(DeviceType, "MRDN5"), reason="Requires aioampio 2.10.0 models"
)


def source() -> dict:
    """Use the two requested CAN/PCB identities without any existing resources."""
    return {
        "devices": [
            {"can_id": 0x1AE1, "model": 38, "pcb": 2, "name": "Zasilacz"},
            {"can_id": 0x22E1, "model": 34, "pcb": 1, "name": "Stacja pogodowa"},
        ]
    }


def browser_project(configuration: dict) -> dict:
    """Compile exactly the same draft rows as the actual frontend model."""
    script = (
        'import {buildProject} from "./custom_components/ampio/frontend/model.mjs";'
        'let input="";for await (const chunk of process.stdin) input+=chunk;'
        "console.log(JSON.stringify(buildProject(JSON.parse(input))));"
    )
    executable = shutil.which("node")
    assert executable is not None
    result = subprocess.run(  # noqa: S603 - Fixed local JS; JSON is passed on stdin.
        [executable, "--input-type=module", "-e", script],
        input=json.dumps(configuration),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_discovery_seeds_and_profile_bounds() -> None:
    """Use exact boards without treating the diagnostic OUT_BIN as a switch."""
    for device in source()["devices"]:
        seed, limits, notes = module_seed(
            {
                "factory_id": device["can_id"],
                "effective_address": device["can_id"],
                "software": 11503 if device["model"] == 38 else 2,
                "protocol": 23 if device["model"] == 38 else 10,
                "counts": {
                    "binary_inputs": 7 if device["model"] == 38 else 0,
                    "binary_outputs": 1,
                    "flags": 32,
                },
                **device,
            }
        )
        assert seed is not None
        assert len(seed["sensors"]) == (7 if device["model"] == 38 else 3)
        assert len(seed.get("binary_sensors", [])) == (
            9 if device["model"] == 38 else 1
        )
        assert "outputs" not in limits
        assert not seed.get("switches")
        assert not seed.get("lights")
        assert notes
        assert not telemetry_slots({**device, "pcb": 99})


def test_browser_roundtrip_new_slots_and_preserved_scaling() -> None:
    """Keep absent slots available and retain explicit exclusions and identities."""
    configuration = source()
    draft = browser_project(configuration)
    assert [len(m["rows"]) for m in draft["modules"]] == [16, 4]
    assert all(not row["enabled"] for m in draft["modules"] for row in m["rows"])
    assert (
        yaml.safe_load(compile_project(configuration, draft)["yaml"]) == configuration
    )
    for module in draft["modules"]:
        for row in module["rows"]:
            row["enabled"] = True
    applied = yaml.safe_load(compile_project(configuration, draft)["yaml"])
    assert [r["multiplier"] for r in applied["devices"][0]["sensors"]] == [0.1] * 7
    assert applied["devices"][1]["sensors"][2]["device_class"] == "wind_speed"
    reopened = browser_project(applied)
    assert yaml.safe_load(compile_project(applied, reopened)["yaml"]) == applied
    row = reopened["modules"][0]["rows"][0]
    identity = row["nativeId"]
    row["enabled"] = False
    excluded = yaml.safe_load(compile_project(applied, reopened)["yaml"])
    assert excluded["devices"][0]["sensors"][0]["ha_enabled"] is False
    row = browser_project(excluded)["modules"][0]["rows"][0]
    assert row["nativeId"] == identity
    assert row["enabled"] is False


def test_custom_bindings_cannot_be_reinterpreted_as_profile_or_buttons() -> None:
    """Protect manual scales, input meanings, and server-owned channel metadata."""
    configuration = source()
    configuration["devices"][0]["sensors"] = [
        {"id": "raw1", "name": "Raw", "states": ["s16b.1"]}
    ]
    draft = browser_project(configuration)
    assert not any(
        r["key"] == "telemetry/voltage-1" for r in draft["modules"][0]["rows"]
    )
    assert (
        yaml.safe_load(compile_project(configuration, draft)["yaml"]) == configuration
    )
    forged = deepcopy(draft)
    forged["modules"][0]["rows"].append(
        {
            "key": "telemetry/voltage-1",
            "name": "Bad",
            "area": "",
            "enabled": True,
            "role": "sensor",
            "sourceKind": "sensors",
        }
    )
    with pytest.raises(ValueError, match="używany"):
        compile_project(configuration, forged)
    draft = browser_project(source())
    draft["modules"][0]["rows"][7].update(enabled=True, role="switch")
    with pytest.raises(ValueError, match="odczytu"):
        compile_project(source(), draft)
    assert input_binding(38, "binary_sensors", {"states": ["binout.1"]}) is None


async def test_real_frames_have_units_statistics_and_diagnostics(
    hass: HomeAssistant,
    apis: list,
) -> None:
    """Replay passive frames into actual HA entities without physical writes."""
    configuration = source()
    draft = browser_project(configuration)
    for module in draft["modules"]:
        for row in module["rows"]:
            row["enabled"] = True
    configuration = yaml.safe_load(compile_project(configuration, draft)["yaml"])
    entry = MockConfigEntry(
        domain="ampio",
        version=2,
        data={
            "host": "192.0.2.1",
            "port": 20001,
            "ampio_config": configuration,
            "config_url": "https://example.invalid/config.yaml",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for address, payload in [
        (0x1AE1, "fe44720070007200"),
        (0x1AE1, "fe45710072007500"),
        (0x1AE1, "fe46750000000000"),
        (0x1AE1, "fe0f000000000000"),
        (0x22E1, "fe210b2810271027"),
        (0x22E1, "fe2600000000"),
    ]:
        await apis[0]._frame_processor.process(
            can.Message(
                arbitration_id=address, is_extended_id=True, data=bytes.fromhex(payload)
            )
        )
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    volt_id = registry.async_get_entity_id("sensor", "ampio", "00001ae1_voltage1")
    state = hass.states.get(volt_id)
    assert state.state == "11.4"
    assert state.attributes["unit_of_measurement"] == "V"
    assert state.attributes["state_class"] == "measurement"
    for number in range(1, 8):
        entity_id = registry.async_get_entity_id(
            "sensor", "ampio", f"00001ae1_voltage{number}"
        )
        assert registry.async_get(entity_id).entity_category is None
        assert (
            registry.async_get(entity_id).options["sensor"][
                "suggested_display_precision"
            ]
            == 1
        )
    wind_id = registry.async_get_entity_id("sensor", "ampio", "000022e1_wind3")
    assert hass.states.get(wind_id).attributes["unit_of_measurement"] == "km/h"
    status_id = registry.async_get_entity_id(
        "binary_sensor", "ampio", "00001ae1_power_status9"
    )
    assert hass.states.get(status_id).state == "off"
    for number in range(1, 10):
        entity_id = registry.async_get_entity_id(
            "binary_sensor", "ampio", f"00001ae1_power_status{number}"
        )
        assert registry.async_get(entity_id).entity_category is None
    rdn_diagnostics = {
        item.unique_id
        for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        if item.unique_id.startswith("00001ae1_") and item.entity_category is not None
    }
    assert rdn_diagnostics == {
        "00001ae1_rx_total",
        "00001ae1_tx_total",
        "00001ae1_last_rx_at",
    }
    rain_id = registry.async_get_entity_id("binary_sensor", "ampio", "000022e1_rain1")
    assert hass.states.get(rain_id).state == "off"
    await apis[0]._frame_processor.process(
        can.Message(
            arbitration_id=0x22E1,
            is_extended_id=True,
            data=bytes.fromhex("fe2600010000"),
        )
    )
    await hass.async_block_till_done()
    assert hass.states.get(rain_id).state == "on"
    assert hass.states.get(rain_id).attributes["device_class"] == "moisture"
    apis[0].send.assert_not_awaited()
