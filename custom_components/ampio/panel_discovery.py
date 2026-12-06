"""Experimental module discovery using ampio-discovery and aioampio transports."""

from __future__ import annotations

import asyncio
import importlib.util
import threading
from contextlib import suppress
from copy import deepcopy
from time import monotonic
from typing import TYPE_CHECKING, Never
from uuid import uuid4

import aioampio
import can
from aioampio.models.config import Config, DeviceCfg
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CONF_CONFIG, DOMAIN, MQTT_INTERFACE
from .panel_environment import METEO_MODEL, telemetry_slots
from .panel_project import MCOM_MODEL, MREL_MODEL, MRT_MODEL, PROFILES
from .panel_specialized import MOTOR_MODEL, RGBW_MODEL, known_profile, profile_limits
from .panel_storage import entry_revision, revision
from .panel_storage import manager as transactions
from .panel_touch import TOUCH_FIELD_COUNTS
from .transport import connection_kwargs

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

DATA_KEY = "ampio_panel_discovery"
MAX_MODULES = 256
SCAN_DEADLINE = 180
CONTROLLER_ID = 0x0F000000
MAX_CAN_ID = 0x1FFFFFFF
LEGACY_REQUEST_BYTES = 5
PACKED_REQUEST_BYTES = 8
MSENS_MODEL = 44
NO_OUTPUT_PROFILE_NOTE = (
    "Dodawanie nowych wyjść dla tego modułu nie jest jeszcze dostępne w panelu. "
    "Możesz dodawać wejścia i flagi. "
    "Dotychczas skonfigurowane wyjścia pozostają bez zmian."
)
LEGACY_NO_OUTPUT_PROFILE_NOTE = (
    "Ta rewizja nie ma jeszcze profilu wyjść w panelu. "
    "Możesz skonfigurować odczytane wejścia i flagi."
)


def discovery_available() -> bool:
    """Use the packaged library API; retain the older local test adapter."""
    return callable(getattr(aioampio, "DiscoveryScanner", None)) or (
        importlib.util.find_spec("ampio_discovery") is not None
    )


class DiscoveryError(Exception):
    """Safe user-facing discovery failure."""


def _fail(message: str) -> Never:
    raise DiscoveryError(message)


class ScanCancelledError(Exception):
    """Cooperative scanner cancellation, including blocking receive calls."""


def connection_revision(entry: ConfigEntry) -> str:
    """Bind inventory to its transport without persisting credentials."""
    return revision(connection_kwargs(dict(entry.data)))


class ReadOnlyBus:
    """Allow only identification/metadata requests; interrupt bounded reads."""

    def __init__(self, bus: can.BusABC, stop: threading.Event) -> None:
        """Wrap an independently owned receive connection."""
        self.bus, self.stop = bus, stop
        self.deadline = monotonic() + SCAN_DEADLINE

    def check(self) -> None:
        """Stop promptly without leaving a scanner running in an executor."""
        if self.stop.is_set():
            raise ScanCancelledError
        if monotonic() >= self.deadline:
            raise TimeoutError

    def send(self, message: can.Message, timeout: float | None = None) -> None:
        """Enforce the complete outgoing read-command allowlist independently."""
        self.check()
        data = bytes(message.data)
        allowed = (
            data in (b"\xef", b"\xff")
            or (len(data) == LEGACY_REQUEST_BYTES and data[4] in (1, 3))
            or (
                len(data) == PACKED_REQUEST_BYTES
                and data[4:]
                in (
                    b"\x16\xff\x03\x02",
                    b"\x16\xff\x03\x03",
                    b"\x16\xff\x05\0",
                )
            )
        )
        if not (
            allowed
            and message.arbitration_id == CONTROLLER_ID
            and message.is_extended_id
            and not message.is_fd
            and not message.is_remote_frame
            and not message.is_error_frame
            and message.dlc == len(data)
        ):
            raise can.CanOperationError
        if len(data) > 1 and int.from_bytes(data[:4], "big") > MAX_CAN_ID:
            raise can.CanOperationError
        self.bus.send(message, timeout=timeout)

    def recv(self, timeout: float) -> can.Message | None:
        """Check cancellation between short receives, preserving scanner timeouts."""
        deadline = monotonic() + timeout
        while True:
            self.check()
            remaining = deadline - monotonic()
            if remaining <= 0:
                return None
            message = self.bus.recv(timeout=min(remaining, 0.1))
            if message is not None:
                return message


