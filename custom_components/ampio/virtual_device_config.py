"""Portable HA mappings for experimental virtual Ampio devices."""

from __future__ import annotations

from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_VIRTUAL_DEVICES = 64
MAX_TEMPERATURES = 6
VIRTUAL_CAN_ID_MIN = 0x11001000
VIRTUAL_CAN_ID_MAX = 0x11001FFF
SOURCE_DOMAINS = {
    "temperature": {"sensor", "input_number"},
    "binary_sensor": {"binary_sensor", "input_boolean"},
    "light": {"light"},
    "switch": {"switch", "input_boolean"},
}


class VirtualChannelConfig(BaseModel):
    """One stable channel identity bound to an existing HA entity."""

    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=256)
    kind: Literal["temperature", "binary_sensor", "light", "switch"]
    number: int = Field(ge=1, le=24)
    entity_id: str = Field(default="", max_length=256)
    control: bool = False

    @model_validator(mode="after")
    def valid_channel(self) -> VirtualChannelConfig:
        """Keep source domains and writable channel capabilities explicit."""
        if not self.name.strip():
            msg = "Wpisz nazwę kanału wirtualnego."
            raise ValueError(msg)
        if self.kind == "temperature" and self.number > MAX_TEMPERATURES:
            msg = "Urządzenie obsługuje maksymalnie 6 temperatur."
            raise ValueError(msg)
        if self.control and self.kind not in {"light", "switch"}:
            msg = "Sterowanie jest dostępne dla świateł i przełączników."
            raise ValueError(msg)
        if self.entity_id and (
            "." not in self.entity_id
            or self.entity_id.partition(".")[0] not in SOURCE_DOMAINS[self.kind]
            or not self.entity_id.partition(".")[2]
            or any(c.isspace() for c in self.entity_id)
        ):
            msg = "Encja źródłowa nie pasuje do rodzaju kanału."
            raise ValueError(msg)
        return self

    @property
    def group(self) -> str:
        """Lights and switches share native output numbering."""
        return "outputs" if self.kind in {"light", "switch"} else self.kind


class VirtualDeviceConfig(BaseModel):
    """Disabled drafts never transmit or accept commands."""

    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=256)
    can_id: int = Field(ge=VIRTUAL_CAN_ID_MIN, le=VIRTUAL_CAN_ID_MAX)
    enabled: bool = False
    refresh_seconds: int = Field(default=60, ge=5, le=3600)
    channels: list[VirtualChannelConfig] = Field(default_factory=list, max_length=54)

    @model_validator(mode="after")
    def valid_device(self) -> VirtualDeviceConfig:
        """Require complete contiguous snapshots, never zero-fill missing slots."""
        if not self.name.strip():
            msg = "Wpisz nazwę urządzenia wirtualnego."
            raise ValueError(msg)
        if self.enabled and not self.channels:
            msg = "Dodaj przynajmniej jeden kanał przed włączeniem."
            raise ValueError(msg)
        ids = [channel.id for channel in self.channels]
        if len(set(ids)) != len(ids):
            msg = "Powielony identyfikator kanału wirtualnego."
            raise ValueError(msg)
        for group in ("temperature", "binary_sensor", "outputs"):
            numbers = sorted(c.number for c in self.channels if c.group == group)
            if numbers != list(range(1, len(numbers) + 1)):
                msg = "Numery kanałów każdego typu muszą być kolejne od 1."
                raise ValueError(msg)
        if self.enabled and any(not c.entity_id for c in self.channels):
            msg = "Wybierz encje wszystkich kanałów przed włączeniem."
            raise ValueError(msg)
        return self


