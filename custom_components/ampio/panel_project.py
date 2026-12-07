"""Compile a browser draft into validated aioampio YAML without physical I/O."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Literal, Never

import yaml
from aioampio.models.config import Config
from pydantic import BaseModel, ConfigDict, Field

from .event_config import MOTION_EVENT
from .exposure import library_configuration
from .locations import location_changes
from .native_event_config import (
    NativeEventConfig,
    compile_native_events,
    native_event_definitions,
)
from .panel_environment import telemetry_matches, telemetry_slots
from .panel_inputs import input_binding, input_events_supported
from .panel_locations import with_locations
from .panel_specialized import (
    MAX_MOTORS,
    MOTOR_MODEL,
    RGBW_MODEL,
    known_profile,
    motor_available,
    motor_slot,
    motor_states,
    physical_controls,
)
from .panel_touch import TOUCH_FIELD_COUNTS, TOUCH_SLOTS, slot_available, slot_resource
from .utils import qualified_resource_id as resource_id
from .virtual_device_config import (
    VirtualDeviceConfig,
    compile_virtual_devices,
    virtual_device_changes,
)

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
PROFILES = {4: ([5, 7], 8), 5: ([2], 8), 17: ([3, 8], 16), 26: ([2], 4)}
ROLE_KINDS = {
    "light": "lights",
    "dimmable_light": "lights",
    "switch": "switches",
    "binary_sensor": "binary_sensors",
}
MREL_MODEL = 4
MRT_MODEL = 22
MCOM_MODEL = 25
MAX_FLAGS = 32
MAX_HEATING_ZONES = 16
MAX_ALARM_ZONES = 8
ALARM_STATES = ("armed", "arming", "arming_10s", "breached", "alarm")


def _invalid(message: str) -> Never:
    raise ValueError(message)


class DraftResource(BaseModel):
    """Only editable values and source references are consumed from a draft."""

    model_config = ConfigDict(extra="ignore", strict=True)
    key: str = Field(max_length=512)
    name: str = Field(max_length=512)
    area: str = Field(default="", max_length=256)
    enabled: bool = True
    nativeId: str | None = Field(default=None, max_length=256)  # noqa: N815
    sourceKind: str | None = None  # noqa: N815
    role: str = ""
    number: int = 0
    deviceClass: str | None = Field(default=None, max_length=128)  # noqa: N815
    min: float | None = None
    max: float | None = None
    tilt: bool | None = None
    inputMode: Literal["binary_sensor", "touch_button"] | None = None  # noqa: N815
    longPressMs: int | None = Field(default=None, ge=1, le=60000)  # noqa: N815
    doublePressMs: int | None = Field(default=None, ge=1, le=5000)  # noqa: N815
    motionEvent: bool | None = None  # noqa: N815


class DraftGroup(BaseModel):
    """A group's physical members refer to validated draft row keys."""

    model_config = ConfigDict(extra="ignore", strict=True)
    key: str = Field(max_length=512)
    id: str = Field(min_length=1, max_length=256)
    name: str = Field(max_length=512)
    area: str = Field(default="", max_length=256)
    enabled: bool = True
    members: list[str] = Field(max_length=256)


class DraftSatel(BaseModel):
    """Satel slots use server-generated feedback mappings."""

    model_config = ConfigDict(extra="ignore", strict=True)
    zones: list[DraftResource] = Field(max_length=8)
    status: DraftResource


class DraftModule(BaseModel):
    """Module model, firmware, and capabilities always come from the source."""

    model_config = ConfigDict(extra="ignore", strict=True)
    key: str = Field(pattern=r"^[0-9a-f]{8}$")
    name: str = Field(min_length=1, max_length=512)
    area: str = Field(default="", max_length=256)
    rows: list[DraftResource] = Field(max_length=512)
    flags: list[DraftResource] = Field(default_factory=list, max_length=128)
    groups: list[DraftGroup] = Field(default_factory=list, max_length=128)
    satel: DraftSatel | None = None


class DraftProject(BaseModel):
    """Bound the admin-only, read-only compilation request."""

    model_config = ConfigDict(extra="ignore", strict=True)
    version: Literal[1]
    modules: list[DraftModule] = Field(max_length=256)
    nativeEvents: list[NativeEventConfig] | None = Field(default=None, max_length=256)  # noqa: N815
    virtual_devices: list[VirtualDeviceConfig] | None = Field(
        default=None, max_length=64, alias="virtualDevices"
    )