def scan_connection(
    data: dict, stop: threading.Event, progress: Callable[[str], None]
) -> dict:
    """Run the external parser in a worker; never borrow the bridge's reader."""
    if callable(getattr(aioampio, "DiscoveryScanner", None)):
        scanner_class, options_class = (
            aioampio.DiscoveryScanner,
            aioampio.DiscoveryOptions,
        )
    else:
        from ampio_discovery import scanner as legacy_scanner  # noqa: PLC0415

        scanner_class, options_class = (
            legacy_scanner.Scanner,
            legacy_scanner.ScanOptions,
        )

    kwargs = connection_kwargs(data)
    kwargs.update(ignore_config=True, receive_own_messages=False)
    if kwargs.pop("interface") == MQTT_INTERFACE:
        from aioampio.mqtt import MqttBus  # noqa: PLC0415

        bus = MqttBus(**kwargs)
    else:
        bus = can.Bus(interface="waveshare", **kwargs)
    try:
        return (
            scanner_class(
                ReadOnlyBus(bus, stop),
                options_class(
                    rounds=2,
                    quiet_timeout=0.5,
                    scan_timeout=3,
                    query_timeout=0.7,
                    query_attempts=1,
                    enrich=True,
                    conditions=False,
                ),
                progress=progress,
            )
            .run()
            .to_dict()
        )
    finally:
        bus.shutdown()


def module_seed(row: dict) -> tuple[dict | None, dict, list[str]]:  # noqa: PLR0912 - Each revision has distinct read-only proposals.
    """Prepare supported, initially inactive proposals from authoritative metadata."""
    address = row.get("effective_address")
    if address is None:
        return None, {}, ["Brak potwierdzonego adresu CAN. Ponów wyszukiwanie."]
    seed = {
        "can_id": address,
        "model": row["model"],
        "pcb": row["pcb"],
        "sw_version": row["software"],
        "name": (
            row.get("name") or f"{row.get('model_name') or 'Moduł'} {address:08X}"
        ).strip(),
    }
    if "protocol" in DeviceCfg.model_fields and row.get("protocol") is not None:
        seed["protocol"] = row["protocol"]
    try:
        Config.model_validate({"devices": [seed]})
    except ValueError:
        return None, {}, ["Ten model nie jest jeszcze obsługiwany przez aioampio."]
    counts = row.get("counts") or {}
    functions = {f["id"]: f["count"] for f in row.get("supported_functions") or []}
    limits = {
        "flags": min(functions.get(3, functions.get(37, counts.get("flags", 32))), 32)
    }
    notes = []
    model = row["model"]
    telemetry = telemetry_slots(seed)
    limits.update(profile_limits(seed, counts))
    if known_profile(seed) and model == MOTOR_MODEL:
        notes.append(
            "Wybierz funkcję każdego napędu i włącz lamele tylko tam, gdzie są "
            "używane. Profil nie zmienia ustawień sprzętu."
        )
    elif known_profile(seed) and model == RGBW_MODEL:
        notes.append(
            "Profil RGBW udostępnia jedno światło z kanałami R/G/B/W. "
            "Nie wykrywa sposobu podłączenia taśmy."
        )
    profile = PROFILES.get(model)
    if profile and row["pcb"] in profile[0]:
        maximum = profile[1]
        reported = counts.get(
            "binary_outputs" if model == MREL_MODEL else "analog_outputs"
        )
        limits["outputs"] = min(maximum, reported) if reported else maximum
        if not reported:
            notes.append(
                "Liczba wyjść pochodzi z profilu tej rewizji, nie z odczytu kanałów."
            )
    if telemetry:
        for kind, resource in telemetry.values():
            seed.setdefault(kind, []).append(resource)
        notes.append(
            "Profil pomiarowy: wybierz potrzebne pomiary i statusy. "
            "Nie zmienia ustawień urządzenia."
        )
        if model == METEO_MODEL:
            notes.append(
                "Profil starszej stacji obejmuje temperaturę, światło i wiatr. "
                "Deszcz jest odczytywany według profilu tej wersji. "
                "Inne pomiary wymagają potwierdzenia."
            )
    elif model == MSENS_MODEL:
        # Info3's temperature_count is not a list of MSENS measurement types.
        notes.append(
            "Wybierz pomiary obecne w Twojej wersji MSENS. "
            "Lista jest propozycją profilu, nie potwierdzeniem wyposażenia."
        )
        seed["sensors"] = [
            {
                "id": "temperature1",
                "name": "Temperatura",
                "states": ["temperature.1"],
                "device_class": "temperature",
            },
            {
                "id": "humidity1",
                "name": "Wilgotność",
                "states": ["s16b.1"],
                "device_class": "humidity",
            },
            {
                "id": "rap1",
                "name": "Ciśnienie względne",
                "states": ["s16b.3"],
                "device_class": "atmospheric_pressure",
            },
        ]
    elif model != MRT_MODEL:
        seed["binary_sensors"] = [
            {"id": f"input{n}", "name": f"Wejście {n}", "states": [f"binout.{n}"]}
            for n in range(1, min(counts.get("binary_inputs", 0), 24) + 1)
        ]
    if model == MCOM_MODEL and functions.get(79, 0):
        seed["texts"] = [
            {
                "id": "text1",
                "name": "Status ostatniej komendy",
                "states": ["response.1"],
            }
        ]
    if model in TOUCH_FIELD_COUNTS:
        fields = TOUCH_FIELD_COUNTS[model]
        seed.pop("binary_sensors", None)
        seed["touch_buttons"] = [
            {"id": f"button{n}", "name": f"Przycisk {n}", "states": [f"binout.{n}"]}
            for n in range(1, fields + 1)
        ]
    elif (
        not telemetry
        and model not in (MSENS_MODEL, MRT_MODEL, MCOM_MODEL)
        and not any(k in limits for k in ("outputs", "motors", "rgbw"))
    ):
        notes.append(NO_OUTPUT_PROFILE_NOTE)
    Config.model_validate({"devices": [seed]})
    return seed, limits, notes


