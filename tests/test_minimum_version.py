"""The beta must reject unsupported HA before changing runtime or registries."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.exceptions import ConfigEntryError

from custom_components.ampio import async_setup, async_setup_entry

from .test_integration import make_entry

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_manual_install_on_older_ha_preserves_entry(hass: HomeAssistant) -> None:
    """HACS metadata is supplemented by an early runtime failure for manual installs."""
    entry = make_entry()
    entry.add_to_hass(hass)
    before = dict(entry.data)
    with (
        patch("custom_components.ampio.ha_const.MINOR_VERSION", 11),
        patch("custom_components.ampio.async_sync_panel", new=AsyncMock()) as panel,
        patch("custom_components.ampio.AmpioBridge") as bridge,
    ):
        assert not await async_setup(hass, {})
        with pytest.raises(ConfigEntryError):
            await async_setup_entry(hass, entry)
    panel.assert_not_awaited()
    bridge.assert_not_called()
    assert dict(entry.data) == before
