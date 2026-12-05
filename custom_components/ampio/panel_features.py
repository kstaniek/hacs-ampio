"""Persisted, per-entry beta opt-in without requiring host environment changes."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import aioampio

from .const import CONF_PANEL_ENABLED, CONF_PANEL_WRITE

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry


def supports_panel() -> bool:
    """Check for packaged discovery without a local CLI dependency."""
    return callable(getattr(aioampio, "DiscoveryScanner", None))


def panel_enabled(entry: ConfigEntry | None = None) -> bool:
    """Keep the panel off unless an administrator explicitly enables it."""
    return os.environ.get("AMPIO_EXPERIMENTAL_PANEL") == "1" or bool(
        entry and entry.options.get(CONF_PANEL_ENABLED, False)
    )


def panel_writes_enabled(entry: ConfigEntry | None = None) -> bool:
    """Require a separate write opt-in for each normal installation entry."""
    return os.environ.get("AMPIO_EXPERIMENTAL_PANEL_WRITE") == "1" or bool(
        entry and panel_enabled(entry) and entry.options.get(CONF_PANEL_WRITE, False)
    )
