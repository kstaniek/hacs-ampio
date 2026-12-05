"""Verify that the opt-in panel can only read configuration metadata."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ampio import async_setup
from custom_components.ampio.panel import (
    PANEL_PATH,
    async_setup_panel,
    panel_configuration,
    source_revision,
    supported_device_classes,
    websocket_apply,
    websocket_bootstrap,
    websocket_compile,
    websocket_discovery,
    websocket_entity_ids,
    websocket_export,
    websocket_history,
    websocket_import_preview,
    websocket_locations,
    websocket_restore_preview,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant


def test_configuration_projection_excludes_secrets_and_keeps_source() -> None:
    """Arbitrary connection/PIN fields must never reach browser storage."""
    source = {
        "password": "broker-secret",
        "devices": [
            {
                "can_id": 1,
                "name": "Room",
                "model": 4,
                "pcb": 5,
                "password": "module-secret",
                "alarm_control_panels": [
                    {
                        "id": "alarm1",
                        "name": "Alarm",
                        "states": ["armed.1"],
                        "pin": "123456",
                        "password": "alarm-secret",
                    }
                ],
            }
        ],
    }
    before = deepcopy(source)
    projection = panel_configuration(source)
    assert projection["devices"][0]["alarm_control_panels"] == [
        {
            "id": "alarm1",
            "name": "Alarm",
            "states": ["armed.1"],
        }
    ]
    assert "secret" not in str(projection)
    assert source == before


@pytest.mark.parametrize("admin", [False, None])
@pytest.mark.parametrize(
    "command",
    [
        websocket_bootstrap,
        websocket_entity_ids,
        websocket_compile,
        websocket_apply,
        websocket_restore_preview,
        websocket_export,
        websocket_import_preview,
        websocket_history,
        websocket_discovery,
    ],
)
async def test_bootstrap_requires_admin(
    hass: HomeAssistant, *, admin: bool | None, command: Callable[..., None]
) -> None:
    """A regular user cannot retrieve private installation metadata."""
    connection = Mock(user=Mock(is_admin=admin) if admin is not None else None)
    with pytest.raises(Unauthorized):
        command(hass, connection, {"id": 1})
    connection.send_result.assert_not_called()


async def test_bootstrap_never_changes_entry_or_sends(hass: HomeAssistant) -> None:
    """Reading the panel is independent of bridge control, even while connected."""
    registry = ar.async_get(hass)
    lounge = registry.async_create("Lounge", icon="mdi:sofa")
    hall = registry.async_create("Hall")
    entry = MockConfigEntry(
        domain="ampio",
        data={
            "host": "192.0.2.1",
            "password": "secret",
            "ampio_config": {
                "devices": [{"can_id": 1, "model": 4, "pcb": 5, "name": "Room"}],
            },
        },
    )
    entry.add_to_hass(hass)
    api = Mock(connected=True, send=AsyncMock())
    entry.runtime_data = Mock(api=api)
    before = deepcopy(dict(entry.data))
    connection = Mock(user=Mock(is_admin=True))
    websocket_bootstrap(hass, connection, {"id": 4})
    payload = connection.send_result.call_args.args[1]
    assert payload["mode"] == "prototype"
    assert payload["entries"][0]["connected"]
    assert payload["entries"][0]["configuration_hash"]
    areas = {a["id"]: a for a in payload["areas"]}
    assert areas[lounge.id] == {"id": lounge.id, "name": "Lounge", "icon": "mdi:sofa"}
    assert areas[hall.id] == {"id": hall.id, "name": "Hall", "icon": None}
    assert registry.async_get_area(lounge.id) is lounge
    assert "password" not in str(payload)
    assert dict(entry.data) == before
    api.send.assert_not_awaited()


async def test_panel_field_metadata_preserves_existing_draft_key(
    hass: HomeAssistant,
) -> None:
    """Use explicit panel fields without invalidating older browser projects."""
    source = {
        "devices": [
            {
                "can_id": 8,
                "model": 8,
                "name": "Panel",
                "panel_lights": [
                    {
                        "id": "symbol99",
                        "name": "Symbol",
                        "field": 10,
                        "surface": "backlight",
                        "password": "hidden",
                    }
                ],
            }
        ]
    }
    before = deepcopy(source)
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    connection = Mock(user=Mock(is_admin=True))
    websocket_bootstrap(hass, connection, {"id": 1})
    payload = connection.send_result.call_args.args[1]["entries"][0]
    resource = payload["configuration"]["devices"][0]["panel_lights"][0]
    assert resource["field"] == 10
    assert resource["surface"] == "backlight"
    assert "password" not in resource
    legacy = deepcopy(payload["configuration"])
    legacy["devices"][0]["panel_lights"][0].pop("field")
    legacy["devices"][0]["panel_lights"][0].pop("surface")
    assert (
        payload["configuration_hash"]
        == hashlib.sha256(json.dumps(legacy, sort_keys=True).encode()).hexdigest()
    )
    assert source == before


async def test_panel_registration_is_admin_only_and_idempotent(
    hass: HomeAssistant,
) -> None:
    """An entry reload must not duplicate the sidebar or static routes."""
    assert await async_setup_component(hass, "http", {})
    with (
        patch(
            "custom_components.ampio.panel_discovery.discovery_available",
            return_value=False,
        ),
        patch(
            "custom_components.ampio.panel.async_setup_component",
            new=AsyncMock(return_value=True),
        ),
        patch.object(
            hass.http, "async_register_static_paths", new=AsyncMock()
        ) as static,
        patch(
            "custom_components.ampio.panel.websocket_api.async_register_command"
        ) as command,
        patch("custom_components.ampio.panel.frontend.add_extra_js_url") as extra_js,
        patch(
            "custom_components.ampio.panel.panel_custom.async_register_panel",
            new=AsyncMock(),
        ) as register,
    ):
        await async_setup_panel(hass)
        await async_setup_panel(hass)
    static.assert_awaited_once()
    assert {route.url_path for route in static.call_args.args[0]} == {
        "/ampio-panel-preview",
        "/ampio-panel-brand",
    }
    extra_js.assert_called_once()
    assert extra_js.call_args.args[1].startswith("/ampio-panel-preview/branding.mjs?v=")
    assert command.call_count == 10
    assert {call.args[1] for call in command.call_args_list} == {
        websocket_bootstrap,
        websocket_entity_ids,
        websocket_compile,
        websocket_apply,
        websocket_restore_preview,
        websocket_export,
        websocket_import_preview,
        websocket_history,
        websocket_discovery,
        websocket_locations,
    }
    register.assert_awaited_once()
    assert register.call_args.kwargs["require_admin"] is True
    assert register.call_args.kwargs["frontend_url_path"] == PANEL_PATH
    assert register.call_args.kwargs["sidebar_icon"] == "ampio-panel:logo"


async def test_panel_absent_by_default(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Normal HA installations keep the released setup and sidebar behavior."""
    monkeypatch.delenv("AMPIO_EXPERIMENTAL_PANEL", raising=False)
    with patch(
        "custom_components.ampio.panel.async_setup_panel", new=AsyncMock()
    ) as setup:
        assert await async_setup(hass, {})
    setup.assert_not_awaited()


