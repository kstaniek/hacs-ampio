"""Gesture settings must preserve physical identity and strict timing bounds."""

from __future__ import annotations

import pytest
import yaml

from custom_components.ampio.panel_project import compile_project

from .test_panel_project import project_for
from .test_panel_touch import configured_panel, slot


def test_timing_edit_and_default_restore_preserve_other_resources() -> None:
    """Edit nondefault thresholds without changing IDs, state routing, or outputs."""
    source = configured_panel()
    draft = project_for(source)
    row = next(r for r in draft["modules"][0]["rows"] if r["nativeId"] == "entrance")
    row.update(longPressMs=1200, doublePressMs=650)
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source
    row.update(longPressMs=800, doublePressMs=400)
    target = yaml.safe_load(compile_project(source, draft)["yaml"])
    expected = configured_panel()
    expected["devices"][0]["touch_buttons"][0].update(
        long_press_ms=800, double_press_ms=400
    )
    assert target == expected
    row.update(longPressMs=1700, doublePressMs=750)
    report = compile_project(source, draft)
    assert report["summary"]["changed"] == 1
    assert report["summary"]["added"] == report["summary"]["removed"] == 0


def test_implicit_defaults_preserve_yaml_and_new_slots_accept_timing() -> None:
    """A no-op keeps omitted defaults omitted; new physical slots accept settings."""
    source = configured_panel()
    source["devices"][0]["touch_buttons"][0].pop("long_press_ms")
    source["devices"][0]["touch_buttons"][0].pop("double_press_ms")
    draft = project_for(source)
    row = next(r for r in draft["modules"][0]["rows"] if r["nativeId"] == "entrance")
    row.update(longPressMs=800, doublePressMs=400)
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source
    draft["modules"][0]["rows"].append(
        {**slot("touch", 15), "longPressMs": 60000, "doublePressMs": 1}
    )
    target = yaml.safe_load(compile_project(source, draft)["yaml"])
    button = target["devices"][0]["touch_buttons"][-1]
    assert button["states"] == ["binout.15"]
    assert (button["long_press_ms"], button["double_press_ms"]) == (60000, 1)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("longPressMs", 0),
        ("longPressMs", 60001),
        ("longPressMs", 1.5),
        ("longPressMs", "800"),
        ("longPressMs", True),
        ("doublePressMs", 0),
        ("doublePressMs", 5001),
        ("doublePressMs", -1),
        ("doublePressMs", "400"),
    ],
)
def test_client_cannot_bypass_timing_bounds(field: str, value: object) -> None:
    """Server validation does not trust input constraints in the dialog."""
    draft = project_for(configured_panel())
    next(r for r in draft["modules"][0]["rows"] if r["nativeId"] == "entrance")[
        field
    ] = value
    with pytest.raises(ValueError, match=field):
        compile_project(configured_panel(), draft)
