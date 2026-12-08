"""Opt-in configuration panel with separately gated reviewed configuration saves."""

from __future__ import annotations

import asyncio
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aioampio
import voluptuous as vol
import yaml
from aioampio.models.config import Config
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.cover import CoverDeviceClass
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.core import callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import slugify
from pydantic import ValidationError

from .const import (
    CONF_CONFIG,
    CONF_LOCATION_BINDINGS,
    CONF_PANEL_SETUP_ID,
    DOMAIN,
    PANEL_PATH,
)
from .locations import area_aliases, location_snapshot, resolved_area_name
from .native_event_config import native_event_definitions
from .panel_discovery import DiscoveryError
from .panel_discovery import manager as discovery_manager
from .panel_files import MAX_FILE_BYTES, import_configuration
from .panel_inputs import input_events_supported
from .panel_locations import location_catalog, reconcile_locations
from .panel_project import compile_project, configuration_report
from .panel_storage import PanelSaveError, entry_revision, manager, writes_enabled
from .utils import entity_area, entity_object_id, qualified_resource_id
from .virtual_device_config import virtual_device_definitions
from .virtual_devices import validate_virtual_sources

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

PANEL_KEY = "ampio_panel_preview"
SIDEBAR_KEY = "ampio_panel_sidebar"
STATIC_PATH = "/ampio-panel-preview"
ASSET_VERSION = 46
BRAND_PATH = "/ampio-panel-brand"
MAX_PROJECT_BYTES = 2_000_000
RESOURCE_KINDS = (
    "lights",
    "switches",
    "sensors",
    "binary_sensors",
    "climates",
    "covers",
    "valves",
    "alarm_control_panels",
    "texts",
    "touch_buttons",
    "panel_lights",
    "panel_buzzers",
    "light_groups",
)
RESOURCE_FIELDS = {
    "ha_enabled",
    "ha_motion_event",
    "id",
    "name",
    "area",
    "states",
    "device_class",
    "multiplier",
    "min_temperature",
    "max_temperature",
    "on",
    "dimming",
    "color",
    "members",
    "members_enabled",
    "members_visible",
    "field",
    "surface",
    "long_press_ms",
    "double_press_ms",
}


def supported_device_classes() -> dict[str, list[str]]:
    """Offer classes accepted by both the installed HA and aioampio models."""
    result = {}
    for domain, classes, field, state in (
        ("sensor", SensorDeviceClass, "sensors", "temperature.1"),
        ("binary_sensor", BinarySensorDeviceClass, "binary_sensors", "bin.1"),
        ("cover", CoverDeviceClass, "covers", "aout.1"),
    ):
        allowed = []
        for device_class in classes:
            try:
                Config.model_validate(
                    {
                        "devices": [
                            {
                                "can_id": 1,
                                "model": 4,
                                "name": "Validation",
                                field: [
                                    {
                                        "id": "probe1",
                                        "name": "Probe",
                                        "states": [state],
                                        "device_class": device_class.value,
                                    }
                                ],
                            }
                        ]
                    }
                )
            except (ValueError, TypeError):
                continue
            allowed.append(device_class.value)
        result[domain] = sorted(allowed)
    return result


def panel_configuration(configuration: dict) -> dict:
    """Project editable metadata; never expose connection credentials or PINs."""
    devices = []
    for source in configuration.get("devices", []):
        device = {
            key: deepcopy(source[key])
            for key in ("can_id", "name", "model", "pcb", "area")
            if key in source
        }
        for kind in RESOURCE_KINDS:
            device[kind] = [
                {
                    key: deepcopy(value)
                    for key, value in resource.items()
                    if key in RESOURCE_FIELDS
                }
                for resource in source.get(kind, [])
            ]
        devices.append(device)
    result = {"devices": devices}
    if "native_events" in configuration:
        result["native_events"] = [
            event.model_dump() for event in native_event_definitions(configuration)
        ]
    if "virtual_devices" in configuration:
        result["virtual_devices"] = [
            device.model_dump() for device in virtual_device_definitions(configuration)
        ]
    return result


def source_revision(configuration: dict) -> str:
    """Detect changes to full source data independently of browser draft metadata."""
    return hashlib.sha256(
        json.dumps(configuration, sort_keys=True).encode()
    ).hexdigest()