async def test_panel_setup_when_explicitly_enabled(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The opt-in integration path must still load and register the panel."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL", "1")
    with patch(
        "custom_components.ampio.panel.async_setup_panel", new=AsyncMock()
    ) as setup:
        assert await async_setup(hass, {})
    setup.assert_awaited_once_with(hass)


def test_sensor_class_choices_match_library_and_ha_domains() -> None:
    """Use separate compatible sets instead of presenting numeric classes for bits."""
    classes = supported_device_classes()
    assert "motion" in classes["binary_sensor"]
    assert "temperature" not in classes["binary_sensor"]
    assert "temperature" in classes["sensor"]
    assert "humidity" in classes["sensor"]
    assert "motion" not in classes["sensor"]


def test_satel_projection_keeps_text_feedback_and_sensor_class_metadata() -> None:
    """The HA sensor adapter consumes text resources; keep its original identity."""
    source = {
        "devices": [
            {
                "can_id": 7884,
                "name": "Satel",
                "model": 25,
                "binary_sensors": [
                    {
                        "id": "motion1",
                        "name": "Hall",
                        "states": "bin.1",
                        "device_class": "motion",
                    }
                ],
                "texts": [
                    {"id": "text1", "name": "Last command", "states": ["response.1"]}
                ],
            }
        ]
    }
    projection = panel_configuration(source)["devices"][0]
    assert projection["binary_sensors"][0]["device_class"] == "motion"
    assert projection["texts"][0]["id"] == "text1"
    assert projection["texts"][0]["states"] == ["response.1"]
    assert projection["sensors"] == []


