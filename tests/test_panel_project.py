"""Configuration exports must preserve full metadata and command channel identity."""

from __future__ import annotations

from copy import deepcopy

import pytest
import yaml
from aioampio import AmpioBridge
from aioampio.models.config import Config

from custom_components.ampio.panel_project import RESOURCE_KINDS, compile_project


def source_config() -> dict:
    """Use diverse source definitions, including fields hidden by the panel."""
    if not hasattr(AmpioBridge, "panel_lights"):
        pytest.skip(
            "The full-source fixture requires library panel-light support",
            allow_module_level=True,
        )
    return {
        "floors": [
            {
                "id": "ground",
                "name": "Ground",
                "level": 0,
                "areas": [{"id": "room", "name": "Room", "icon": "mdi:sofa"}],
            }
        ],
        "outputs": [],
        "codecs": [],
        "devices": [
            {
                "can_id": 0x123,
                "model": 4,
                "pcb": 5,
                "sw_version": 1234,
                "name": "Relay",
                "area": "Room",
                "lights": [
                    {"id": "light1", "name": "One", "states": ["binout.25"]},
                    {"id": "light2", "name": "Two", "states": ["binout.26"]},
                ],
                "binary_sensors": [
                    {
                        "id": "feedback3",
                        "name": "Heat",
                        "states": ["binout.27"],
                        "device_class": "heat",
                    },
                    {"id": "input1", "name": "Input", "states": ["binout.1"]},
                ],
                "switches": [{"id": "flag31", "name": "Flag", "states": ["flag.31"]}],
                "light_groups": [
                    {
                        "id": "pair",
                        "name": "Pair",
                        "members": ["light1", "00000123_light2"],
                        "members_enabled": True,
                        "members_visible": False,
                    }
                ],
            },
            {
                "can_id": 0x124,
                "model": 44,
                "pcb": 1,
                "name": "MSENS",
                "sensors": [
                    {
                        "id": "temp1",
                        "name": "Temperature",
                        "states": "temperature.1",
                        "device_class": "temperature",
                    }
                ],
            },
            {
                "can_id": 0x125,
                "model": 22,
                "pcb": 3,
                "name": "MRT",
                "climates": [
                    {
                        "id": "climate2",
                        "name": "Heating",
                        "states": ["heating.2", "zone.2"],
                        "min_temperature": 8,
                        "max_temperature": 30,
                    }
                ],
            },
            {
                "can_id": 0x126,
                "model": 3,
                "pcb": 2,
                "name": "MROL",
                "covers": [
                    {
                        "id": "cover1",
                        "name": "Blind",
                        "states": ["aout.1", "aout.7", "binout.25", "binout.26"],
                        "device_class": "blind",
                    }
                ],
            },
            {
                "can_id": 0x127,
                "model": 8,
                "pcb": 1,
                "name": "Panel",
                "touch_buttons": [
                    {
                        "id": "button1",
                        "name": "Button",
                        "states": ["binout.1"],
                        "long_press_ms": 1200,
                        "double_press_ms": 600,
                    }
                ],
                "panel_lights": [
                    {
                        "id": "symbol1",
                        "name": "Symbol",
                        "field": 1,
                        "surface": "backlight",
                    }
                ],
                "panel_buzzers": [{"id": "buzzer", "name": "Buzzer"}],
            },
            {
                "can_id": 0x128,
                "model": 25,
                "pcb": 6,
                "name": "Satel",
                "alarm_control_panels": [
                    {
                        "id": "zone1",
                        "name": "Ground",
                        "states": [
                            f"{s}.1"
                            for s in (
                                "armed",
                                "arming",
                                "arming_10s",
                                "breached",
                                "alarm",
                            )
                        ],
                    }
                ],
                "texts": [
                    {"id": "text1", "name": "Command status", "states": ["response.1"]}
                ],
            },
        ],
    }


def project_for(source: dict) -> dict:
    """Describe editable values; server-only metadata stays solely in source."""
    modules = []
    for device in source["devices"]:
        module = {
            "key": f"{device['can_id']:08x}",
            "name": device["name"],
            "area": device.get("area", ""),
            "rows": [],
            "flags": [],
            "groups": [],
        }
        for kind in RESOURCE_KINDS:
            if kind == "light_groups":
                continue
            for resource in device.get(kind, []):
                row = {
                    "key": f"{kind}/{resource['id']}",
                    "nativeId": resource["id"],
                    "sourceKind": kind,
                    "name": resource["name"],
                    "area": resource.get("area", ""),
                    "enabled": True,
                    "role": "resource",
                    "deviceClass": resource.get("device_class", ""),
                }
                states = resource.get("states", [])
                if isinstance(states, str):
                    states = [states]
                if len(states) == 1 and states[0].startswith("flag."):
                    row.update(
                        role="switch" if kind == "switches" else "binary_sensor",
                        number=int(states[0].split(".")[1]),
                    )
                    module["flags"].append(row)
                    continue
                if (
                    device["model"] == 4
                    and kind in ("lights", "binary_sensors")
                    and len(states) == 1
                    and states[0].startswith("binout.")
                    and int(states[0].split(".")[1]) > 24
                ):
                    n = int(states[0].split(".")[1]) - 24
                    row.update(
                        key=f"output-{n}",
                        number=n,
                        role="light" if kind == "lights" else "binary_sensor",
                    )
                if device["model"] == 22 and kind == "climates":
                    row.update(
                        key="zone-2",
                        number=2,
                        role="climate",
                        min=resource.get("min_temperature", 7),
                        max=resource.get("max_temperature", 35),
                    )
                module["rows"].append(row)
        for group in device.get("light_groups", []):
            module["groups"].append(
                {
                    "key": f"group/{group['id']}",
                    "id": group["id"],
                    "name": group["name"],
                    "area": group.get("area", ""),
                    "enabled": True,
                    "members": ["output-1", "output-2"],
                }
            )
        modules.append(module)
    return {"version": 1, "modules": modules}