def _states(resource: dict) -> list[str]:
    states = resource.get("states", [])
    return [
        s.strip().lower() for s in ([states] if isinstance(states, str) else states)
    ]


def _index(identifier: str) -> int:
    match = re.search(r"(\d+)$", identifier)
    return int(match[1]) if match else 0


def _set_area(target: dict, area: str) -> None:
    if (target.get("area") or "") != area:
        if area:
            target["area"] = area
        else:
            target.pop("area", None)


def _metadata(source: dict, draft: DraftResource | DraftGroup, kind: str) -> dict:  # noqa: PLR0912 - Platform metadata has distinct optional fields.
    result = deepcopy(source)
    if draft.enabled:
        result.pop("ha_enabled", None)
    else:
        result["ha_enabled"] = False
    if draft.enabled and not draft.name.strip():
        _invalid(f"Wpisz nazwę funkcji {draft.key}.")
    result["name"] = draft.name
    _set_area(result, draft.area)
    if (
        kind in ("sensors", "binary_sensors", "covers")
        and draft.deviceClass is not None
        and (result.get("device_class") or "") != draft.deviceClass
    ):
        if draft.deviceClass:
            result["device_class"] = draft.deviceClass
        else:
            result.pop("device_class", None)
    if kind == "climates":
        for field, value, default in (
            ("min_temperature", draft.min, 7),
            ("max_temperature", draft.max, 35),
        ):
            if value is not None and value != source.get(field, default):
                result[field] = value
    if kind == "touch_buttons":
        for field, value, default in (
            ("long_press_ms", draft.longPressMs, 800),
            ("double_press_ms", draft.doublePressMs, 400),
        ):
            if value is not None and value != source.get(field, default):
                result[field] = value
    if (
        kind == "binary_sensors"
        and draft.motionEvent is not None
        and draft.motionEvent != bool(source.get(MOTION_EVENT))
    ):
        if draft.motionEvent:
            result[MOTION_EVENT] = True
        else:
            result.pop(MOTION_EVENT, None)
    return result


