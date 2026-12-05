"""Configuration profiles must preserve IDs and reject ambiguous actuator bindings."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from homeassistant.components.cover import CoverEntityFeature
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel_discovery import (
    DiscoveryManager,
    connection_revision,
    module_seed,
)
from custom_components.ampio.panel_project import compile_project
from custom_components.ampio.panel_storage import manager

from .test_panel_project import project_for

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


def configuration() -> dict:
    """Use actual RGBW and mixed MROL layouts, including a garage and water valve."""
    return {
        "devices": [
            {
                "can_id": 0x111,
                "model": 12,
                "pcb": 6,
                "sw_version": 42,
                "name": "RGBW",
                "lights": [
                    {
                        "id": "light1",
                        "name": "Strip",
                        "states": [
                            "rgb.1",
                            "binout.25",
                            "binout.26",
                            "binout.27",
                            "binout.28",
                        ],
                    }
                ],
            },
            {
                "can_id": 0x112,
                "model": 3,
                "pcb": 3,
                "name": "Motors",
                "covers": [
                    {
                        "id": "cover1",
                        "name": "Blind",
                        "states": ["binout.26", "aout.7", "aout.1", "binout.25"],
                    },
                    {
                        "id": "cover4",
                        "name": "Garage",
                        "states": ["aout.4", "binout.31", "binout.32"],
                        "device_class": "garage",
                    },
                ],
                "valves": [
                    {
                        "id": "valve3",
                        "name": "Water",
                        "states": ["aout.3", "binout.29", "binout.30"],
                    }
                ],
                "binary_sensors": [
                    {"id": "input1", "name": "Input", "states": ["binout.1"]}
                ],
            },
        ]
    }


def project(source: dict) -> dict:
    """Represent imported canonical motor rows as the new editor submits them."""
    draft = project_for(source)
    for module in draft["modules"]:
        if module["key"] != "00000112":
            continue
        for row in module["rows"]:
            if row["sourceKind"] not in ("covers", "valves"):
                continue
            n = int(row["nativeId"][-1])
            row.update(
                number=n,
                role="cover" if row["sourceKind"] == "covers" else "valve",
                tilt=n == 1,
            )
    return draft


def proposal(n: int, role: str = "cover", *, tilt: bool = False) -> dict:
    """Build a proposal for a physical motor slot."""
    return {
        "key": f"motor-{n}",
        "number": n,
        "name": f"Motor {n}",
        "area": "",
        "role": role,
        "tilt": tilt,
        "enabled": True,
    }


def test_specialized_noop_keeps_feedback_order_and_all_metadata() -> None:
    """Preserve exact source order and metadata for an unchanged specialized draft."""
    source = configuration()
    before = deepcopy(source)
    result = compile_project(source, project(source))
    assert result["changes"] == []
    assert yaml.safe_load(result["yaml"]) == before == source


def test_motor_role_tilt_and_class_keep_command_suffix_and_other_bindings() -> None:
    """Change one motor mapping while preserving its command suffix and neighbors."""
    source = configuration()
    draft = project(source)
    rows = {r["nativeId"]: r for r in draft["modules"][1]["rows"]}
    rows["cover1"].update(tilt=False, deviceClass="shutter")
    rows["cover4"].update(role="valve", tilt=False)
    rows["valve3"].update(role="cover", tilt=True, deviceClass="blind")
    result = yaml.safe_load(compile_project(source, draft)["yaml"])
    motor = result["devices"][1]
    assert result["devices"][0] == source["devices"][0]
    assert motor["binary_sensors"] == source["devices"][1]["binary_sensors"]
    covers = {r["id"]: r for r in motor["covers"]}
    assert covers["cover1"]["states"] == ["aout.1", "binout.25", "binout.26"]
    assert covers["valve3"]["states"] == ["aout.3", "aout.9", "binout.29", "binout.30"]
    assert covers["valve3"]["device_class"] == "blind"
    assert motor["valves"][0]["id"] == "cover4"
    assert "device_class" not in motor["valves"][0]
    assert "platform" not in motor["valves"][0]
    assert source == configuration()


def test_new_slots_allocate_command_safe_ids_and_never_reserve_inactive_rows() -> None:
    """Allocate valid channel suffixes without changing inactive slots."""
    source = {
        "devices": [
            {
                "can_id": 0x112,
                "model": 3,
                "pcb": 2,
                "name": "New",
                "sensors": [
                    {"id": "cover2", "name": "Probe", "states": ["temperature.1"]}
                ],
            }
        ]
    }
    draft = project_for(source)
    draft["modules"][0]["rows"].extend(
        [
            proposal(2, tilt=True),
            proposal(4, "valve"),
            {**proposal(1), "enabled": False},
        ]
    )
    result = yaml.safe_load(compile_project(source, draft)["yaml"])["devices"][0]
    assert result["covers"][0]["id"] == "panel_cover2"
    assert result["covers"][0]["states"] == [
        "aout.2",
        "aout.8",
        "binout.27",
        "binout.28",
    ]
    assert len(result["covers"]) == len(result["valves"]) == 1
    assert result["valves"][0]["id"] == "valve4"
    assert result["sensors"] == source["devices"][0]["sensors"]


@pytest.mark.parametrize(
    "case",
    [
        "unknown_pcb",
        "out_of_range",
        "wrong_number",
        "valve_tilt",
        "custom_overlap",
        "command_overlap",
        "reported_limit",
    ],
)
def test_unsafe_motor_proposals_are_rejected(case: str) -> None:
    """Reject unsupported ranges and overlapping command/feedback ownership."""
    device = {"can_id": 0x112, "model": 3, "pcb": 2, "name": "Motor"}
    row = proposal(1)
    additions = None
    if case == "unknown_pcb":
        device["pcb"] = 99
    if case == "out_of_range":
        row = proposal(5)
    if case == "wrong_number":
        row["number"] = 3
    if case == "valve_tilt":
        row.update(role="valve", tilt=True)
    if case in ("custom_overlap", "command_overlap"):
        device["covers"] = [
            {
                "id": "odd1" if case == "command_overlap" else "odd4",
                "name": "Custom",
                "states": ["aout.2"] if case == "command_overlap" else ["aout.1"],
            }
        ]
    source = {"devices": [device]}
    draft = project_for(source)
    if case == "reported_limit":
        row = proposal(3)
        additions = [{"configuration": deepcopy(device), "limits": {"motors": 2}}]
    draft["modules"][0]["rows"].append(row)
    with pytest.raises(ValueError, match=r"Napęd|lamele"):
        compile_project(source, draft, additions)


@pytest.mark.parametrize("blocker", [None, "flag", "light_flag", "custom"])
def test_rgbw_one_light_creation_and_conflict_protection(blocker: str | None) -> None:
    """Offer only one RGBW control and keep binary flags separate."""
    device = {"can_id": 0x111, "model": 12, "pcb": 6, "name": "RGBW"}
    if blocker == "flag":
        device["switches"] = [{"id": "flag1", "name": "Flag", "states": ["flag.1"]}]
    if blocker == "light_flag":
        device["lights"] = [{"id": "light2", "name": "Shared", "states": ["flag.1"]}]
    if blocker == "custom":
        device["lights"] = [{"id": "light2", "name": "Custom", "states": ["aout.1"]}]
    source = {"devices": [device]}
    draft = project_for(source)
    draft["modules"][0]["rows"].append(
        {
            "key": "rgbw-1",
            "number": 1,
            "name": "Strip",
            "enabled": True,
            "role": "rgbw_light",
        }
    )
    if blocker in ("light_flag", "custom"):
        with pytest.raises(ValueError, match="RGBW"):
            compile_project(source, draft)
    else:
        result = yaml.safe_load(compile_project(source, draft)["yaml"])["devices"][0]
        assert len(result["lights"]) == 1
        assert result["lights"][0]["states"] == [
            "rgb.1",
            "binout.25",
            "binout.26",
            "binout.27",
            "binout.28",
        ]


@pytest.mark.parametrize(
    ("model", "pcb", "count", "limit"),
    [(3, 2, 4, 2), (3, 3, 8, 4), (12, 6, 4, 1), (12, 6, 2, 0)],
)
def test_discovery_limits_motor_pairs_and_fixed_rgbw(
    model: int, pcb: int, count: int, limit: int
) -> None:
    """Bound proposals by physical output counts from trusted discovery."""
    row = {
        "effective_address": 0x123,
        "model": model,
        "pcb": pcb,
        "software": 42,
        "name": "New",
        "counts": {"binary_outputs": count, "analog_outputs": count},
    }
    _, limits, _ = module_seed(row)
    assert limits["motors" if model == 3 else "rgbw"] == limit


@pytest.mark.parametrize("enabled", [False, True])
async def test_experimental_motor_features_apply_and_restore_keep_ids_without_sends(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
    *,
    enabled: bool,
) -> None:
    """Apply and restore tilt metadata with stable registries and zero CAN writes."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL", "1" if enabled else "0")
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    # Avoid loading the real sidebar in an entity-only test.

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
        identities = {r.id: r.entity_id for r in registry.entities.values()}
        garage = next(
            r
            for r in registry.entities.values()
            if r.domain == "cover" and r.unique_id == "00000112_cover4"
        )
        assert bool(
            hass.states.get(garage.entity_id).attributes["supported_features"]
            & CoverEntityFeature.SET_TILT_POSITION
        ) == (not enabled)
        draft = project(source)
        next(r for r in draft["modules"][1]["rows"] if r["nativeId"] == "cover4")[
            "tilt"
        ] = True
        target = yaml.safe_load(compile_project(source, draft)["yaml"])
        tx = manager(hass)
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
        await hass.async_block_till_done()
        assert (
            hass.states.get(garage.entity_id).attributes["supported_features"]
            & CoverEntityFeature.SET_TILT_POSITION
        )
        assert {r.id: r.entity_id for r in registry.entities.values()} == identities
        backup, record = await tx.restore_target(entry)
        await tx.apply(
            entry,
            "admin",
            tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
        )
        assert entry.data["ampio_config"] == source
        assert {r.id: r.entity_id for r in registry.entities.values()} == identities
        for api in apis:
            api.send.assert_not_awaited()


