"""Keep save/import/restore reviews concise without losing meaningful changes."""

from copy import deepcopy

import pytest
import yaml

from custom_components.ampio.panel_project import configuration_report


def populated_configuration() -> dict:
    """Use two ordinary modules with editable metadata and three native resources."""
    return {
        "devices": [
            {
                "can_id": 0x123,
                "model": 4,
                "pcb": 5,
                "sw_version": 42,
                "name": "Relay",
                "area": "Room",
                "lights": [
                    {"id": "light1", "name": "Ceiling", "states": ["binout.1"]},
                    {"id": "light2", "name": "Desk", "states": ["binout.2"]},
                ],
            },
            {
                "can_id": 0x456,
                "model": 44,
                "pcb": 1,
                "name": "Climate sensor",
                "sensors": [
                    {
                        "id": "temperature1",
                        "name": "Temperature",
                        "states": ["temperature.1"],
                        "device_class": "temperature",
                    }
                ],
            },
        ]
    }


@pytest.mark.parametrize("action", ["added", "removed"])
def test_whole_module_addition_or_removal_never_counts_as_metadata_edits(
    action: str,
) -> None:
    """Report one module record plus its resources, with no phantom changed fields."""
    empty, full = {"devices": []}, populated_configuration()
    source, target = (empty, full) if action == "added" else (full, empty)
    original_source, original_target = deepcopy(source), deepcopy(target)
    report = configuration_report(source, target)
    assert report["summary"][action] == 5
    assert report["summary"]["changed"] == 0
    assert {change["action"] for change in report["changes"]} == {action}
    modules = [c for c in report["changes"] if c["kind"] == "module"]
    assert len(modules) == 2
    relay = next(c for c in modules if c["can_id"] == 0x123)
    assert {f["field"] for f in relay["fields"]} == {
        "area",
        "model",
        "pcb",
        "sw_version",
    }
    side = "after" if action == "added" else "before"
    assert {f["field"]: f[side] for f in relay["fields"]} == {
        "area": "Room",
        "model": 4,
        "pcb": 5,
        "sw_version": 42,
    }
    assert len([c for c in report["changes"] if c["kind"] != "module"]) == 3
    assert yaml.safe_load(report["yaml"]) == target == original_target
    assert source == original_source


def test_existing_module_metadata_is_grouped_without_hiding_resource_edits() -> None:
    """Group module edits while retaining changed, added, and removed entities."""
    source = populated_configuration()
    target = deepcopy(source)
    relay = target["devices"][0]
    relay.update(name="Renamed relay", area="Garden", pcb=6, sw_version=43)
    relay["lights"][0]["name"] = "Renamed ceiling"
    relay["lights"].pop(1)
    relay["switches"] = [{"id": "switch3", "name": "Socket", "states": ["binout.3"]}]
    report = configuration_report(source, target)
    assert report["summary"]["changed"] == 2  # One module and one light.
    assert report["summary"]["added"] == report["summary"]["removed"] == 1
    modules = [c for c in report["changes"] if c["kind"] == "module"]
    assert len(modules) == 1
    assert {f["field"] for f in modules[0]["fields"]} == {
        "name",
        "area",
        "pcb",
        "sw_version",
    }
    assert next(f for f in modules[0]["fields"] if f["field"] == "name") == {
        "field": "name",
        "before": "Relay",
        "after": "Renamed relay",
    }
    changes = {c["id"]: c["action"] for c in report["changes"] if "id" in c}
    assert changes == {"light1": "changed", "light2": "removed", "switch3": "added"}
