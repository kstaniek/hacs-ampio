"""Touch configuration compiles trusted physical fields without controlling them."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
import yaml
from aioampio.models import config as library_config
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio.panel_project import compile_project
from custom_components.ampio.panel_storage import manager
from custom_components.ampio.panel_touch import TOUCH_FIELD_COUNTS

from .test_panel_project import project_for

pytestmark = pytest.mark.skipif(
    not hasattr(library_config.DeviceType, "MDOT15"),
    reason="Requires the library's complete M-DOT model family",
)

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


def configured_panel() -> dict:
    """Use nonstandard resource IDs and nondefault gesture timing on field ten."""
    if not hasattr(library_config.DeviceType, "MDOT15"):
        pytest.skip("The gesture fixture requires the library's M-DOT-15 support")
    return {
        "devices": [
            {
                "can_id": 0x123,
                "model": 27,
                "name": "Panel",
                "sw_version": 42,
                "touch_buttons": [
                    {
                        "id": "entrance",
                        "name": "Touch",
                        "states": ["binout.10"],
                        "long_press_ms": 1200,
                        "double_press_ms": 650,
                    }
                ],
                "panel_lights": [
                    {
                        "id": "mark",
                        "name": "Symbol",
                        "field": 10,
                        "surface": "backlight",
                    },
                    {
                        "id": "indicator",
                        "name": "Indicator",
                        "field": 10,
                        "surface": "status",
                    },
                ],
                "panel_buzzers": [{"id": "buzzer", "name": "Buzzer"}],
                "switches": [{"id": "flag1", "name": "Night", "states": ["flag.1"]}],
            }
        ]
    }


def slot(kind: str, number: int, *, enabled: bool = True) -> dict:
    """Build a proposal for a predefined physical slot."""
    return {
        "key": f"{kind}-{number}",
        "number": number,
        "role": "touch_button"
        if kind == "touch"
        else "panel_buzzer"
        if kind == "buzzer"
        else "panel_light",
        "name": f"{kind} {number}",
        "enabled": enabled,
    }


def test_profile_counts_match_published_library() -> None:
    """Keep the frontend/server models aligned with aioampio's supported API."""
    if not hasattr(library_config, "TOUCH_PANEL_INPUT_COUNTS"):
        pytest.skip("This library predates touch panel support")
    assert {
        model.value: count
        for model, count in getattr(
            library_config, "TOUCH_PANEL_INPUT_COUNTS", {}
        ).items()
    } == TOUCH_FIELD_COUNTS


def test_imported_touch_mapping_gestures_and_ids_survive_round_trip() -> None:
    """Adding inactive proposals must not rewrite existing timing or native IDs."""
    source = configured_panel()
    draft = project_for(source)
    draft["modules"][0]["rows"].extend(
        [
            slot("touch", 15, enabled=False),
            slot("symbol", 15, enabled=False),
            slot("status", 15, enabled=False),
        ]
    )
    report = compile_project(source, draft)
    assert report["changes"] == []
    assert yaml.safe_load(report["yaml"]) == source
    draft["modules"][0]["rows"][0]["name"] = "Renamed touch"
    result = yaml.safe_load(compile_project(source, draft)["yaml"])
    touch = result["devices"][0]["touch_buttons"][0]
    assert touch == {
        **source["devices"][0]["touch_buttons"][0],
        "name": "Renamed touch",
    }
    assert result["devices"][0]["panel_lights"] == source["devices"][0]["panel_lights"]


@pytest.mark.parametrize(
    ("model", "field"), [(33, 2), (8, 4), (32, 6), (11, 9), (27, 15)]
)
def test_new_touch_symbol_status_and_buzzer_use_correct_field(
    model: int, field: int
) -> None:
    """Create each independent resource through the actual library validators."""
    source = {
        "devices": [
            {
                "can_id": 0x123,
                "model": model,
                "name": "New panel",
                "binary_sensors": [
                    {
                        "id": f"button{field}",
                        "name": "Legacy state",
                        "states": [f"binout.{field}"],
                    }
                ],
            }
        ]
    }
    draft = project_for(source)
    draft["modules"][0]["rows"].extend(
        [
            slot("touch", field),
            slot("symbol", field, enabled=model != 27),
            slot("status", field, enabled=model != 27),
            slot("buzzer", 0, enabled=model != 27),
        ]
    )
    device = yaml.safe_load(compile_project(source, draft)["yaml"])["devices"][0]
    assert device["touch_buttons"][0]["id"] == f"panel_button{field}"
    assert device["touch_buttons"][0]["states"] == [f"binout.{field}"]
    assert [(r["field"], r["surface"]) for r in device.get("panel_lights", [])] == (
        []
        if model == 27
        else [
            (field, "backlight"),
            (field, "status"),
        ]
    )
    assert len(device.get("panel_buzzers", [])) == (0 if model == 27 else 1)
    assert device["binary_sensors"] == source["devices"][0]["binary_sensors"]