def test_unchanged_project_exports_identical_full_source_and_yaml_round_trip() -> None:
    """Preserve floors, firmware, gestures, qualified members, and cover maps."""
    source = source_config()
    before = deepcopy(source)
    report = compile_project(source, project_for(source))
    restored = yaml.safe_load(report["yaml"])
    assert restored == source == before
    assert report["changes"] == []
    assert report["summary"]["added"] == report["summary"]["removed"] == 0
    Config.model_validate(restored)


def test_metadata_edits_keep_hidden_settings_and_source_immutable() -> None:
    """Renaming an entity cannot erase its gesture or physical feedback setup."""
    source = source_config()
    draft = project_for(source)
    panel = draft["modules"][4]
    panel["name"] = "Panel renamed"
    panel["rows"][0]["name"] = "Touch renamed"
    draft["modules"][1]["rows"][0].update(
        name="Humidity", deviceClass="humidity", area="Room"
    )
    report = compile_project(source, draft)
    result = yaml.safe_load(report["yaml"])
    assert result["floors"] == source["floors"]
    button = result["devices"][4]["touch_buttons"][0]
    assert button["long_press_ms"] == 1200
    assert button["double_press_ms"] == 600
    assert button["states"] == ["binout.1"]
    assert result["devices"][4]["panel_lights"] == source["devices"][4]["panel_lights"]
    assert result["devices"][3] == source["devices"][3]
    assert source == source_config()
    assert report["summary"]["changed"] == 3


def test_role_change_preserves_identity_and_moves_only_the_selected_resource() -> None:
    """Verify compilation preserves identities and rejects invalid definitions."""
    source = source_config()
    draft = project_for(source)
    draft["modules"][0]["groups"][0]["enabled"] = False
    draft["modules"][0]["rows"][0]["role"] = "switch"
    result = yaml.safe_load(compile_project(source, draft)["yaml"])
    relay = result["devices"][0]
    assert [r["id"] for r in relay["lights"]] == ["light2"]
    converted = next(r for r in relay["switches"] if r["id"] == "light1")
    assert converted["states"] == ["binout.25"]
    assert converted["name"] == "One"
    assert relay["binary_sensors"] == source["devices"][0]["binary_sensors"]
    assert relay["light_groups"] == [
        {**source["devices"][0]["light_groups"][0], "ha_enabled": False}
    ]


@pytest.mark.parametrize(
    ("device_index", "kind", "identifier"),
    [
        (index, kind, resource["id"])
        for index, device in enumerate(source_config()["devices"])
        for kind in RESOURCE_KINDS
        for resource in device.get(kind, [])
    ],
)
def test_exposure_excludes_only_selected_resource_and_can_be_reversed(
    device_index: int, kind: str, identifier: str
) -> None:
    """All editor resource types use the same reversible exclusion semantics."""
    source = source_config()
    draft = project_for(source)
    module = draft["modules"][device_index]
    selected = next(
        row
        for row in [*module["rows"], *module["flags"], *module["groups"]]
        if (row.get("nativeId") or row.get("id")) == identifier
    )
    selected["enabled"] = False
    expected = deepcopy(source)
    device = expected["devices"][device_index]
    next(r for r in device[kind] if r["id"] == identifier)["ha_enabled"] = False
    if kind == "lights":
        # A disabled group retains its editable definition for a later enable.
        for group in module["groups"]:
            group["enabled"] = False
        for group in device["light_groups"]:
            group["ha_enabled"] = False
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == expected
    selected["enabled"] = True
    for group in module["groups"]:
        group["enabled"] = True
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source