def virtual_device_definitions(configuration: dict) -> list[VirtualDeviceConfig]:
    """Validate the entire list before persistence or runtime setup."""
    raw = configuration.get("virtual_devices", [])
    if not isinstance(raw, list) or len(raw) > MAX_VIRTUAL_DEVICES:
        msg = "Możesz skonfigurować maksymalnie 64 urządzenia wirtualne."
        raise ValueError(msg)
    devices = [VirtualDeviceConfig.model_validate(item) for item in raw]
    ids = [device.id for device in devices]
    addresses = [device.can_id for device in devices]
    raw_physical = configuration.get("devices", [])
    physical = (
        {d.get("can_id") for d in raw_physical if isinstance(d, dict)}
        if isinstance(raw_physical, list)
        else set()
    )
    if len(set(ids)) != len(ids) or len(set(addresses)) != len(addresses):
        msg = "Powielone urządzenie wirtualne lub CAN ID."
        raise ValueError(msg)
    if set(addresses) & physical:
        msg = "CAN ID należy już do modułu fizycznego."
        raise ValueError(msg)
    controlled = [
        c.entity_id for d in devices if d.enabled for c in d.channels if c.control
    ]
    if len(set(controlled)) != len(controlled):
        msg = "Encja może mieć tylko jeden kanał przyjmujący polecenia."
        raise ValueError(msg)
    return devices


def compile_virtual_devices(
    source: dict, draft: list[VirtualDeviceConfig]
) -> list[dict]:
    """Keep unchanged omitted defaults and unknown top-level configuration intact."""
    originals = {d["id"]: d for d in source.get("virtual_devices", [])}
    result = []
    for device in draft:
        previous = originals.get(device.id)
        if previous is None:
            result.append(device.model_dump())
            continue
        old = VirtualDeviceConfig.model_validate(previous)
        updated = deepcopy(previous)
        for field in VirtualDeviceConfig.model_fields:
            if getattr(old, field) != getattr(device, field):
                updated[field] = (
                    _compile_channels(previous.get("channels", []), device.channels)
                    if field == "channels"
                    else device.model_dump()[field]
                )
        result.append(updated)
    virtual_device_definitions({**source, "virtual_devices": result})
    return result


def _compile_channels(
    originals: list[dict], draft: list[VirtualChannelConfig]
) -> list[dict]:
    """Preserve omitted channel defaults when another channel field is edited."""
    old = {c["id"]: c for c in originals}
    result = []
    for channel in draft:
        raw = old.get(channel.id)
        if raw is None:
            result.append(channel.model_dump())
            continue
        previous = VirtualChannelConfig.model_validate(raw)
        updated = deepcopy(raw)
        for field in VirtualChannelConfig.model_fields:
            if getattr(previous, field) != getattr(channel, field):
                updated[field] = channel.model_dump()[field]
        result.append(updated)
    return result


def virtual_device_changes(source: dict, result: dict) -> list[dict]:
    """Review devices and individual channels without opaque nested JSON blobs."""
    old = {d["id"]: d for d in source.get("virtual_devices", [])}
    new = {d["id"]: d for d in result.get("virtual_devices", [])}
    changes = []
    for identifier in dict.fromkeys([*old, *new]):
        before, after = old.get(identifier), new.get(identifier)
        device = after or before
        pairs = [(before, after, "virtual_devices", device["name"])]
        old_channels = {c["id"]: c for c in (before or {}).get("channels", [])}
        new_channels = {c["id"]: c for c in (after or {}).get("channels", [])}
        pairs.extend(
            (
                old_channels.get(key),
                new_channels.get(key),
                "virtual_channels",
                (new_channels.get(key) or old_channels[key])["name"],
            )
            for key in dict.fromkeys([*old_channels, *new_channels])
        )
        for previous, current, kind, name in pairs:
            fields = [
                {
                    "field": field,
                    "before": (previous or {}).get(field),
                    "after": (current or {}).get(field),
                }
                for field in sorted(
                    (set(previous or {}) | set(current or {})) - {"id", "channels"}
                )
                if (previous or {}).get(field) != (current or {}).get(field)
            ]
            if previous is not None and current is not None and not fields:
                continue
            changes.append(
                {
                    "action": "added"
                    if previous is None
                    else "removed"
                    if current is None
                    else "changed",
                    "can_id": device["can_id"],
                    "module": device["name"],
                    "kind": kind,
                    "name": name,
                    "fields": fields,
                }
            )
    return changes