async def test_cached_inventory_receives_new_limits_without_scan_or_storage_write(
    hass: HomeAssistant,
) -> None:
    """Keep old trusted discovery IDs while bounding newly offered motor slots."""
    entry = MockConfigEntry(
        domain="ampio",
        data={"host": "192.0.2.1", "port": 20001, "ampio_config": {"devices": []}},
    )
    entry.add_to_hass(hass)
    scanner = DiscoveryManager(hass)
    row = {
        "can_id": 0x112,
        "factory_id": 0x112,
        "model": 3,
        "pcb": 2,
        "name": "Cached",
        "notes": [],
        "configuration": {"can_id": 0x112, "model": 3, "pcb": 2, "name": "Cached"},
        "limits": {"flags": 16},
        "counts": {"binary_outputs": 4},
        "discovery_id": "retained",
    }
    scanner.catalogues[entry.entry_id] = {
        "connection": connection_revision(entry),
        "modules": [row],
        "scanned_at": "2026-12-04T12:00:00+00:00",
    }
    before = deepcopy(scanner.catalogues)
    result = scanner.status(entry)
    assert result["modules"][0]["limits"] == {"flags": 16, "motors": 2}
    assert result["modules"][0]["discovery_id"] == "retained"
    assert scanner.catalogues == before