async def location_review(
    hass: HomeAssistant, entry: ConfigEntry, source: dict, target: dict
) -> tuple[dict, dict]:
    """Use HA locations in the reviewed YAML, keeping registry writes out of preview."""
    validate_virtual_sources(hass, target)
    snapshot = location_snapshot(hass)
    target, notes = await hass.async_add_executor_job(
        reconcile_locations,
        target,
        snapshot,
        deepcopy(entry.data.get(CONF_LOCATION_BINDINGS, {})),
    )
    report = await hass.async_add_executor_job(configuration_report, source, target)
    if snapshot != location_snapshot(hass):
        code = "locations_changed"
        raise PanelSaveError(code)
    report["locations"] = notes
    report["locations_blocked"] = any(note["blocking"] for note in notes)
    return target, report


@websocket_api.websocket_command({"type": "ampio/panel/bootstrap"})
@websocket_api.require_admin
@callback
def websocket_bootstrap(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Read the integration's current cached metadata without scanning or sending."""
    entries = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        config = panel_configuration(entry.data.get(CONF_CONFIG, {}))
        # New read-only routing metadata must not discard existing browser drafts.
        fingerprint = deepcopy(config)
        for device in fingerprint["devices"]:
            for kind in RESOURCE_KINDS:
                for resource in device[kind]:
                    resource.pop("field", None)
                    resource.pop("surface", None)
        digest = hashlib.sha256(
            json.dumps(fingerprint, sort_keys=True).encode()
        ).hexdigest()
        runtime = getattr(entry, "runtime_data", None)
        entries.append(
            {
                "entry_id": entry.entry_id,
                "setup_id": entry.data.get(CONF_PANEL_SETUP_ID),
                "state": entry.state.value,
                "name": entry.title,
                "configuration": config,
                "configuration_hash": digest,
                "source_revision": source_revision(entry.data.get(CONF_CONFIG, {})),
                "area_aliases": area_aliases(hass, entry),
                "connected": bool(runtime and runtime.api.connected),
                "persistence": manager(hass).status(entry),
                "virtual_status": getattr(
                    getattr(runtime, "virtual_devices", None), "status", {}
                ),
                "discovery": discovery_manager(hass).status(entry),
            }
        )
    connection.send_result(
        msg["id"],
        {
            "mode": "prototype",
            "schema_version": 1,
            "input_events_supported": input_events_supported(),
            "virtual_devices_supported": hasattr(
                aioampio.AmpioBridge, "virtual_devices"
            ),
            "virtual_sources": [
                {
                    "entity_id": state.entity_id,
                    "name": state.name,
                    "unit": state.attributes.get("unit_of_measurement"),
                    "device_class": state.attributes.get("device_class"),
                }
                for state in sorted(hass.states.async_all(), key=lambda s: s.entity_id)
                if state.domain
                in {
                    "sensor",
                    "binary_sensor",
                    "input_boolean",
                    "input_number",
                    "light",
                    "switch",
                }
                and not (
                    (row := er.async_get(hass).async_get(state.entity_id))
                    and row.platform == DOMAIN
                )
            ],
            "device_classes": supported_device_classes(),
            "entries": entries,
            "locations": location_catalog(hass),
            "areas": [
                {"id": area.id, "name": area.name, "icon": area.icon}
                for area in ar.async_get(hass).async_list_areas()
            ],
        },
    )


@websocket_api.websocket_command(
    {"type": "ampio/panel/locations", vol.Optional("entry_id"): str}
)
@websocket_api.require_admin
@callback
def websocket_locations(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Refresh HA locations without resetting the current browser draft."""
    if "entry_id" in msg:
        entry = hass.config_entries.async_get_entry(msg["entry_id"])
        if entry is None or entry.domain != DOMAIN:
            connection.send_error(msg["id"], "not_found", "Ampio entry not found")
            return
        connection.send_result(
            msg["id"],
            {
                "locations": location_catalog(hass),
                "area_aliases": area_aliases(hass, entry),
            },
        )
    else:
        connection.send_result(msg["id"], location_catalog(hass))


@websocket_api.websocket_command(
    {
        "type": "ampio/panel/entity_ids",
        vol.Required("entry_id"): str,
        vol.Required("candidates"): vol.All(
            [
                {
                    vol.Required("key"): vol.All(str, vol.Length(max=512)),
                    vol.Required("can_id"): vol.All(
                        int, vol.Range(min=0, max=0x1FFFFFFF)
                    ),
                    vol.Required("domain"): vol.In(
                        [
                            "sensor",
                            "binary_sensor",
                            "light",
                            "switch",
                            "climate",
                            "cover",
                            "valve",
                            "alarm_control_panel",
                            "event",
                            "siren",
                        ]
                    ),
                    vol.Required("native_id"): vol.Any(
                        None, vol.All(str, vol.Length(max=256))
                    ),
                    vol.Required("name"): vol.All(str, vol.Length(max=512)),
                    vol.Required("area"): vol.All(str, vol.Length(max=256)),
                    vol.Required("device_area"): vol.All(str, vol.Length(max=256)),
                    vol.Required("enabled"): bool,
                    vol.Optional("group", default=False): bool,
                }
            ],
            vol.Length(max=2000),
        ),
    }
)
@websocket_api.require_admin
@callback
def websocket_entity_ids(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Preview registry IDs and HA naming/collision rules without reserving IDs."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    registry = er.async_get(hass)
    reserved: set[str] = set()
    identities: dict[tuple[str, str], dict] = {}
    results = {}
    # Exposed resources claim hypothetical names before inactive draft slots.
    for candidate in sorted(msg["candidates"], key=lambda c: not c["enabled"]):
        domain, native_id = candidate["domain"], candidate["native_id"]
        unique_id = None
        if native_id:
            if candidate.get("group"):
                native_id = f"light_group_{native_id}"
            unique_id = qualified_resource_id(native_id, candidate["can_id"])
        identity = (domain, unique_id) if unique_id else None
        existing_id = (
            registry.async_get_entity_id(domain, DOMAIN, unique_id)
            if unique_id
            else None
        )
        if existing_id:
            existing = registry.async_get(existing_id)
            result = {
                "entity_id": existing_id,
                "status": "registered"
                if existing.config_entry_id == entry.entry_id
                else "conflict",
            }
        elif identity and identity in identities:
            result = identities[identity]
        elif not slugify(candidate["name"]) and not unique_id:
            result = {"entity_id": None, "status": "unresolved"}
        else:
            object_id = entity_object_id(
                candidate["name"],
                unique_id or "",
                resolved_area_name(
                    hass,
                    entry,
                    entity_area(candidate["area"], candidate["device_area"]),
                ),
            )
            proposed = registry.async_get_available_entity_id(
                domain,
                object_id,
                reserved_entity_ids=reserved,
            )
            result = {"entity_id": proposed, "status": "proposed"}
        results[candidate["key"]] = result
        if candidate["enabled"] and result["entity_id"]:
            reserved.add(result["entity_id"])
        if identity:
            identities[identity] = result
    connection.send_result(msg["id"], {"entities": results})


@websocket_api.websocket_command(
    {
        "type": "ampio/panel/compile",
        vol.Required("entry_id"): str,
        vol.Required("base_revision"): vol.All(str, vol.Length(min=64, max=64)),
        vol.Required("project"): dict,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_compile(  # noqa: PLR0911 - Distinct validation failure responses.
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Validate/export a draft and optionally prepare a server-owned review token."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    source = deepcopy(entry.data.get(CONF_CONFIG, {}))
    full_revision = entry_revision(entry)
    if source_revision(source) != msg["base_revision"]:
        connection.send_error(
            msg["id"],
            "source_changed",
            "Konfiguracja źródłowa zmieniła się. Odśwież panel.",
        )
        return
    if len(json.dumps(msg["project"])) > MAX_PROJECT_BYTES:
        connection.send_error(msg["id"], "invalid_project", "Projekt jest zbyt duży.")
        return
    try:
        additions = discovery_manager(hass).additions(entry, msg["project"])
        result = await hass.async_add_executor_job(
            compile_project, source, msg["project"], additions
        )
        if entry_revision(entry) != full_revision:
            connection.send_error(
                msg["id"],
                "source_changed",
                "Konfiguracja HA zmieniła się. Odśwież panel.",
            )
            return
        target = await hass.async_add_executor_job(yaml.safe_load, result["yaml"])
        target, result = await location_review(hass, entry, source, target)
    except PanelSaveError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    except DiscoveryError as err:
        connection.send_error(msg["id"], "discovery_changed", str(err))
        return
    except ValidationError as err:
        details = "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}"
            for e in err.errors(include_input=False, include_url=False)[:8]
        )
        connection.send_error(
            msg["id"], "invalid_project", f"Konfiguracja niepoprawna: {details}"
        )
        return
    except (ValueError, TypeError) as err:
        connection.send_error(msg["id"], "invalid_project", str(err))
        return
    if entry_revision(entry) != full_revision:
        connection.send_error(
            msg["id"],
            "source_changed",
            "Konfiguracja źródłowa zmieniła się. Odśwież panel.",
        )
        return
    if writes_enabled(entry) and not result["locations_blocked"]:
        if entry_revision(entry) != full_revision:
            connection.send_error(
                msg["id"],
                "source_changed",
                "Konfiguracja HA zmieniła się. Odśwież panel.",
            )
            return
        result["review_token"] = manager(hass).prepare(
            entry, connection.user.id, target
        )
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        "type": "ampio/panel/restore_preview",
        vol.Required("entry_id"): str,
        vol.Optional("version_id"): vol.All(str, vol.Length(min=64, max=64)),
        vol.Optional("base_revision"): vol.All(str, vol.Length(min=64, max=64)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_restore_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Review the previous backup or a selected retained version without changing HA."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    before_revision = entry_revision(entry)
    source = deepcopy(entry.data.get(CONF_CONFIG, {}))
    if "base_revision" in msg and source_revision(source) != msg["base_revision"]:
        connection.send_error(
            msg["id"], "source_changed", "Konfiguracja HA zmieniła się. Odśwież panel."
        )
        return
    try:
        historical = "version_id" in msg
        if historical:
            target, backup = await manager(hass).history_target(
                entry, msg["version_id"]
            )
        else:
            target, backup = await manager(hass).restore_target(entry)
        target, result = await location_review(hass, entry, source, target)
        if entry_revision(entry) != before_revision:
            connection.send_error(
                msg["id"],
                "source_changed",
                "Konfiguracja HA zmieniła się. Odśwież panel.",
            )
            return
        if writes_enabled(entry) and not result["locations_blocked"]:
            result["review_token"] = manager(hass).prepare(
                entry,
                connection.user.id,
                target,
                operation="restore_history" if historical else "restore",
                cleanup=None if historical else backup,
            )
        result["operation"] = "restore_history" if historical else "restore"
        result["backup_time"] = backup["time"]
        if historical:
            result["version_id"] = backup["version_id"]
            result["backup_kind"] = backup["kind"]
        connection.send_result(msg["id"], result)
    except PanelSaveError as err:
        connection.send_error(msg["id"], err.code, str(err))
    except (ValueError, TypeError, KeyError):
        connection.send_error(
            msg["id"],
            "invalid_backup",
            "Ta kopia nie jest zgodna z obecną wersją integracji. Wybierz inną wersję.",
        )


@websocket_api.websocket_command(
    {"type": "ampio/panel/history", vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_history(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List retained configuration versions without unloading or changing HA."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    result = await manager(hass).history(entry)
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        "type": "ampio/panel/apply",
        vol.Required("entry_id"): str,
        vol.Required("review_token"): vol.All(str, vol.Length(min=32, max=32)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_apply(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Apply exactly a reviewed version, surviving a browser disconnection."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    task = hass.async_create_task(
        manager(hass).apply(entry, connection.user.id, msg["review_token"]),
        "Ampio panel configuration save",
    )
    try:
        connection.send_result(msg["id"], await asyncio.shield(task))
    except PanelSaveError as err:
        connection.send_error(msg["id"], err.code, str(err))


@websocket_api.websocket_command(
    {"type": "ampio/panel/export", vol.Required("entry_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_export(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Download the active configuration independently of the browser draft."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    source = deepcopy(entry.data.get(CONF_CONFIG, {}))
    try:
        _, result = await location_review(hass, entry, source, source)
    except PanelSaveError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    except (ValueError, TypeError, KeyError):
        connection.send_error(
            msg["id"],
            "invalid_locations",
            "Niejednoznaczne obszary. Sprawdź konfigurację pięter i obszarów.",
        )
        return
    connection.send_result(
        msg["id"], {"yaml": result["yaml"], "locations": result["locations"]}
    )


@websocket_api.websocket_command(
    {
        "type": "ampio/panel/import_preview",
        vol.Required("entry_id"): str,
        vol.Required("base_revision"): vol.All(str, vol.Length(min=64, max=64)),
        vol.Required("yaml"): vol.All(str, vol.Length(max=MAX_FILE_BYTES)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_import_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Review a local file; bind confirmation to this user and the unchanged entry."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    source = deepcopy(entry.data.get(CONF_CONFIG, {}))
    before = entry_revision(entry)
    if source_revision(source) != msg["base_revision"]:
        connection.send_error(
            msg["id"], "source_changed", "Konfiguracja HA zmieniła się. Odśwież panel."
        )
        return
    try:
        target, result = await hass.async_add_executor_job(
            import_configuration, msg["yaml"], source
        )
        target, result = await location_review(hass, entry, source, target)
        result["operation"] = "import"
    except PanelSaveError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    except (ValueError, TypeError, KeyError, yaml.YAMLError, RecursionError):
        # Parser and model errors can contain uploaded PINs or other private fields.
        connection.send_error(
            msg["id"],
            "invalid_file",
            "Niepoprawny plik. Wybierz pełną konfigurację aioampio YAML (devices), "
            "do 2 MB, bez powtórzonych kluczy.",
        )
        return
    if entry_revision(entry) != before:
        connection.send_error(
            msg["id"], "source_changed", "Konfiguracja HA zmieniła się. Odśwież panel."
        )
        return
    if writes_enabled(entry) and not result["locations_blocked"]:
        result["review_token"] = manager(hass).prepare(
            entry, connection.user.id, target, operation="import"
        )
    connection.send_result(msg["id"], result)


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Register a local admin-only panel once, independently of bridge reloads."""
    if hass.data.get(PANEL_KEY) and hass.data.get(SIDEBAR_KEY):
        return
    if not hass.data.get(PANEL_KEY):
        if not await async_setup_component(hass, "frontend", {}):
            message = "The Ampio panel requires the Home Assistant frontend"
            raise RuntimeError(message)
        await discovery_manager(hass).setup()
        root = Path(__file__).with_name("frontend")
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(STATIC_PATH, str(root), cache_headers=False),
                StaticPathConfig(
                    BRAND_PATH, str(root.parent / "brand"), cache_headers=False
                ),
            ]
        )
        frontend.add_extra_js_url(hass, f"{STATIC_PATH}/branding.mjs?v={ASSET_VERSION}")
        websocket_api.async_register_command(hass, websocket_bootstrap)
        websocket_api.async_register_command(hass, websocket_locations)
        websocket_api.async_register_command(hass, websocket_entity_ids)
        websocket_api.async_register_command(hass, websocket_compile)
        websocket_api.async_register_command(hass, websocket_restore_preview)
        websocket_api.async_register_command(hass, websocket_apply)
        websocket_api.async_register_command(hass, websocket_discovery)
        websocket_api.async_register_command(hass, websocket_export)
        websocket_api.async_register_command(hass, websocket_import_preview)
        websocket_api.async_register_command(hass, websocket_history)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="ampio-configuration-panel",
        sidebar_title="Ampio · konfiguracja",
        sidebar_icon="ampio-panel:logo",
        module_url=f"{STATIC_PATH}/ampio-panel.js?v={ASSET_VERSION}",
        require_admin=True,
    )
    hass.data[PANEL_KEY] = True
    hass.data[SIDEBAR_KEY] = True


@websocket_api.websocket_command(
    {
        "type": "ampio/panel/discovery",
        vol.Required("entry_id"): str,
        vol.Required("action"): vol.In(("start", "status", "cancel")),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_discovery(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Run explicit read-only discovery, returning progress without saving HA config."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(msg["id"], "not_found", "Ampio entry not found")
        return
    discovery = discovery_manager(hass)
    try:
        if msg["action"] == "start":
            result = await discovery.start(entry)
        elif msg["action"] == "cancel":
            result = discovery.cancel(entry)
        else:
            result = discovery.status(entry)
        connection.send_result(msg["id"], result)
    except DiscoveryError as err:
        connection.send_error(msg["id"], "discovery_failed", str(err))
