"""
Experimental configuration transactions, backups, and startup recovery.

The awaited private journal bridges HA's delayed config-entry persistence. It
contains configuration metadata, never broker credentials. Recovery also runs
when the experimental UI is disabled so an interrupted save remains recoverable.
"""

from __future__ import annotations

# ruff: noqa: EM101 - Error codes select safe, centralized public messages.
import asyncio
import hashlib
import json
import logging
from copy import deepcopy
from time import monotonic
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CONFIG,
    CONF_CONFIG_SOURCE,
    CONF_LOCATION_BINDINGS,
    CONF_MEMBER_VISIBILITY_DEFAULTS,
    CONF_PANEL_TRANSACTION,
    CONFIG_SOURCE_PANEL,
    DOMAIN,
)
from .event_config import motion_events
from .exposure import CONF_EXPOSURE_DEFAULTS
from .locations import location_snapshot
from .native_event_config import native_event_exposure
from .panel_features import panel_writes_enabled
from .panel_placements import (
    apply_placements,
    placement_plan,
    placement_snapshot,
    recover_placements,
    resolve_placements,
)
from .utils import qualified_resource_id as resource_id

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

LOGGER = logging.getLogger(__name__)
DATA_KEY = "ampio_panel_transactions"
MAX_REVIEWS = 32
MARKERS = (CONF_CONFIG_SOURCE, CONF_PANEL_TRANSACTION)
ERROR_MESSAGES = {
    "identity_conflict": (
        "Adres CAN nowego modułu jest już używany przez inne połączenie Ampio."
    ),
    "setup_failed": "Integracja nie wystartowała.",
    "no_backup": "Brak zgodnej kopii do przywrócenia.",
    "version_not_found": "Ta wersja nie jest już dostępna. Odśwież historię zapisów.",
    "writes_disabled": "Zapis do HA jest wyłączony na tej instancji.",
    "expired_preview": "Podgląd wygasł. Sprawdź konfigurację ponownie.",
    "busy": "Trwa zapis lub przeładowanie integracji. Spróbuj ponownie.",
    "source_changed": "Konfiguracja HA zmieniła się. Odśwież panel.",
    "locations_changed": (
        "Piętra lub obszary HA zmieniły się od podglądu. Sprawdź konfigurację ponownie."
    ),
    "placements_changed": (
        "Obszary encji lub modułów zmieniły się od podglądu. "
        "Sprawdź konfigurację ponownie."
    ),
    "not_loaded": "Najpierw przywróć połączenie integracji Ampio.",
    "backup_failed": "Nie zapisano kopii. Konfiguracja HA pozostała bez zmian.",
    "unload_failed": (
        "Nie udało się przeładować integracji. Konfiguracja pozostała bez zmian."
    ),
    "conflict": (
        "Wykryto równoczesną zmianę konfiguracji. Sprawdź "
        "stan integracji przed ponownym zapisem."
    ),
    "restore_failed": (
        "Nie udało się przywrócić integracji. "
        "Kopia jest zachowana; uruchom HA ponownie."
    ),
    "save_reverted": (
        "Zapis nie powiódł się. Przywrócono "
        "poprzednią konfigurację i działanie integracji."
    ),
}


