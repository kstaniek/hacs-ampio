"""Read-only button events may follow one existing physical binary input."""

from __future__ import annotations

import re

from aioampio.models import config as library_config

from .panel_touch import TOUCH_FIELD_COUNTS


def input_events_supported() -> bool:
    """Keep the unreleased selector hidden with the published library."""
    return hasattr(library_config, "INPUT_BUTTON_STATE_LIMITS")


def input_binding(model: int, kind: str, resource: dict) -> str | None:
    """Never interpret outputs, flags, or compound bindings as a button."""
    if model in (34, 38) or kind not in ("binary_sensors", "touch_buttons"):
        return None
    states = resource.get("states", [])
    states = [states] if isinstance(states, str) else states
    if len(states) != 1:
        return None
    match = re.fullmatch(r"(binout|bin)\.(\d+)", states[0].strip().lower())
    if not match:
        return None
    prefix, number = match[1], int(match[2])
    if model in TOUCH_FIELD_COUNTS:
        limit = TOUCH_FIELD_COUNTS[model] if prefix == "binout" else 0
    else:
        limit = {"binout": 24, "bin": 144}[prefix]
    return f"{prefix}.{number}" if 1 <= number <= limit else None