def test_new_resource_ids_keep_command_channel_suffix_when_names_collide() -> None:
    """Verify compilation preserves identities and rejects invalid definitions."""
    source = source_config()
    source["devices"][0]["sensors"] = [
        {"id": "light4", "name": "Existing", "states": ["temperature.4"]},
        {"id": "flag32", "name": "Another", "states": ["temperature.5"]},
    ]
    draft = project_for(source)
    module = draft["modules"][0]
    module["rows"].append(
        {"key": "output-4", "name": "New lamp", "role": "light", "enabled": True}
    )
    module["flags"].append(
        {
            "key": "new-flag/1",
            "name": "New flag",
            "role": "switch",
            "number": 32,
            "enabled": True,
        }
    )
    result = yaml.safe_load(compile_project(source, draft)["yaml"])["devices"][0]
    light = next(r for r in result["lights"] if r["name"] == "New lamp")
    flag = next(r for r in result["switches"] if r["name"] == "New flag")
    assert light["id"] == "panel_light4"
    assert light["states"] == ["binout.28"]
    assert flag["id"] == "panel_flag32"
    assert flag["states"] == ["flag.32"]


def test_new_heating_and_alarm_zones_and_text_status_use_correct_library_types() -> (
    None
):
    """Verify compilation preserves identities and rejects invalid definitions."""
    source = source_config()
    draft = project_for(source)
    draft["modules"][2]["rows"].append(
        {
            "key": "zone-16",
            "name": "New heating",
            "enabled": True,
            "role": "climate",
            "min": 10.5,
            "max": 32,
        }
    )
    satel = draft["modules"][5]
    zone, status = satel["rows"]
    zone.update(number=1, role="alarm_control_panel")
    status["name"] = "Result"
    satel["rows"] = []
    satel["satel"] = {
        "zones": [
            zone,
            {
                "key": "new-alarm-zone/4",
                "name": "New alarm",
                "number": 4,
                "enabled": True,
            },
        ],
        "status": status,
    }
    result = yaml.safe_load(compile_project(source, draft)["yaml"])
    heating = result["devices"][2]["climates"][-1]
    assert heating["states"] == ["heating.16", "zone.16"]
    assert heating["min_temperature"] == 10.5
    alarm = result["devices"][5]
    assert alarm["alarm_control_panels"][-1]["states"] == [
        f"{p}.4" for p in ("armed", "arming", "arming_10s", "breached", "alarm")
    ]
    assert alarm["texts"][0] == {**source["devices"][5]["texts"][0], "name": "Result"}
    assert "sensors" not in alarm


def test_disabling_resources_is_explicit_and_unrepresented_sources_are_preserved() -> (
    None
):
    """Verify compilation preserves identities and rejects invalid definitions."""
    source = source_config()
    draft = project_for(source)
    draft["modules"][1]["rows"][0]["enabled"] = False
    draft["modules"][4]["rows"] = []
    result = yaml.safe_load(compile_project(source, draft)["yaml"])
    assert result["devices"][1]["sensors"] == [
        {**source["devices"][1]["sensors"][0], "ha_enabled": False}
    ]
    assert result["devices"][4] == source["devices"][4]


def test_existing_flag_aliases_round_trip_without_creating_new_duplicates() -> None:
    """Two pre-existing read-only aliases retain their distinct resource IDs."""
    source = source_config()
    source["devices"][0]["binary_sensors"].extend(
        [
            {"id": "alias_a1", "name": "Alias A", "states": ["flag.1"]},
            {"id": "alias_b1", "name": "Alias B", "states": ["flag.1"]},
        ]
    )
    assert (
        yaml.safe_load(compile_project(source, project_for(source))["yaml"]) == source
    )


@pytest.mark.parametrize(
    "fault",
    [
        "unknown_module",
        "unknown_resource",
        "duplicate_row",
        "flag_range",
        "flag_duplicate",
        "bad_class",
        "group_member",
        "source_states",
    ],
)
def test_invalid_or_tampered_projects_cannot_replace_source_bindings(
    fault: str,
) -> None:
    """Verify compilation preserves identities and rejects invalid definitions."""
    source = source_config()
    before = deepcopy(source)
    draft = project_for(source)
    module = draft["modules"][0]
    if fault == "source_states":
        module["rows"][0]["states"] = ["binout.48"]
        draft["modules"][0]["model"] = 999
        assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source
        return
    if fault == "unknown_module":
        module["key"] = "00000999"
    elif fault == "unknown_resource":
        module["rows"][0]["nativeId"] = "foreign"
    elif fault == "duplicate_row":
        module["rows"].append(deepcopy(module["rows"][0]))
    elif fault == "flag_range":
        module["flags"].append(
            {"key": "new-flag/1", "name": "Invalid", "role": "switch", "number": 33}
        )
    elif fault == "flag_duplicate":
        module["flags"].append(
            {"key": "new-flag/1", "name": "Duplicate", "role": "switch", "number": 31}
        )
    elif fault == "bad_class":
        draft["modules"][1]["rows"][0]["deviceClass"] = "motion"
    elif fault == "group_member":
        module["groups"][0]["members"] = ["binary_sensors/input1"]
    with pytest.raises(ValueError, match=r".+"):
        compile_project(source, draft)
    assert source == before