def manager(hass: HomeAssistant) -> DiscoveryManager:
    """Return the panel's shared scanner/catalogue state."""
    if DATA_KEY not in hass.data:
        hass.data[DATA_KEY] = DiscoveryManager(hass)
    return hass.data[DATA_KEY]


class DiscoveryManager:
    """Keep scans explicit, serialized, cancellable, and separate from HA config."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize optional dependency state and private inventory storage."""
        self.hass = hass
        self.available = False
        self.jobs = {}
        self.catalogues = {}
        self.network_lock = asyncio.Lock()
        self.store = Store(
            hass,
            1,
            "ampio_panel.discovery",
            private=True,
            atomic_writes=True,
            serialize_in_event_loop=False,
        )

    async def setup(self) -> None:
        """Check the optional package and restore metadata, without scanning."""
        self.available = await self.hass.async_add_executor_job(discovery_available)
        self.catalogues = await self.store.async_load() or {}

    def status(self, entry: ConfigEntry) -> dict:
        """Return a safe projection; never expose raw query logs or credentials."""
        job = self.jobs.get(entry.entry_id, {})
        catalogue = self.catalogues.get(entry.entry_id, {})
        matching = bool(catalogue) and catalogue.get(
            "connection"
        ) == connection_revision(entry)
        configured = {
            d["can_id"]: d for d in entry.data.get(CONF_CONFIG, {}).get("devices", [])
        }
        foreign_ids = {
            d["can_id"]
            for other in self.hass.config_entries.async_entries(DOMAIN)
            if other.entry_id != entry.entry_id
            for d in other.data.get(CONF_CONFIG, {}).get("devices", [])
        }
        rows = []
        for item in catalogue.get("modules", []) if matching else []:
            row = deepcopy(item)
            row["notes"] = [
                NO_OUTPUT_PROFILE_NOTE if n == LEGACY_NO_OUTPUT_PROFILE_NOTE else n
                for n in row["notes"]
            ]
            if row.get("configuration") is not None:
                special = profile_limits(row["configuration"], row.get("counts") or {})
                row["limits"].update(special)
                if special:
                    row["notes"] = [
                        n for n in row["notes"] if n != NO_OUTPUT_PROFILE_NOTE
                    ]
            existing = configured.get(row["can_id"]) or configured.get(
                row["factory_id"]
            )
            row["configured"] = existing is not None
            row["configured_key"] = f"{existing['can_id']:08x}" if existing else None
            # Older inventories did not distinguish a read name from a fallback.
            name = row.get("name", "").strip()
            row["name_read"] = row.get(
                "name_read", bool(name and name != f"Moduł {row['factory_id']:08X}")
            )
            row["differences"] = []
            if (
                existing
                and row["name_read"]
                and name
                and name != existing["name"].strip()
            ):
                row["differences"].append(
                    {
                        "field": "name",
                        "configured": existing["name"],
                        "discovered": name,
                    }
                )
            row["can_use_name"] = bool(
                existing
                and row["differences"]
                and existing["model"] == row["model"]
                and len(
                    {
                        address
                        for address in (row["can_id"], row["factory_id"])
                        if address in configured
                    }
                )
                == 1
            )
            if not existing and row["can_id"] in foreign_ids:
                row["configuration"] = None
                row["notes"].append(
                    "Ten adres CAN jest już przypisany do innego połączenia Ampio w HA."
                )
            if existing and existing["model"] != row["model"]:
                row["notes"].append(
                    "Odczytany model różni się od "
                    "konfiguracji HA. Nie zmieniono istniejącego modułu."
                )
            rows.append(row)
        # A duplicate effective/factory address is unsafe even when names agree.
        for row in rows:
            if row["configured"]:
                row["can_use_name"] &= (
                    sum(r["configured_key"] == row["configured_key"] for r in rows) == 1
                )
        return {
            "available": self.available,
            "state": job.get("state", "idle"),
            "progress": job.get("progress", ""),
            "error": job.get("error"),
            "scanned_at": catalogue.get("scanned_at") if matching else None,
            "modules": rows,
            "warnings": catalogue.get("warnings", []) if matching else [],
            "new_count": sum(not r["configured"] for r in rows),
            "changed_count": sum(bool(r["differences"]) for r in rows),
        }

    async def start(self, entry: ConfigEntry) -> dict:
        """Start at most one scan; normal MQTT bridge remains connected."""
        if not self.available:
            _fail("Zainstalowana biblioteka aioampio nie obsługuje discovery.")
        if (
            self.network_lock.locked()
            or transactions(self.hass).busy(entry.entry_id)
            or entry.setup_lock.locked()
        ):
            _fail(
                "Trwa wyszukiwanie lub operacja "
                "konfiguracji. Poczekaj na jej zakończenie."
            )
        runtime = getattr(entry, "runtime_data", None)
        if not runtime or not runtime.api.connected:
            _fail("Najpierw przywróć połączenie integracji Ampio.")
        # Acquire before scheduling so two simultaneous requests cannot both start.
        await self.network_lock.acquire()
        lock = transactions(self.hass).locks.setdefault(entry.entry_id, asyncio.Lock())
        await lock.acquire()
        job = {
            "id": uuid4().hex,
            "state": "running",
            "progress": "Łączenie ze skanerem…",
            "stop": threading.Event(),
        }
        self.jobs[entry.entry_id] = job
        job["task"] = self.hass.async_create_background_task(
            self._run(entry, job, lock), "Ampio module discovery"
        )
        return self.status(entry)

    def cancel(self, entry: ConfigEntry) -> dict:
        """Cancel queries cooperatively; do not cancel an executor future alone."""
        job = self.jobs.get(entry.entry_id)
        if job and job["state"] == "running":
            job["stop"].set()
            job["progress"] = "Zatrzymywanie wyszukiwania…"
        return self.status(entry)

    async def _run(self, entry: ConfigEntry, job: dict, lock: asyncio.Lock) -> None:
        before = entry_revision(entry)
        connection = connection_revision(entry)
        try:

            def progress(message: str) -> None:
                message = (
                    message.replace("Read metadata: ", "Odczyt modułu CAN 0x")
                    .replace("Scan ", "Etap ")
                    .replace(": new", ": nowy protokół")
                    .replace(": legacy", ": starszy protokół")
                    .replace("discovery replies", "odpowiedzi discovery")
                    .replace("modules", "modułów")
                    .replace("CAN frames", "ramek CAN")
                )
                self.hass.loop.call_soon_threadsafe(job.update, {"progress": message})

            work = self.hass.async_add_executor_job(
                scan_connection, deepcopy(dict(entry.data)), job["stop"], progress
            )
            try:
                result = await asyncio.shield(work)
            except asyncio.CancelledError:
                job["stop"].set()
                with suppress(Exception):
                    await asyncio.shield(work)
                raise
            if job["stop"].is_set():
                raise ScanCancelledError  # noqa: TRY301 - Cooperative worker cancellation.
            if entry_revision(entry) != before:
                _fail("Konfiguracja połączenia zmieniła się. Ponów wyszukiwanie.")
            rows = []
            seen = set()
            for item in result["modules"][:MAX_MODULES]:
                seed, limits, notes = module_seed(item)
                address = item.get("effective_address")
                if address in seen:
                    seed = None
                    notes.append(
                        "Kilka modułów zgłasza ten sam adres CAN. Sprawdź adresację."
                    )
                    for prior in rows:
                        if prior["can_id"] == address:
                            prior["configuration"] = None
                            prior["notes"].append(
                                "Kilka modułów zgłasza ten sam adres CAN. "
                                "Sprawdź adresację."
                            )
                seen.add(address)
                rows.append(
                    {
                        "discovery_id": revision(
                            {
                                "connection": connection,
                                "seed": seed,
                                "factory_id": item["factory_id"],
                            }
                        ),
                        "factory_id": item["factory_id"],
                        "can_id": address,
                        "model": item["model"],
                        "model_name": item.get("model_name"),
                        "pcb": item["pcb"],
                        "protocol": item.get("protocol"),
                        "software": item["software"],
                        "name": item.get("name") or f"Moduł {item['factory_id']:08X}",
                        "name_read": bool((item.get("name") or "").strip()),
                        "counts": item.get("counts"),
                        "limits": limits,
                        "configuration": seed,
                        "notes": notes + item.get("warnings", []),
                    }
                )
            catalogue = {
                "connection": connection,
                "scanned_at": dt_util.utcnow().isoformat(),
                "modules": rows,
                "warnings": result.get("warnings", []),
            }
            replacement = {**self.catalogues, entry.entry_id: catalogue}
            await self.store.async_save(deepcopy(replacement))
            self.catalogues = replacement
            job.update(state="complete", progress=f"Zakończono: {len(rows)} modułów.")
        except ScanCancelledError:
            job.update(
                state="cancelled",
                progress="Wyszukiwanie zatrzymane. "
                "Poprzednie wyniki zostały zachowane.",
            )
        except Exception as err:  # noqa: BLE001 - Return no transport credential details.
            message = (
                str(err)
                if isinstance(err, DiscoveryError)
                else (
                    "Nie udało się odczytać modułów. "
                    "Sprawdź połączenie i ponów wyszukiwanie."
                )
            )
            job.update(
                state="error",
                error=message,
                progress="Wyszukiwanie nie zostało zakończone.",
            )
        finally:
            lock.release()
            self.network_lock.release()

    def additions(self, entry: ConfigEntry, project: dict) -> list[dict]:
        """Resolve only server-discovered module seeds, never browser definitions."""
        known = {
            f"{d['can_id']:08x}": d for d in entry.data[CONF_CONFIG].get("devices", [])
        }
        candidates = {
            r["discovery_id"]: r
            for r in self.status(entry)["modules"]
            if r["configuration"] is not None
        }
        additions = []
        for module in (
            project.get("modules", [])
            if isinstance(project.get("modules"), list)
            else []
        ):
            if not isinstance(module, dict):
                continue
            if module.get("key") in known and not module.get("discoveryId"):
                continue
            candidate = candidates.get(module.get("discoveryId"))
            if candidate is None or module.get("key") != f"{candidate['can_id']:08x}":
                _fail(
                    "Nowy moduł nie odpowiada wynikom wyszukiwania. "
                    "Wyszukaj go ponownie i dodaj do szkicu."
                )
            if (existing := known.get(module.get("key"))) is not None and (
                existing["model"] != candidate["model"]
                or existing.get("pcb", 0) != candidate["pcb"]
            ):
                _fail("Profil odczytanego modułu nie odpowiada konfiguracji HA.")
            additions.append(deepcopy(candidate))
        return additions
