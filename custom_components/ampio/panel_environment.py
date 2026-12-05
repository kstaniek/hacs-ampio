"""Read-only telemetry slots for the researched RDN and legacy METEO boards."""

from __future__ import annotations

RDN_MODEL = 38
METEO_MODEL = 34
ENVIRONMENT_PCBS = {RDN_MODEL: {2}, METEO_MODEL: {1}}
CAN_SEGMENTS = 5


def telemetry_slots(device: dict) -> dict[str, tuple[str, dict]]:
    """Keep physical feedback and scaling independent of editable UI metadata."""
    model = device.get("model")
    if device.get("pcb") not in ENVIRONMENT_PCBS.get(model, set()):
        return {}
    if model == RDN_MODEL:
        slots = {
            f"voltage-{n}": (
                "sensors",
                {
                    "id": f"voltage{n}",
                    "name": f"Napięcie magistrali {n}"
                    if n <= CAN_SEGMENTS
                    else f"Napięcie zasilania {n - CAN_SEGMENTS}",
                    "states": [f"s16b.{n}"],
                    "device_class": "voltage",
                    "multiplier": 0.1,
                },
            )
            for n in range(1, 8)
        }
        names = [
            "Status zasilania 1",
            "Alarm zasilania 1",
            "Status zasilania 2",
            "Alarm zasilania 2",
            *[f"Status magistrali {n}" for n in range(1, 6)],
        ]
        slots.update(
            {
                f"power-status-{n}": (
                    "binary_sensors",
                    {
                        "id": f"power_status{n}",
                        "name": name,
                        "states": [f"binout.{n}"],
                        **({"device_class": "problem"} if n not in (2, 4) else {}),
                    },
                )
                for n, name in enumerate(names, 1)
            }
        )
        return slots
    slots = {
        f"weather-{n}": (
            "sensors",
            {
                "id": identifier,
                "name": name,
                "states": [f"s16b10000.{n}"],
                "device_class": device_class,
            },
        )
        for n, (identifier, name, device_class) in enumerate(
            (
                ("temperature1", "Temperatura", "temperature"),
                ("illuminance1", "Natężenie oświetlenia", "illuminance"),
                ("wind1", "Prędkość wiatru", "wind_speed"),
            ),
            1,
        )
    }
    slots["rain-1"] = (
        "binary_sensors",
        {
            "id": "rain1",
            "name": "Deszcz",
            "states": ["meteo.1"],
            "device_class": "moisture",
        },
    )
    return slots


def telemetry_matches(resource: dict, template: dict) -> bool:
    """Recognize a slot without reinterpreting a custom scaling or mapping."""
    states = resource.get("states", [])
    states = [states] if isinstance(states, str) else states
    return [s.strip().lower() for s in states] == template["states"] and resource.get(
        "multiplier", 1
    ) == template.get("multiplier", 1)
