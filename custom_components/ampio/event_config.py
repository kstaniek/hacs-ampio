"""HA-only event options and stable companion identities."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator

from .utils import qualified_resource_id

MOTION_EVENT = "ha_motion_event"
SATEL_MODEL = 25
MAX_INPUT = 144


def motion_event_supported(module: dict, resource: dict) -> bool:
    """Only expose an edge companion for one classified Satel detector input."""
    states = resource.get("states", [])
    states = [states] if isinstance(states, str) else states
    return (
        module.get("model") == SATEL_MODEL
        and resource.get("device_class") == "motion"
        and isinstance(states, list)
        and len(states) == 1
        and isinstance(states[0], str)
        and (match := re.fullmatch(r"bin\.([1-9]\d*)", states[0].strip().lower()))
        is not None
        and int(match[1]) <= MAX_INPUT
    )


def motion_event_id(native_id: str, can_id: int) -> str:
    """Keep the companion independent of a user-renamed HA entity ID."""
    qualified = qualified_resource_id(native_id, can_id)
    prefix = f"{can_id:08x}_"
    return f"{prefix}motion_event_{qualified.removeprefix(prefix)}"


def motion_events(configuration: dict) -> Iterator[tuple[str, dict, dict]]:
    """Yield enabled, validated companion definitions without a wire resource."""
    for module in configuration.get("devices", []):
        if not isinstance(module, dict) or not isinstance(module.get("can_id"), int):
            continue
        resources = module.get("binary_sensors", [])
        if not isinstance(resources, list):
            continue
        for resource in resources:
            if not isinstance(resource, dict) or not isinstance(
                resource.get("id"), str
            ):
                continue
            if resource.get(MOTION_EVENT) and motion_event_supported(module, resource):
                yield (
                    motion_event_id(resource["id"], module["can_id"]),
                    module,
                    resource,
                )


def strip_event_metadata(module: dict, kind: str, resource: dict) -> None:
    """Validate consumer options strictly before stripping them for aioampio."""
    if MOTION_EVENT in resource:
        enabled = resource.pop(MOTION_EVENT)
        if type(enabled) is not bool:
            message = "ha_motion_event must be a boolean"
            raise ValueError(message)
        if enabled and (
            kind != "binary_sensors" or not motion_event_supported(module, resource)
        ):
            message = "ha_motion_event requires a single Satel motion input"
            raise ValueError(message)


def validate_event_identities(configuration: dict) -> None:
    """Reject companion collisions before any native registry setup."""
    identities: set[str] = set()
    for module in configuration.get("devices", []):
        if not isinstance(module, dict) or not isinstance(module.get("can_id"), int):
            continue
        resources = module.get("touch_buttons", [])
        if not isinstance(resources, list):
            continue
        for resource in resources:
            if isinstance(resource, dict) and isinstance(resource.get("id"), str):
                identities.add(qualified_resource_id(resource["id"], module["can_id"]))
    for uid, _, _ in motion_events(configuration):
        if uid in identities:
            message = "ha_motion_event identity conflicts with another event resource"
            raise ValueError(message)
        identities.add(uid)
