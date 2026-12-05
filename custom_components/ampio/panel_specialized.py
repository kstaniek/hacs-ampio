"""Conservative configuration profiles for existing aioampio RGBW/motor paths."""

from __future__ import annotations

import re

RGBW_MODEL = 12
RGBW_CHANNELS = 4
MOTOR_MODEL = 3
MAX_MOTORS = 4
SPECIAL_PCBS = {RGBW_MODEL: {6}, MOTOR_MODEL: {2, 3}}
ACTUATOR_KINDS = ("lights", "switches", "covers", "valves")


def known_profile(device: dict) -> bool:
    """Only offer new bindings on revisions represented by the tested installation."""
    return device.get("pcb", 0) in SPECIAL_PCBS.get(device.get("model"), set())


def profile_limits(device: dict, counts: dict) -> dict:
    """Apply current profiles to trusted counts, including older cached inventories."""
    if not known_profile(device):
        return {}
    if device["model"] == MOTOR_MODEL:
        reported = counts.get("binary_outputs", 0)
        return {"motors": min(MAX_MOTORS, reported // 2) if reported else MAX_MOTORS}
    reported = counts.get("analog_outputs", 0)
    return {"rgbw": int(not reported or reported >= RGBW_CHANNELS)}


def states(resource: dict) -> set[str]:
    """Normalize feedback for comparison without changing the saved source."""
    value = resource.get("states", [])
    return {s.strip().lower() for s in ([value] if isinstance(value, str) else value)}


def motor_states(number: int, *, tilt: bool = False) -> list[str]:
    """Use the four channels decoded by aioampio, with paired motion feedback."""
    return [
        f"aout.{number}",
        *([f"aout.{number + 6}"] if tilt else []),
        f"binout.{23 + 2 * number}",
        f"binout.{24 + 2 * number}",
    ]


def motor_slot(kind: str, resource: dict) -> int | None:
    """Require command suffix and complete feedback to refer to the same motor."""
    suffix = re.search(r"(\d+)$", resource["id"])
    number = int(suffix[1]) if suffix else 0
    if kind not in ("covers", "valves") or not 1 <= number <= MAX_MOTORS:
        return None
    bindings = states(resource)
    allowed = [set(motor_states(number))]
    if kind == "covers":
        allowed.append(set(motor_states(number, tilt=True)))
    return number if bindings in allowed else None


def physical_controls(device: dict) -> list[tuple[str, dict]]:
    """Exclude only switches whose feedback and command both refer to flags."""
    return [
        (kind, resource)
        for kind in ACTUATOR_KINDS
        for resource in device.get(kind, [])
        if not (
            kind == "switches"
            and "flag" in resource["id"].lower()
            and states(resource)
            and all(s.startswith("flag.") for s in states(resource))
        )
    ]


def motor_available(device: dict, number: int, source: dict | None = None) -> bool:
    """Protect slots claimed by an imported custom or shared actuator mapping."""
    channels = set(motor_states(number, tilt=True))
    for _kind, resource in physical_controls(device):
        if resource is source:
            continue
        bindings = states(resource)
        suffix = re.search(r"(\d+)$", resource["id"])
        command = int(suffix[1]) if suffix else 0
        if (
            not bindings
            or any(s.startswith("rgb.") for s in bindings)
            or bindings & channels
            or command == number
            or not any(s.startswith(("aout.", "binout.")) for s in bindings)
        ):
            return False
    return True