class _ModuleCompiler:
    """Preserve unedited source definitions and validate each editable binding."""

    def __init__(
        self,
        source: dict,
        draft: DraftModule,
        limits: dict | None = None,
        configured: dict | None = None,
    ) -> None:
        self.source, self.draft = source, draft
        self.result = deepcopy(source)
        self.can_id = source["can_id"]
        self.model = source["model"]
        profile = PROFILES.get(self.model)
        self.outputs = (
            profile[1] if profile and source.get("pcb", 0) in profile[0] else 0
        )
        self.limits = limits or {}
        self.configured = {
            (kind, r["id"])
            for kind in RESOURCE_KINDS
            for r in (configured if configured is not None else source).get(kind, [])
        }
        self.resources = {
            (kind, r["id"]): r for kind in RESOURCE_KINDS for r in source.get(kind, [])
        }
        self.used_ids = {
            resource_id(
                f"light_group_{rid}" if kind == "light_groups" else rid, self.can_id
            )
            for kind, rid in self.resources
        }
        self.patches: dict[tuple[str, str], tuple[str, dict | None]] = {}
        self.created: list[tuple[str, dict]] = []
        self.row_ids: dict[str, tuple[str, str] | None] = {}

    def _find(self, kind: str, identifier: str | None) -> dict:
        resource = self.resources.get((kind, identifier))
        if resource is None:
            _invalid(
                f"Nieznana funkcja w module {self.can_id:08X}: {kind}/{identifier}."
            )
        return resource

    def _allocate(self, stem: str, number: int) -> str:
        # Controller commands extract the trailing number. Never append _2 etc.
        attempt = 0
        while True:
            prefix = (
                "" if attempt == 0 else "panel_" if attempt == 1 else f"panel{attempt}_"
            )
            identifier = f"{prefix}{stem}{number}"
            qualified = resource_id(identifier, self.can_id)
            if qualified not in self.used_ids:
                self.used_ids.add(qualified)
                return identifier
            attempt += 1

    def _patch(
        self, kind: str, source: dict, target_kind: str, target: dict | None
    ) -> None:
        key = (kind, source["id"])
        previous = self.patches.get(key)
        if previous is None:
            self.patches[key] = (target_kind, target)
            return
        previous_kind, previous_value = previous
        if previous_kind != target_kind or (previous_value is None) != (target is None):
            _invalid(f"Sprzeczne zmiany wspólnej funkcji {source['name']}.")
        if target is None:
            return
        # Multiple protected output slots may point at one custom resource.
        for field in set(source) | set(target):
            if source.get(field) == target.get(field):
                continue
            if previous_value.get(field) not in (source.get(field), target.get(field)):
                _invalid(f"Sprzeczne zmiany wspólnej funkcji {source['name']}.")
            if field in target:
                previous_value[field] = target[field]
            else:
                previous_value.pop(field, None)

    def _store(
        self, draft: DraftResource, kind: str, source: dict | None, target: dict
    ) -> None:
        active = draft.enabled and draft.role != "none"
        retained = (
            source is not None
            and (draft.sourceKind or kind, source["id"]) in self.configured
        )
        if not active:
            target["ha_enabled"] = False
        if source is not None:
            self._patch(
                draft.sourceKind or kind,
                source,
                kind,
                target if active or retained else None,
            )
        elif active:
            self.created.append((kind, target))
        self.row_ids[draft.key] = (kind, target["id"]) if active or retained else None

    def _canonical_role(self, kind: str, source: dict, number: int) -> str:
        states = set(_states(source))
        relay = {f"binout.{24 + number}"}
        if kind == "binary_sensors" and states == relay:
            return "binary_sensor"
        if (
            kind == "switches"
            and self.model == MREL_MODEL
            and states == relay
            and "flag" not in source["id"].lower()
        ):
            return "switch"
        if (
            kind == "lights"
            and not source.get("color")
            and _index(source["id"]) == number
        ):
            if states == relay and not source.get("dimming"):
                return "light"
            if self.model != MREL_MODEL and states in (
                {f"aout.{number}"},
                {f"aout.{number}", *relay},
            ):
                return "dimmable_light"
        return "custom"

    def _output(self, row: DraftResource, number: int) -> None:
        if not 1 <= number <= self.outputs:
            _invalid("Nieobsługiwany numer wyjścia lub rewizja modułu.")
        kind = row.sourceKind
        source = self._find(kind, row.nativeId) if row.nativeId else None
        if source is None and (not row.enabled or row.role == "none"):
            self.row_ids[row.key] = None
            return
        if source is None and number > self.limits.get("outputs", self.outputs):
            _invalid("Numer wyjścia przekracza zakres odczytany z modułu.")
        original_role = self._canonical_role(kind, source, number) if source else "none"
        if original_role == "custom":
            claimed = _index(source["id"]) == number or any(
                s in (f"binout.{24 + number}", f"aout.{number}")
                for s in _states(source)
            )
            if row.role != "custom" or not claimed:
                _invalid("Zachowaj niestandardowe mapowanie wyjścia.")
            self._store(row, kind, source, _metadata(source, row, kind))
            return
        allowed = {
            "none",
            "light",
            "binary_sensor",
            "switch" if self.model == MREL_MODEL else "dimmable_light",
        }
        if row.role not in allowed:
            _invalid("Wybierz funkcję obsługiwaną przez to wyjście.")
        target_kind = ROLE_KINDS.get(row.role, kind or "lights")
        if source and row.role in (original_role, "none"):
            target = _metadata(source, row, target_kind)
        else:
            identifier = (
                source["id"]
                if source
                else self._allocate(
                    "switch"
                    if row.role == "switch"
                    else "output_sensor"
                    if row.role == "binary_sensor"
                    else "light",
                    number,
                )
            )
            # Never repurpose a flag's command path as an ordinary output.
            if row.role == "switch" and (
                "flag" in identifier.lower() or _index(identifier) != number
            ):
                _invalid(
                    "Identyfikator nie pozwala bezpiecznie zmienić funkcji wyjścia."
                )
            if row.role in ("light", "dimmable_light") and _index(identifier) != number:
                _invalid("Identyfikator nie pasuje do numeru sterowanego wyjścia.")
            states = [f"binout.{24 + number}"]
            if row.role == "dimmable_light":
                states.insert(0, f"aout.{number}")
            target = _metadata(
                {"id": identifier, "name": row.name, "states": states}, row, target_kind
            )
        self._store(row, target_kind, source, target)

    def _row(self, row: DraftResource) -> None:  # noqa: PLR0911, PLR0912 - Distinct resource profiles.
        if row.key.startswith("telemetry/"):
            self._telemetry(row)
            return
        panel_slot = re.fullmatch(r"(touch|symbol|status|buzzer)-(\d+)", row.key)
        if panel_slot:
            self._touch_slot(row, panel_slot[1], int(panel_slot[2]))
            return
        motor = re.fullmatch(r"motor-(\d+)", row.key)
        if motor:
            self._motor(row, int(motor[1]))
            return
        if row.key == "rgbw-1":
            if (
                self.model != RGBW_MODEL
                or not known_profile(self.source)
                or physical_controls(self.source)
                or not self.limits.get("rgbw", 1)
                or row.nativeId is not None
                or row.role != "rgbw_light"
                or row.number != 1
            ):
                _invalid("Ten moduł nie pozwala dodać proponowanego światła RGBW.")
            if row.enabled:
                target = {
                    "id": self._allocate("light", 1),
                    "name": row.name,
                    "states": ["rgb.1", *[f"binout.{n}" for n in range(25, 29)]],
                }
                self._store(row, "lights", None, _metadata(target, row, "lights"))
            return
        output = re.fullmatch(r"output-(\d+)", row.key)
        if output:
            self._output(row, int(output[1]))
            return
        if row.key.startswith("zone-") and self.model == MRT_MODEL:
            if row.nativeId:
                source = self._find("climates", row.nativeId)
            else:
                number = int(row.key.removeprefix("zone-"))
                if not 1 <= number <= MAX_HEATING_ZONES:
                    _invalid("Strefa ogrzewania musi mieć numer od 1 do 16.")
                source = None
                if not row.enabled:
                    self.row_ids[row.key] = None
                    return
            row.sourceKind = "climates"
            target = _metadata(
                source
                or {
                    "id": self._allocate("climate", number),
                    "name": row.name,
                    "states": [f"heating.{number}", f"zone.{number}"],
                },
                row,
                "climates",
            )
            self._store(row, "climates", source, target)
            return
        kind = row.sourceKind
        if (
            kind not in RESOURCE_KINDS
            or kind == "light_groups"
            or row.key != f"{kind}/{row.nativeId}"
        ):
            _invalid(f"Nieprawidłowe powiązanie funkcji {row.key}.")
        source = self._find(kind, row.nativeId)
        if row.inputMode is not None:
            self._input_mode(row, kind, source)
            return
        if self.model == MOTOR_MODEL and row.tilt is not None:
            number = motor_slot(kind, source)
            if number is None:
                _invalid("Zachowaj niestandardowe mapowanie napędu.")
            self._motor(row, number, source)
            return
        self._store(row, kind, source, _metadata(source, row, kind))

    def _telemetry(self, row: DraftResource) -> None:
        slot = telemetry_slots(self.source).get(row.key.removeprefix("telemetry/"))
        if slot is None:
            _invalid("Ten moduł nie obsługuje wybranego pomiaru lub statusu.")
        kind, template = slot
        role = "sensor" if kind == "sensors" else "binary_sensor"
        if row.sourceKind != kind or row.role != role:
            _invalid("Pomiar i status diagnostyczny muszą pozostać tylko do odczytu.")
        source = self._find(kind, row.nativeId) if row.nativeId else None
        if source is not None:
            if not telemetry_matches(source, template):
                _invalid("Zachowaj istniejące mapowanie i skalowanie pomiaru.")
            target = source
        else:
            if not row.enabled:
                return
            if any(
                set(_states(resource)) & set(template["states"])
                for resource in self.resources.values()
            ):
                _invalid("Kanał jest już używany przez istniejącą konfigurację.")
            target = deepcopy(template)
            number = int(row.key.rsplit("-", 1)[1])
            target["id"] = self._allocate(template["id"].rstrip("0123456789"), number)
        self._store(row, kind, source, _metadata(target, row, kind))

    def _input_mode(self, row: DraftResource, kind: str, source: dict) -> None:
        binding = input_binding(self.model, kind, source)
        if binding is None:
            _invalid(
                "Typ przycisku można wybrać tylko dla pojedynczego wejścia binarnego."
            )
        target_kind = (
            "touch_buttons" if row.inputMode == "touch_button" else "binary_sensors"
        )
        if target_kind == kind:
            self._store(row, kind, source, _metadata(source, row, kind))
            return
        if not input_events_supported():
            _invalid(
                "Zainstalowana biblioteka aioampio nie obsługuje jeszcze "
                "zdarzeń ze zwykłych wejść."
            )
        if target_kind == "touch_buttons" and any(
            input_binding(self.model, target_kind, item) == binding
            for item in self.source.get(target_kind, [])
        ):
            _invalid("Dla tego wejścia istnieje już encja zdarzeń przycisku.")
        target = {
            key: deepcopy(source[key])
            for key in ("id", "name", "states", "area")
            if key in source
        }
        if target_kind == "binary_sensors" and row.deviceClass:
            target["device_class"] = row.deviceClass
        self._store(row, target_kind, source, _metadata(target, row, target_kind))

    def _touch_slot(self, row: DraftResource, slot: str, number: int) -> None:
        count = TOUCH_FIELD_COUNTS.get(self.model, 0)
        kind, role = TOUCH_SLOTS[slot]
        if (
            not count
            or row.nativeId is not None
            or row.number != number
            or row.role != role
            or (number != 0 if slot == "buzzer" else not 1 <= number <= count)
            or slot_resource(self.source, slot, number) is not None
        ):
            _invalid("Nieprawidłowe lub zajęte pole panelu M-DOT.")
        if not row.enabled:
            return
        if not slot_available(self.model, slot):
            _invalid(
                "Nie znamy komend sterowania podświetleniem, diodami stanu "
                "ani sygnalizatorem tej wersji M-DOT-15. "
                "Możesz konfigurować przyciski i zachować istniejące wpisy."
            )
        target = {
            "id": self._allocate("button" if slot == "touch" else slot, number or 1),
            "name": row.name,
        }
        if slot == "touch":
            target["states"] = [f"binout.{number}"]
        elif slot != "buzzer":
            target.update(
                field=number, surface="backlight" if slot == "symbol" else "status"
            )
        self._store(row, kind, None, _metadata(target, row, kind))

    def _motor(
        self, row: DraftResource, number: int, source: dict | None = None
    ) -> None:
        if (
            self.model != MOTOR_MODEL
            or not known_profile(self.source)
            or not 1 <= number <= MAX_MOTORS
            or row.number != number
            or (
                source is None
                and (
                    row.nativeId is not None
                    or number > self.limits.get("motors", MAX_MOTORS)
                )
            )
            or not motor_available(self.source, number, source)
        ):
            _invalid(
                "Napęd ma niestandardowe lub współdzielone mapowanie "
                "albo przekracza zakres modułu."
            )
        if row.role not in ("cover", "valve") or (row.role == "valve" and row.tilt):
            _invalid("Wybierz roletę lub zawór; lamele są dostępne tylko dla rolety.")
        kind = "covers" if row.role == "cover" else "valves"
        if source is None and not row.enabled:
            return
        target = _metadata(
            source or {"id": self._allocate(row.role, number), "name": row.name},
            row,
            kind,
        )
        if (
            source is None
            or kind != row.sourceKind
            or bool(row.tilt) != (f"aout.{number + 6}" in _states(source))
        ):
            target["states"] = motor_states(number, tilt=bool(row.tilt))
        if source and kind != row.sourceKind:
            target.pop("platform", None)
        if kind == "valves":
            target.pop("device_class", None)
        self._store(row, kind, source, target)

    def _flag(self, flag: DraftResource) -> None:
        if flag.role not in ("switch", "binary_sensor"):
            _invalid("Wybierz typ flagi: czujnik binarny lub przełącznik.")
        kind = ROLE_KINDS[flag.role]
        source = None
        if flag.nativeId:
            source_kind = flag.key.split("/", 1)[0]
            if source_kind not in ("switches", "binary_sensors"):
                _invalid("Nieprawidłowy typ źródłowy flagi.")
            source = self._find(source_kind, flag.nativeId)
            if _states(source) != [f"flag.{flag.number}"]:
                _invalid("Zachowaj numer i powiązanie istniejącej flagi.")
            flag.sourceKind = source_kind
            if kind != source_kind and (
                not 1 <= flag.number <= MAX_FLAGS
                or (
                    "flag" not in source["id"].lower()
                    or _index(source["id"]) != flag.number
                )
            ):
                _invalid("Zachowaj niestandardowe mapowanie flagi.")
        elif not 1 <= flag.number <= MAX_FLAGS:
            _invalid("Nowa flaga musi mieć numer od 1 do 32.")
        if source is None and flag.number > self.limits.get("flags", MAX_FLAGS):
            _invalid("Numer flagi przekracza zakres odczytany z modułu.")
        if source and kind == flag.sourceKind:
            target = _metadata(source, flag, kind)
        else:
            identifier = (
                source["id"]
                if source
                else self._allocate(
                    "flag" if flag.role == "switch" else "flag_sensor",
                    flag.number,
                )
            )
            if flag.role == "switch" and (
                "flag" not in identifier.lower() or _index(identifier) != flag.number
            ):
                _invalid("Identyfikator nie pasuje do sterowanej flagi.")
            target = _metadata(
                {
                    "id": identifier,
                    "name": flag.name,
                    "states": [f"flag.{flag.number}"],
                },
                flag,
                kind,
            )
        self._store(flag, kind, source, target)

    def _satel(self) -> None:
        if self.draft.satel is None:
            return
        if self.model != MCOM_MODEL or not (
            self.source.get("alarm_control_panels")
            or any(_states(r) == ["response.1"] for r in self.source.get("texts", []))
        ):
            _invalid("Moduł nie ma profilu Satel.")
        seen = set()
        for zone in self.draft.satel.zones:
            if zone.number in seen or not 1 <= zone.number <= MAX_ALARM_ZONES:
                _invalid("Numery stref alarmowych muszą być unikalne, od 1 do 8.")
            seen.add(zone.number)
            source = (
                self._find("alarm_control_panels", zone.nativeId)
                if zone.nativeId
                else None
            )
            states = [f"{prefix}.{zone.number}" for prefix in ALARM_STATES]
            if source and set(_states(source)) != set(states):
                _invalid("Zachowaj powiązania istniejącej strefy alarmowej.")
            if source is None and not zone.enabled:
                continue
            if source is None and any(
                f"armed.{zone.number}" in _states(r)
                for r in self.source.get("alarm_control_panels", [])
            ):
                _invalid("Strefa ma istniejące niestandardowe powiązanie.")
            zone.sourceKind = "alarm_control_panels"
            target = _metadata(
                source
                or {
                    "id": self._allocate("zone", zone.number),
                    "name": zone.name,
                    "states": states,
                },
                zone,
                "alarm_control_panels",
            )
            self._store(zone, "alarm_control_panels", source, target)
        status = self.draft.satel.status
        source = self._find("texts", status.nativeId) if status.nativeId else None
        if source and _states(source) != ["response.1"]:
            _invalid("Zachowaj tekstowe powiązanie statusu komendy.")
        if source is not None or status.enabled:
            status.sourceKind = "texts"
            target = _metadata(
                source
                or {
                    "id": self._allocate("text", 1),
                    "name": status.name,
                    "states": ["response.1"],
                },
                status,
                "texts",
            )
            self._store(status, "texts", source, target)

    def _groups(self) -> None:
        seen = set()
        for group in self.draft.groups:
            if group.id in seen:
                _invalid("Powielony identyfikator grupy.")
            seen.add(group.id)
            source = self.resources.get(("light_groups", group.id))
            if source is None and not group.enabled:
                continue
            target = _metadata(
                source or {"id": group.id, "name": group.name}, group, "light_groups"
            )
            if self.outputs and self.model in (4, 17):
                members = [self.row_ids.get(key) for key in group.members]
                if group.enabled and (
                    not members or any(m is None or m[0] != "lights" for m in members)
                ):
                    _invalid(f"{group.name}: grupa wymaga udostępnionych świateł.")
                if group.enabled:
                    identifiers = [m[1] for m in members]
                    # Preserve qualified source references if membership did not change.
                    if {resource_id(m, self.can_id) for m in identifiers} != {
                        resource_id(m, self.can_id) for m in target.get("members", [])
                    }:
                        target["members"] = identifiers
            elif source is None:
                _invalid("Ten moduł nie obsługuje tworzenia grup w panelu.")
            if source:
                self._patch(
                    "light_groups",
                    source,
                    "light_groups",
                    target,
                )
            elif group.enabled:
                self.created.append(("light_groups", target))

    def compile(self) -> dict:
        if not self.draft.name.strip():
            _invalid("Wpisz nazwę modułu.")
        self.result["name"] = self.draft.name
        _set_area(self.result, self.draft.area)
        keys = set()
        for row in [*self.draft.rows, *self.draft.flags]:
            if row.key in keys:
                _invalid(f"Powielona funkcja {row.key}.")
            keys.add(row.key)
        for row in self.draft.rows:
            self._row(row)
        flag_slots = {}
        for flag in self.draft.flags:
            slot = (flag.number, flag.role)
            previous = flag_slots.get(slot)
            if previous is not None:
                # Imported aliases of one feedback flag may already exist.
                # Preserve them, but never create another duplicate in a draft.
                for alias in (previous, flag):
                    source_kind = alias.key.split("/", 1)[0]
                    if not alias.nativeId or source_kind != ROLE_KINDS.get(alias.role):
                        _invalid(f"Powielona flaga {flag.number} tego samego typu.")
            flag_slots[slot] = flag
            self._flag(flag)
        self._satel()
        self._groups()
        return self._materialize()

    def _append_resource(self, kind: str, resource: dict) -> None:
        self.result.setdefault(kind, []).append(resource)

    def _materialize(self) -> dict:
        for kind in RESOURCE_KINDS:
            if kind in self.source:
                self.result[kind] = []
        for kind in RESOURCE_KINDS:
            for source in self.source.get(kind, []):
                target_kind, target = self.patches.get(
                    (kind, source["id"]), (kind, source)
                )
                if target is not None:
                    self._append_resource(target_kind, target)
        for kind in RESOURCE_KINDS:
            targets = [
                target for target_kind, target in self.created if target_kind == kind
            ]
            if targets:
                self.result.setdefault(kind, []).extend(targets)
        for kind in RESOURCE_KINDS:
            identifiers = [
                resource_id(r["id"], self.can_id) for r in self.result.get(kind, [])
            ]
            if len(identifiers) != len(set(identifiers)):
                _invalid(f"Powielony identyfikator funkcji w {kind}.")
        return self.result