async def test_entity_id_preview_uses_registry_and_ha_collision_rules_without_writes(
    hass: HomeAssistant,
) -> None:
    """Keep user-renamed IDs; transliterate new names and resolve draft collisions."""
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": {"devices": []}})
    entry.add_to_hass(hass)
    api = Mock(send=AsyncMock())
    entry.runtime_data = Mock(api=api)
    registry = er.async_get(hass)
    registered = registry.async_get_or_create(
        "light",
        "ampio",
        "00000123_light1",
        config_entry=entry,
        suggested_object_id="keep_my_id",
    )
    registry.async_get_or_create(
        "light",
        "helper",
        "occupied",
        suggested_object_id="lazienka_zolta_lampa",
    )
    group = registry.async_get_or_create(
        "light",
        "ampio",
        "00000123_light_group_garaz",
        config_entry=entry,
        suggested_object_id="my_existing_group",
    )
    before_registry = dict(registry.entities)
    before_data = deepcopy(dict(entry.data))
    before_states = hass.states.async_entity_ids()

    def candidate(key: str, **overrides: object) -> dict[str, object]:
        return {
            "key": key,
            "can_id": 0x123,
            "domain": "light",
            "native_id": None,
            "name": "Żółta lampa",
            "area": "",
            "device_area": "Łazienka",
            "enabled": True,
            **overrides,
        }

    connection = Mock(user=Mock(is_admin=True))
    websocket_entity_ids(
        hass,
        connection,
        {
            "id": 5,
            "entry_id": entry.entry_id,
            "candidates": [
                candidate(
                    "existing", native_id="light1", name="Changed name", area="Salon"
                ),
                candidate("new"),
                candidate("duplicate"),
                candidate("inactive", enabled=False),
                candidate("group", native_id="garaz", group=True),
                candidate(
                    "text", domain="sensor", native_id="text1", name="Wynik komendy"
                ),
                candidate(
                    "same-text",
                    domain="sensor",
                    native_id="00000123_text1",
                    name="Wynik komendy",
                ),
                candidate("blank", name=""),
            ],
        },
    )
    result = connection.send_result.call_args.args[1]["entities"]
    assert result["existing"] == {
        "entity_id": registered.entity_id,
        "status": "registered",
    }
    assert result["new"]["entity_id"] == "light.lazienka_zolta_lampa_2"
    assert result["duplicate"]["entity_id"] == "light.lazienka_zolta_lampa_3"
    assert result["inactive"]["entity_id"] == "light.lazienka_zolta_lampa_4"
    assert result["group"] == {"entity_id": group.entity_id, "status": "registered"}
    assert result["text"] == {
        "entity_id": "sensor.lazienka_wynik_komendy",
        "status": "proposed",
    }
    assert result["same-text"] == result["text"]
    assert result["blank"] == {"entity_id": None, "status": "unresolved"}
    assert dict(registry.entities) == before_registry
    assert dict(entry.data) == before_data
    assert hass.states.async_entity_ids() == before_states
    api.send.assert_not_awaited()


async def test_entity_id_preview_rejects_foreign_entries_and_reports_identity_conflict(
    hass: HomeAssistant,
) -> None:
    """Never label an entity from another Ampio connection as this entry's entity."""
    entry = MockConfigEntry(domain="ampio")
    other = MockConfigEntry(domain="ampio")
    foreign = MockConfigEntry(domain="other")
    for config_entry in (entry, other, foreign):
        config_entry.add_to_hass(hass)
    existing = er.async_get(hass).async_get_or_create(
        "sensor",
        "ampio",
        "00000123_sensor1",
        config_entry=other,
    )
    connection = Mock(user=Mock(is_admin=True))
    for entry_id in ("missing", foreign.entry_id):
        websocket_entity_ids(
            hass, connection, {"id": 1, "entry_id": entry_id, "candidates": []}
        )
        connection.send_error.assert_called_with(
            1, "not_found", "Ampio entry not found"
        )
    websocket_entity_ids(
        hass,
        connection,
        {
            "id": 2,
            "entry_id": entry.entry_id,
            "candidates": [
                {
                    "key": "foreign",
                    "domain": "sensor",
                    "can_id": 0x123,
                    "native_id": "sensor1",
                    "name": "Temperature",
                    "area": "",
                    "device_area": "",
                    "enabled": True,
                }
            ],
        },
    )
    assert connection.send_result.call_args.args[1]["entities"]["foreign"] == {
        "entity_id": existing.entity_id,
        "status": "conflict",
    }


