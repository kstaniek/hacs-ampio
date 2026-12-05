"""Configuration slots supported by the published aioampio touch-panel API."""

from __future__ import annotations

import re

TOUCH_FIELD_COUNTS = {8: 4, 11: 9, 27: 15, 32: 6, 33: 2}
MDOT15_MODEL = 27
TOUCH_SLOTS = {
    "touch": ("touch_buttons", "touch_button"),
    "symbol": ("panel_lights", "panel_light"),
    "status": ("panel_lights", "panel_light"),
    "buzzer": ("panel_buzzers", "panel_buzzer"),
}


def slot_available(model: int, slot: str) -> bool:
    """
    Do not infer M-DOT-15 output commands from its touch-field count.

    No verified output-command profile exists for model 27's legacy protocol.
    The source schema does not record protocol, so keep proposals conservative
    for this model until a supported revision can be identified explicitly.
    Existing imported resources remain available for metadata edits.
    """
    return slot == "touch" or model != MDOT15_MODEL


def slot_resource(device: dict, slot: str, number: int) -> dict | None:
    """Find existing physical bindings independently of resource ID spelling."""
    kind, _ = TOUCH_SLOTS[slot]
    for resource in device.get(kind, []):
        if slot == "buzzer":
            return resource
        if slot in ("symbol", "status"):
            if resource["field"] == number and resource["surface"] == (
                "backlight" if slot == "symbol" else "status"
            ):
                return resource
        else:
            states = resource.get("states", [])
            states = [states] if isinstance(states, str) else states
            if len(states) == 1:
                match = re.fullmatch(r"binout\.(\d+)", states[0].strip().lower())
                if match and int(match[1]) == number:
                    return resource
    return None