def _changes(source: dict, result: dict) -> list[dict]:
    changes = [
        {
            "action": "changed",
            "can_id": None,
            "module": "Ustawienia konfiguracji",
            "kind": "configuration",
            "name": field,
            "fields": [
                {
                    "field": field,
                    "before": source.get(field),
                    "after": result.get(field),
                }
            ],
        }
        for field in sorted(
            (set(source) | set(result))
            - {"devices", "floors", "areas", "native_events", "virtual_devices"}
        )
        if source.get(field) != result.get(field)
    ]
    changes.extend(location_changes(source, result))
    changes.extend(virtual_device_changes(source, result))
    old_events = {e["id"]: e for e in source.get("native_events", [])}
    new_events = {e["id"]: e for e in result.get("native_events", [])}
    for identifier in dict.fromkeys([*old_events, *new_events]):
        before, after = old_events.get(identifier), new_events.get(identifier)
        if before == after:
            continue
        changes.append(
            {
                "action": "added"
                if before is None
                else "removed"
                if after is None
                else "changed",
                "can_id": None,
                "module": "Zdarzenia Ampio",
                "kind": "native_events",
                "name": (after or before)["name"],
                "id": identifier,
                "fields": [
                    {
                        "field": field,
                        "before": (before or {}).get(field),
                        "after": (after or {}).get(field),
                    }
                    for field in sorted(set(before or {}) | set(after or {}))
                    if (before or {}).get(field) != (after or {}).get(field)
                ],
            }
        )
    previous_devices = {d["can_id"]: d for d in source.get("devices", [])}
    current_devices = {d["can_id"]: d for d in result.get("devices", [])}
    for can_id in dict.fromkeys([*previous_devices, *current_devices]):
        before, after = previous_devices.get(can_id), current_devices.get(can_id)
        # A module is one review item, including all of its metadata changes.
        action = (
            "added" if before is None else "removed" if after is None else "changed"
        )
        device = after or before
        previous_metadata, current_metadata = before or {}, after or {}
        metadata_fields = (
            (set(previous_metadata) | set(current_metadata))
            - set(RESOURCE_KINDS)
            - {"can_id"}
        )
        if action != "changed":
            metadata_fields.discard(
                "name"
            )  # The item's heading already gives its name.
        fields = [
            {
                "field": field,
                "before": previous_metadata.get(field),
                "after": current_metadata.get(field),
            }
            for field in sorted(metadata_fields)
            if previous_metadata.get(field) != current_metadata.get(field)
        ]
        if action != "changed" or fields:
            changes.append(
                {
                    "action": action,
                    "can_id": can_id,
                    "module": device["name"],
                    "kind": "module",
                    "name": device["name"],
                    "fields": fields,
                }
            )
        before, after = before or {}, after or {}
        for kind in RESOURCE_KINDS:
            old = {r["id"]: r for r in before.get(kind, [])}
            new = {r["id"]: r for r in after.get(kind, [])}
            for identifier in dict.fromkeys([*old, *new]):
                previous, current = old.get(identifier), new.get(identifier)
                if previous == current:
                    continue
                action = (
                    "added"
                    if previous is None
                    else "removed"
                    if current is None
                    else "changed"
                )
                fields = (
                    []
                    if action != "changed"
                    else [
                        {
                            "field": f,
                            "before": "••••"
                            if f in {"pin", "password"}
                            else previous.get(f, True)
                            if f == "ha_enabled"
                            else previous.get(f),
                            "after": "••••"
                            if f in {"pin", "password"}
                            else current.get(f, True)
                            if f == "ha_enabled"
                            else current.get(f),
                        }
                        for f in sorted(set(previous) | set(current))
                        if previous.get(f) != current.get(f)
                    ]
                )
                changes.append(
                    {
                        "action": action,
                        "can_id": can_id,
                        "module": device["name"],
                        "kind": kind,
                        "name": (current or previous)["name"],
                        "id": identifier,
                        "fields": fields,
                    }
                )
    return changes