async def test_compile_command_is_read_only_and_excludes_connection_secrets(
    hass: HomeAssistant,
) -> None:
    """Export validates in a worker without touching a bridge, entry, or registry."""
    source = {"devices": [{"can_id": 1, "model": 44, "name": "Room", "sw_version": 42}]}
    entry = MockConfigEntry(
        domain="ampio", data={"ampio_config": source, "password": "broker-secret"}
    )
    entry.add_to_hass(hass)
    api = Mock(send=AsyncMock(), start=AsyncMock(), initialize=AsyncMock())
    entry.runtime_data = Mock(api=api)
    before = deepcopy(dict(entry.data))
    registry = er.async_get(hass)
    before_registry = dict(registry.entities)
    connection = Mock(user=Mock(is_admin=True))
    websocket_compile(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision(source),
            "project": {
                "version": 1,
                "modules": [
                    {"key": "00000001", "name": "Room", "area": "", "rows": []}
                ],
            },
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    payload = connection.send_result.call_args.args[1]
    assert payload["summary"]["modules"] == 1
    assert payload["changes"] == []
    assert "sw_version: 42" in payload["yaml"]
    assert "broker-secret" not in str(payload)
    assert dict(entry.data) == before
    assert dict(registry.entities) == before_registry
    api.send.assert_not_awaited()
    api.start.assert_not_awaited()
    api.initialize.assert_not_awaited()


@pytest.mark.parametrize("during", [False, True])
async def test_compile_checks_full_source_revision_before_and_after_worker(
    hass: HomeAssistant,
    *,
    during: bool,
) -> None:
    """A firmware/source-only change must invalidate a preview of an older source."""
    source = {"devices": [{"can_id": 1, "model": 44, "name": "Room", "sw_version": 42}]}
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    updated = deepcopy(source)
    updated["devices"][0]["sw_version"] = 43
    assert panel_configuration(source) == panel_configuration(updated)
    if not during:
        hass.config_entries.async_update_entry(entry, data={"ampio_config": updated})

    async def worker(*args: object) -> dict:
        hass.config_entries.async_update_entry(entry, data={"ampio_config": updated})
        return {"yaml": "must not be returned"}

    connection = Mock(user=Mock(is_admin=True))
    with patch.object(
        hass, "async_add_executor_job", new=AsyncMock(side_effect=worker)
    ):
        websocket_compile(
            hass,
            connection,
            {
                "id": 1,
                "entry_id": entry.entry_id,
                "base_revision": source_revision(source),
                "project": {"version": 1, "modules": []},
            },
        )
        await hass.async_block_till_done(wait_background_tasks=True)
    connection.send_result.assert_not_called()
    assert connection.send_error.call_args.args[1] == "source_changed"


async def test_compile_invalid_payload_error_does_not_echo_input_secrets(
    hass: HomeAssistant,
) -> None:
    """Pydantic error responses must omit raw input data."""
    source = {"devices": []}
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    connection = Mock(user=Mock(is_admin=True))
    websocket_compile(
        hass,
        connection,
        {
            "id": 1,
            "entry_id": entry.entry_id,
            "base_revision": source_revision(source),
            "project": {"version": {"password": "private-value"}, "modules": []},
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    connection.send_result.assert_not_called()
    assert connection.send_error.call_args.args[1] == "invalid_project"
    assert "private-value" not in str(connection.send_error.call_args)


async def test_bootstrap_retains_custom_button_timing(hass: HomeAssistant) -> None:
    """The browser must never replace hidden imported thresholds with defaults."""
    source = {
        "devices": [
            {
                "can_id": 8,
                "model": 8,
                "name": "Panel",
                "touch_buttons": [
                    {
                        "id": "button1",
                        "name": "Custom",
                        "states": ["binout.1"],
                        "long_press_ms": 1250,
                        "double_press_ms": 650,
                        "password": "hidden",
                    }
                ],
            }
        ]
    }
    entry = MockConfigEntry(domain="ampio", data={"ampio_config": source})
    entry.add_to_hass(hass)
    connection = Mock(user=Mock(is_admin=True))
    websocket_bootstrap(hass, connection, {"id": 1})
    resource = connection.send_result.call_args.args[1]["entries"][0]["configuration"][
        "devices"
    ][0]["touch_buttons"][0]
    assert resource["long_press_ms"] == 1250
    assert resource["double_press_ms"] == 650
    assert "password" not in resource
