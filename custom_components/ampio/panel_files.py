"""Portable configuration files, validated without constructing a transport."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import override

import yaml
from aioampio.models.config import Config

from .exposure import library_configuration
from .panel_project import configuration_report

MAX_FILE_BYTES = 2_000_000
MAX_DEPTH = 32


class ConfigurationLoader(yaml.SafeLoader):
    """Reject duplicate keys instead of silently losing configuration fields."""

    @override
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        """Preserve normal safe YAML values and require unambiguous mappings."""
        self.flatten_mapping(node)
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if any(not isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
            message = "Klucze YAML muszą być tekstowe i nie mogą się powtarzać."
            raise ValueError(message)
        return super().construct_mapping(node, deep=deep)


def _check_shape(
    value: object, depth: int = 0, budget: list[int] | None = None
) -> None:
    """Bound expanded aliases/depth and accept only JSON-compatible metadata."""
    budget = budget if budget is not None else [50_000]
    budget[0] -= 1
    if depth > MAX_DEPTH or budget[0] < 0:
        message = "Struktura pliku jest zbyt złożona."
        raise ValueError(message)
    if isinstance(value, dict):
        for item in value.values():
            _check_shape(item, depth + 1, budget)
    elif isinstance(value, list):
        for item in value:
            _check_shape(item, depth + 1, budget)
    elif value is not None and type(value) not in (str, int, float, bool):
        message = "Plik zawiera nieobsługiwane wartości. Ujmij daty w cudzysłów."
        raise ValueError(message)


def import_configuration(text: str, source: dict) -> tuple[dict, dict]:
    """Read a complete aioampio file; return a target and a review, never apply it."""
    if len(text.encode("utf-8")) > MAX_FILE_BYTES:
        message = "Plik przekracza limit 2 MB."
        raise ValueError(message)
    target = yaml.load(text, Loader=ConfigurationLoader)  # noqa: S506 - SafeLoader subclass.
    _check_shape(target)
    if not isinstance(target, dict) or not isinstance(target.get("devices"), list):
        message = "Wybierz konfigurację aioampio z listą devices, a nie projekt JSON."
        raise TypeError(message)
    # Reject NaN and other values that cannot be persisted in HA's JSON storage.
    expanded = json.dumps(target, allow_nan=False)
    if len(expanded.encode("utf-8")) > MAX_FILE_BYTES:
        message = "Rozwinięta konfiguracja przekracza limit 2 MB."
        raise ValueError(message)
    validated = Config.model_validate(library_configuration(target))
    for raw, device in zip(target["devices"], validated.devices, strict=True):
        raw["can_id"] = device.can_id
    report = configuration_report(deepcopy(source), target)
    report["operation"] = "import"
    return target, report