def augment_device(source: dict, seed: dict) -> dict:
    """Offer absent profile resources without replacing any configured binding."""
    result = deepcopy(source)
    if seed.get("protocol") is not None:
        result["protocol"] = seed["protocol"]
    bindings = {
        tuple(sorted(_states(r)))
        for kind in RESOURCE_KINDS
        for r in source.get(kind, [])
    }
    for kind in RESOURCE_KINDS:
        ids = {r["id"] for r in source.get(kind, [])}
        for resource in seed.get(kind, []):
            if (
                resource["id"] not in ids
                and tuple(sorted(_states(resource))) not in bindings
            ):
                result.setdefault(kind, []).append(deepcopy(resource))
    return result


def compile_project(  # noqa: PLR0912 - Merge separately validated optional configuration sections.
    source: dict,
    project: dict,
    additions: list[dict] | None = None,
    locations: list[dict] | None = None,
) -> dict[str, Any]:
    """Merge edits into complete source metadata and verify YAML/library round-trip."""
    Config.model_validate(library_configuration(source))
    draft = DraftProject.model_validate(project)
    modules = {m.key: m for m in draft.modules}
    devices = deepcopy(source.get("devices", []))
    original = {d["can_id"]: d for d in devices}
    limits = {}
    for candidate in additions or []:
        seed = candidate["configuration"]
        address = seed["can_id"]
        if address in limits:
            _invalid("Powielony nowy moduł.")
        if address in original:
            index = next(i for i, d in enumerate(devices) if d["can_id"] == address)
            devices[index] = augment_device(original[address], seed)
        else:
            devices.append(deepcopy(seed))
        limits[address] = candidate["limits"]
    expected = {f"{d['can_id']:08x}" for d in devices}
    if len(modules) != len(draft.modules) or set(modules) != expected:
        _invalid("Lista modułów nie odpowiada konfiguracji źródłowej. Odśwież panel.")
    result = deepcopy(source)
    if draft.nativeEvents is not None:
        events = compile_native_events(source, draft.nativeEvents)
        if events or "native_events" in source:
            result["native_events"] = events
    if draft.virtual_devices is not None:
        virtual = compile_virtual_devices(source, draft.virtual_devices)
        if virtual or "virtual_devices" in source:
            result["virtual_devices"] = virtual
    result["devices"] = [
        _ModuleCompiler(
            d,
            modules[f"{d['can_id']:08x}"],
            limits.get(d["can_id"]),
            original.get(d["can_id"], {}),
        ).compile()
        for d in devices
    ]
    for device in result["devices"]:
        old = original.get(device["can_id"])
        if old is not None:
            for kind in RESOURCE_KINDS:
                if kind not in old and device.get(kind) == []:
                    device.pop(kind)
    return configuration_report(source, with_locations(result, locations))


def configuration_report(source: dict, result: dict) -> dict[str, Any]:
    """Validate complete configurations and describe a save or restore review."""
    Config.model_validate(library_configuration(source))
    Config.model_validate(library_configuration(result))
    text = yaml.safe_dump(result, allow_unicode=True, sort_keys=False)
    restored = yaml.safe_load(text)
    if restored != result:
        _invalid("Eksport YAML nie zachowuje konfiguracji.")
    Config.model_validate(library_configuration(restored))
    changes = _changes(source, result)
    return {
        "yaml": text,
        "changes": changes,
        "summary": {
            "modules": len(result["devices"]),
            "entities": sum(
                e.receive + e.send for e in native_event_definitions(result)
            )
            + sum(len(d.get(k, [])) for d in result["devices"] for k in RESOURCE_KINDS),
            **{
                action: sum(c["action"] == action for c in changes)
                for action in ("added", "removed", "changed")
            },
        },
    }