@pytest.mark.parametrize("kind", ["symbol", "status", "buzzer"])
def test_mdot15_rejects_new_unverified_outputs_but_preserves_imported(
    kind: str,
) -> None:
    """Model field support must not imply a known legacy output-command profile."""
    source = configured_panel()
    draft = project_for(source)
    draft["modules"][0]["rows"].append(slot(kind, 0 if kind == "buzzer" else 15))
    # The imported buzzer already occupies the only slot; test a new one separately.
    if kind == "buzzer":
        source["devices"][0].pop("panel_buzzers")
        draft = project_for(source)
        draft["modules"][0]["rows"].append(slot(kind, 0))
    with pytest.raises(ValueError, match="Nie znamy komend"):
        compile_project(source, draft)
    draft["modules"][0]["rows"][-1]["enabled"] = False
    assert yaml.safe_load(compile_project(source, draft)["yaml"]) == source


@pytest.mark.parametrize(
    "case",
    [
        "unknown_model",
        "field_outside_model",
        "zero_field",
        "buzzer_field",
        "wrong_number",
        "wrong_role",
        "native_forgery",
        "existing_touch",
        "existing_symbol",
        "existing_status",
        "existing_buzzer",
    ],
)
def test_invalid_or_duplicate_field_proposals_are_rejected(case: str) -> None:
    """Do not let a forged project create another owner of an existing slot."""
    source = configured_panel()
    row = slot("symbol", 15)
    if case == "unknown_model":
        source = {"devices": [{"can_id": 0x123, "model": 44, "name": "MSENS"}]}
    if case == "field_outside_model":
        row = slot("touch", 16)
    if case == "zero_field":
        row = slot("symbol", 0)
    if case == "buzzer_field":
        row = slot("buzzer", 1)
    if case == "wrong_number":
        row["number"] = 1
    if case == "wrong_role":
        row["role"] = "switch"
    if case == "native_forgery":
        row["nativeId"] = "mark"
    if case.startswith("existing_"):
        kind = case.removeprefix("existing_")
        row = slot(kind, 0 if kind == "buzzer" else 10)
    draft = project_for(source)
    draft["modules"][0]["rows"].append(row)
    with pytest.raises(ValueError, match="pole panelu"):
        compile_project(source, draft)


async def test_touch_apply_reload_undo_preserves_preferences_and_emits_no_commands(
    hass: HomeAssistant, apis: list[AmpioBridge], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retain gestures and existing registry records; remove only the new event."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL", "1")
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    source = configured_panel()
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
        event = next(
            r for r in registry.entities.values() if r.unique_id == "00000123_entrance"
        )
        registry.async_update_entity(
            event.entity_id, new_entity_id="event.custom_touch", name="Custom touch"
        )
        before = {
            r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
        }
        devices = {
            r.id
            for r in dr.async_entries_for_config_entry(
                dr.async_get(hass), entry.entry_id
            )
        }
        draft = project_for(source)
        draft["modules"][0]["rows"][0]["name"] = "Renamed touch"
        draft["modules"][0]["rows"].append(slot("touch", 15))
        target = yaml.safe_load(compile_project(source, draft)["yaml"])
        tx = manager(hass)
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
        await hass.async_block_till_done()
        for key, value in before.items():
            row = next(r for r in registry.entities.values() if r.id == key)
            assert (row.entity_id, row.name, row.device_id) == value
        button = apis[-1].touch_buttons.get("00000123_entrance")
        assert (button.long_press_ms, button.double_press_ms) == (1200, 650)
        assert set(hass.states.get("event.custom_touch").attributes["event_types"]) == {
            "press_start",
            "press_end",
            "long_press",
            "double_press",
        }
        backup, record = await tx.restore_target(entry)
        await tx.apply(
            entry,
            "admin",
            tx.prepare(entry, "admin", backup, operation="restore", cleanup=record),
        )
        assert entry.data["ampio_config"] == source
        assert {
            r.id: (r.entity_id, r.name, r.device_id) for r in registry.entities.values()
        } == before
        assert {
            r.id
            for r in dr.async_entries_for_config_entry(
                dr.async_get(hass), entry.entry_id
            )
        } == devices
        for api in apis:
            api.send.assert_not_awaited()