def revision(value: dict) -> str:
    """Fingerprint immutable copies, including fields hidden from the browser."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def entry_revision(entry: ConfigEntry) -> str:
    """Invalidate previews after connection, options, or configuration changes."""
    return revision({"data": dict(entry.data), "options": dict(entry.options)})


def transaction_revision(data: dict, options: dict) -> str:
    """Allow the integration to recompute its own group-visibility cache on setup."""
    return revision(
        {
            "data": {
                k: v
                for k, v in data.items()
                if k
                not in (
                    CONF_MEMBER_VISIBILITY_DEFAULTS,
                    CONF_LOCATION_BINDINGS,
                    CONF_EXPOSURE_DEFAULTS,
                )
            },
            "options": dict(options),
        }
    )


def writes_enabled(entry: ConfigEntry | None = None) -> bool:
    """Keep environment overrides compatible while checking the entry opt-in."""
    return panel_writes_enabled(entry)


class PanelSaveError(Exception):
    """An actionable, non-sensitive transaction error."""

    def __init__(self, code: str) -> None:
        """Keep public error text separate from raw library or storage failures."""
        super().__init__(ERROR_MESSAGES[code])
        self.code = code


def manager(hass: HomeAssistant) -> PanelTransactions:
    """Keep tokens and locks independent of bridge reloads."""
    if DATA_KEY not in hass.data:
        hass.data[DATA_KEY] = PanelTransactions(hass)
    return hass.data[DATA_KEY]


class PanelTransactions:
    """Serialize reviewed configuration replacement and retain five backups."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize shared transaction state for this HA instance."""
        self.hass = hass
        self.tokens = {}
        self.locks = {}
        self.write_lock = asyncio.Lock()
        self.journals = {}

    def store(self, entry_id: str) -> Store:
        """Use a private atomically replaced metadata journal per integration."""
        return Store(
            self.hass,
            1,
            f"ampio_panel.transactions.{entry_id}",
            private=True,
            atomic_writes=True,
            serialize_in_event_loop=False,
        )

    def busy(self, entry_id: str) -> bool:
        """Report an in-progress transaction without waiting for it."""
        return entry_id in self.locks and self.locks[entry_id].locked()

    async def load(self, entry_id: str) -> dict:
        """Read and cache the journal before any bridge initialization."""
        if entry_id not in self.journals:
            self.journals[entry_id] = await self.store(entry_id).async_load() or {
                "history": []
            }
        return self.journals[entry_id]

    async def save(self, entry_id: str, journal: dict) -> None:
        """Await durable storage before publishing an updated journal."""
        await self.store(entry_id).async_save(deepcopy(journal))
        self.journals[entry_id] = deepcopy(journal)

    def status(self, entry: ConfigEntry) -> dict:
        """Expose backup availability without revealing configuration snapshots."""
        history = self.journals.get(entry.entry_id, {}).get("history", [])
        head = history[-1] if history else None
        return {
            "enabled": writes_enabled(entry),
            "busy": self.busy(entry.entry_id),
            "local": entry.data.get(CONF_CONFIG_SOURCE) == CONFIG_SOURCE_PANEL,
            "can_restore": self._active_backup(entry) is not None,
            "last_save": head["time"] if head else None,
            "phase": head["phase"] if head else None,
        }

    def _active_backup(self, entry: ConfigEntry) -> dict | None:
        for record in reversed(
            self.journals.get(entry.entry_id, {}).get("history", [])
        ):
            if (
                record["phase"] == "committed"
                and entry.data.get(CONF_PANEL_TRANSACTION) == record["id"]
                and entry.data.get(CONF_CONFIG) == record["after"]
            ):
                return record
        return None

    def prepare(
        self,
        entry: ConfigEntry,
        user_id: str,
        target: dict,
        *,
        operation: str = "apply",
        cleanup: dict | None = None,
    ) -> str:
        """Bind a short-lived review to a user and the complete entry version."""
        now = monotonic()
        self.tokens = {k: v for k, v in self.tokens.items() if v["expires"] > now}
        if len(self.tokens) >= MAX_REVIEWS:
            self.tokens.pop(next(iter(self.tokens)))
        token = uuid4().hex
        self.tokens[token] = {
            "entry_id": entry.entry_id,
            "user_id": user_id,
            "revision": entry_revision(entry),
            "locations_revision": revision(location_snapshot(self.hass)),
            "placements_revision": revision(placement_snapshot(self.hass, entry)),
            "target": deepcopy(target),
            "expires": now + 600,
            "operation": operation,
            "cleanup": {
                k: deepcopy(cleanup[k])
                for k in ("before", "after", "registry_before", "devices_before")
                if k in cleanup
            }
            if cleanup
            else None,
        }
        return token

    async def restore_target(self, entry: ConfigEntry) -> tuple[dict, dict]:
        """Return only a backup compatible with the current configuration."""
        await self.load(entry.entry_id)
        head = self._active_backup(entry)
        if head is None:
            raise PanelSaveError("no_backup")
        return deepcopy(head["before"]), deepcopy(head)

    def _history_snapshots(self, entry: ConfigEntry) -> list[tuple[dict, dict]]:
        """Deduplicate retained snapshots; failed attempts never expose their target."""
        # Keep recovery startup independent of the opt-in panel compiler.
        from .panel_project import RESOURCE_KINDS  # noqa: PLC0415

        snapshots = []
        seen = set()
        current = revision(entry.data.get(CONF_CONFIG, {}))
        for record in reversed(
            self.journals.get(entry.entry_id, {}).get("history", [])
        ):
            sides = (
                ("after", "before") if record["phase"] == "committed" else ("before",)
            )
            for side in sides:
                target = record[side]
                identity = revision(target)
                if identity in seen:
                    continue
                seen.add(identity)
                metadata = {
                    "version_id": identity,
                    "time": record["time"],
                    "kind": "saved" if side == "after" else "backup",
                    "operation": record.get("operation", "apply"),
                    "current": identity == current,
                    "modules": len(target.get("devices", [])),
                    "entities": sum(
                        native_event_exposure(target, entry.entry_id).values()
                    )
                    + sum(
                        len(d.get(k, []))
                        for d in target.get("devices", [])
                        for k in RESOURCE_KINDS
                    ),
                }
                snapshots.append((metadata, target))
        return snapshots

    async def history(self, entry: ConfigEntry) -> dict:
        """List entry-scoped version metadata without returning any configuration."""
        await self.load(entry.entry_id)
        snapshots = await self.hass.async_add_executor_job(
            self._history_snapshots, entry
        )
        return {
            "versions": [metadata for metadata, _ in snapshots],
            "busy": self.busy(entry.entry_id),
        }

    async def history_target(
        self, entry: ConfigEntry, version_id: str
    ) -> tuple[dict, dict]:
        """Resolve only retained versions; connection settings are never restored."""
        await self.load(entry.entry_id)
        snapshots = await self.hass.async_add_executor_job(
            self._history_snapshots, entry
        )
        for metadata, target in snapshots:
            if metadata["version_id"] == version_id:
                return deepcopy(target), deepcopy(metadata)
        raise PanelSaveError("version_not_found")

    def _registry_ids(self, entry: ConfigEntry) -> list[str]:
        return [
            r.id
            for r in er.async_entries_for_config_entry(
                er.async_get(self.hass), entry.entry_id
            )
        ]

    def _cleanup(self, entry: ConfigEntry, record: dict | None) -> None:
        """Remove only registry records introduced by the reverted transaction."""
        if not record:
            return
        registry = er.async_get(self.hass)
        before = set(record["registry_before"])
        # Native identities existing before the transaction are always retained.
        identities = set()
        domains = {
            "lights": "light",
            "light_groups": "light",
            "switches": "switch",
            "sensors": "sensor",
            "texts": "sensor",
            "binary_sensors": "binary_sensor",
            "climates": "climate",
            "covers": "cover",
            "valves": "valve",
            "alarm_control_panels": "alarm_control_panel",
            "touch_buttons": "event",
            "panel_lights": "light",
            "panel_buzzers": "siren",
        }
        for device in record["after"].get("devices", []):
            for kind, domain in domains.items():
                for resource in device.get(kind, []):
                    native = resource["id"]
                    if kind == "light_groups":
                        native = f"light_group_{native}"
                    identities.add((domain, resource_id(native, device["can_id"])))
        identities.update(
            ("event", uid) for uid, _, _ in motion_events(record["after"])
        )
        identities.update(
            tuple(key.split("|", 1))
            for key in native_event_exposure(record["after"], entry.entry_id)
        )
        for row in er.async_entries_for_config_entry(registry, entry.entry_id):
            if row.id not in before and (row.domain, row.unique_id) in identities:
                registry.async_remove(row.entity_id)
        # A reverted new module also introduced diagnostics and its HA device.
        old_can_ids = {
            d["can_id"]
            for d in record.get("before", record["after"]).get("devices", [])
        }
        new_can_ids = {
            d["can_id"] for d in record["after"].get("devices", [])
        } - old_can_ids
        devices = dr.async_get(self.hass)
        for can_id in new_can_ids:
            device = devices.async_get_device_by_identifier(
                (DOMAIN, f"{can_id:08x}"), entry.entry_id
            )
            if device is None or device.id in record.get("devices_before", []):
                continue
            for row in er.async_entries_for_device(registry, device.id):
                if row.config_entry_id == entry.entry_id and row.id not in before:
                    registry.async_remove(row.entity_id)
            if device.config_entries == {
                entry.entry_id
            } and not er.async_entries_for_device(registry, device.id):
                devices.async_remove_device(device.id)

    def _replace(self, entry: ConfigEntry, config: dict, markers: dict) -> None:
        data = deepcopy(dict(entry.data))
        data[CONF_CONFIG] = deepcopy(config)
        for key in MARKERS:
            data.pop(key, None)
        data.update(markers)
        self.hass.config_entries.async_update_entry(entry, data=data)

    async def recover(self, entry: ConfigEntry) -> None:
        """Resolve interrupted/delayed writes before starting the bridge."""
        if self.busy(entry.entry_id):
            return
        journal = await self.load(entry.entry_id)
        if not journal["history"]:
            return
        head = journal["history"][-1]
        current = {
            entry_revision(entry),
            transaction_revision(entry.data, entry.options),
        }
        if head["phase"] == "prepared" and current.intersection(
            {head["before_revision"], head["after_revision"]}
        ):
            self._replace(entry, head["before"], head["before_markers"])
            recover_placements(self.hass, head, committed=False)
            self._cleanup(entry, head)
            head["phase"] = "reverted"
            await self.save(entry.entry_id, journal)
            LOGGER.warning(
                "Recovered interrupted Ampio panel save for %s", entry.entry_id
            )
        elif head["phase"] == "committed" and head["before_revision"] in current:
            self._replace(
                entry,
                head["after"],
                {
                    CONF_CONFIG_SOURCE: CONFIG_SOURCE_PANEL,
                    CONF_PANEL_TRANSACTION: head["id"],
                },
            )
            self._cleanup(entry, head.get("cleanup"))
            recover_placements(self.hass, head, committed=True)
        elif head["phase"] == "reverted" and head["after_revision"] in current:
            self._replace(entry, head["before"], head["before_markers"])
            recover_placements(self.hass, head, committed=False)
            self._cleanup(entry, head)
        elif head["phase"] == "committed" and head["after_revision"] in current:
            recover_placements(self.hass, head, committed=True)
            self._cleanup(entry, head.get("cleanup"))

    async def apply(  # noqa: PLR0912, PLR0915 - Ordered transaction and recovery phases.
        self, entry: ConfigEntry, user_id: str, token: str
    ) -> dict[str, Any]:
        """Persist a backup, replace the unloaded entry, and verify its restart."""
        if not writes_enabled(entry):
            raise PanelSaveError("writes_disabled")
        review = self.tokens.get(token)
        if (
            not review
            or review["user_id"] != user_id
            or review["entry_id"] != entry.entry_id
            or review["expires"] <= monotonic()
        ):
            raise PanelSaveError("expired_preview")
        if (
            self.write_lock.locked()
            or self.busy(entry.entry_id)
            or entry.setup_lock.locked()
        ):
            raise PanelSaveError("busy")
        lock = self.locks.setdefault(entry.entry_id, asyncio.Lock())
        async with self.write_lock, lock, entry.setup_lock:
            if entry_revision(entry) != review["revision"]:
                raise PanelSaveError("source_changed")
            if revision(location_snapshot(self.hass)) != review["locations_revision"]:
                raise PanelSaveError("locations_changed")
            if (
                revision(placement_snapshot(self.hass, entry))
                != review["placements_revision"]
            ):
                raise PanelSaveError("placements_changed")
            if entry.state is not ConfigEntryState.LOADED:
                raise PanelSaveError("not_loaded")
            original_ids = {
                d["can_id"] for d in entry.data[CONF_CONFIG].get("devices", [])
            }
            introduced_ids = {
                d["can_id"] for d in review["target"].get("devices", [])
            } - original_ids
            foreign_ids = {
                d["can_id"]
                for other in self.hass.config_entries.async_entries(DOMAIN)
                if other.entry_id != entry.entry_id
                for d in other.data.get(CONF_CONFIG, {}).get("devices", [])
            }
            if introduced_ids & foreign_ids:
                raise PanelSaveError("identity_conflict")
            self.tokens.pop(token)
            if entry.data[CONF_CONFIG] == review["target"]:
                return {"status": "unchanged"}
            journal = deepcopy(await self.load(entry.entry_id))
            if entry_revision(entry) != review["revision"]:
                raise PanelSaveError("source_changed")
            if revision(location_snapshot(self.hass)) != review["locations_revision"]:
                raise PanelSaveError("locations_changed")
            transaction_id = uuid4().hex
            data_after = deepcopy(dict(entry.data))
            data_after.update(
                {
                    CONF_CONFIG: review["target"],
                    CONF_CONFIG_SOURCE: CONFIG_SOURCE_PANEL,
                    CONF_PANEL_TRANSACTION: transaction_id,
                }
            )
            record = {
                "id": transaction_id,
                "operation": review["operation"],
                "time": dt_util.utcnow().isoformat(),
                "phase": "prepared",
                "before": deepcopy(entry.data[CONF_CONFIG]),
                "after": review["target"],
                "before_markers": {
                    k: entry.data[k] for k in MARKERS if k in entry.data
                },
                "before_revision": transaction_revision(entry.data, entry.options),
                "after_revision": transaction_revision(data_after, entry.options),
                "registry_before": self._registry_ids(entry),
                "devices_before": [
                    d.id
                    for d in dr.async_entries_for_config_entry(
                        dr.async_get(self.hass), entry.entry_id
                    )
                ],
                "cleanup": review["cleanup"],
                "placements": placement_plan(
                    self.hass, entry, entry.data[CONF_CONFIG], review["target"]
                ),
            }
            retained = journal["history"][-4:]
            active_backup = self._active_backup(entry)
            if active_backup and active_backup not in retained:
                retained = [active_backup, *retained[-3:]]
            journal["history"] = [*retained, record]
            # A backup failure must leave the running integration untouched.
            try:
                await self.save(entry.entry_id, journal)
            except Exception as err:
                raise PanelSaveError("backup_failed") from err
            if not await entry.async_unload(self.hass):
                record["phase"] = "reverted"
                await self.save(entry.entry_id, journal)
                raise PanelSaveError("unload_failed")
            if (
                entry_revision(entry) != review["revision"]
                or revision(location_snapshot(self.hass))
                != review["locations_revision"]
                or revision(placement_snapshot(self.hass, entry))
                != review["placements_revision"]
            ):
                record["phase"] = "conflict"
                await self.save(entry.entry_id, journal)
                await entry.async_setup(self.hass)
                raise PanelSaveError("source_changed")
            self._replace(
                entry,
                record["after"],
                {
                    CONF_CONFIG_SOURCE: CONFIG_SOURCE_PANEL,
                    CONF_PANEL_TRANSACTION: transaction_id,
                },
            )
            try:
                await entry.async_setup(self.hass)
                if entry.state is not ConfigEntryState.LOADED:
                    raise PanelSaveError("setup_failed")  # noqa: TRY301 - Triggers rollback.
                if (
                    transaction_revision(entry.data, entry.options)
                    != record["after_revision"]
                ):
                    raise PanelSaveError("conflict")  # noqa: TRY301 - Triggers rollback.
                if record["placements"]:
                    resolve_placements(self.hass, entry, record["placements"])
                    await self.save(entry.entry_id, journal)
                    apply_placements(self.hass, record["placements"])
                record["phase"] = "committed"
                await self.save(entry.entry_id, journal)
                self._cleanup(entry, review["cleanup"])
            except Exception as err:
                LOGGER.warning(
                    "Ampio panel save failed; restoring backup for %s", entry.entry_id
                )
                if (
                    transaction_revision(entry.data, entry.options)
                    != record["after_revision"]
                ):
                    raise PanelSaveError("conflict") from err
                if not await entry.async_unload(self.hass):
                    raise PanelSaveError("restore_failed") from err
                self._replace(entry, record["before"], record["before_markers"])
                recover_placements(self.hass, record, committed=False)
                self._cleanup(entry, record)
                await entry.async_setup(self.hass)
                record["phase"] = "reverted"
                await self.save(entry.entry_id, journal)
                if entry.state is not ConfigEntryState.LOADED:
                    raise PanelSaveError("restore_failed") from err
                raise PanelSaveError("save_reverted") from err
            return {
                "status": "applied",
                "transaction_id": transaction_id,
                "operation": review["operation"],
            }
