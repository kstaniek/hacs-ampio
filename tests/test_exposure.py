"""HA exposure must retain definitions and registry identity across save cycles."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.ampio import utils
from custom_components.ampio.exposure import library_configuration
from custom_components.ampio.panel_storage import manager

from .test_integration import setup_entry

if TYPE_CHECKING:
    from aioampio import AmpioBridge
    from homeassistant.core import HomeAssistant


@pytest.mark.parametrize(
    "kind",
    [
        "lights",
        "switches",
        "sensors",
        "binary_sensors",
        "covers",
        "valves",
        "climates",
        "texts",
        "alarm_control_panels",
    ],
)
async def test_exposure_roundtrip_keeps_native_definitions_and_registry_ids(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    """Disable and re-enable every ordinary platform with the same native entity."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    source = deepcopy(entry.data["ampio_config"])
    resource = source["devices"][0][kind][0]
    uid = f"00000123_{resource['id']}"
    registry = er.async_get(hass)
    original = next(e for e in registry.entities.values() if e.unique_id == uid)
    target = deepcopy(source)
    target["devices"][0][kind][0]["ha_enabled"] = False
    tx = manager(hass)
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
    await hass.async_block_till_done()
    current = registry.async_get(original.entity_id)
    assert current.id == original.id
    assert current.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert hass.states.get(original.entity_id) is None
    assert entry.data["ampio_config"]["devices"][0][kind][0] == {
        **resource,
        "ha_enabled": False,
    }
    await tx.apply(entry, "admin", tx.prepare(entry, "admin", source))
    await hass.async_block_till_done()
    current = registry.async_get(original.entity_id)
    assert current.id == original.id
    assert current.disabled_by is None
    assert hass.states.get(original.entity_id) is not None
    for api in apis:
        api.send.assert_not_awaited()


async def test_manual_ha_disable_is_preserved_when_panel_reenables_definition(
    hass: HomeAssistant,
    apis: list[AmpioBridge],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explicit USER disables remain authoritative over integration defaults."""
    monkeypatch.setenv("AMPIO_EXPERIMENTAL_PANEL_WRITE", "1")
    entry = await setup_entry(hass)
    original = deepcopy(entry.data["ampio_config"])
    registry = er.async_get(hass)
    row = next(
        e for e in registry.entities.values() if e.unique_id == "00000123_sensor1"
    )
    registry.async_update_entity(
        row.entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    disabled = deepcopy(original)
    disabled["devices"][0]["sensors"][0]["ha_enabled"] = False
    tx = manager(hass)
    for target in [disabled, original]:
        await tx.apply(entry, "admin", tx.prepare(entry, "admin", target))
        assert (
            registry.async_get(row.entity_id).disabled_by
            is er.RegistryEntryDisabler.USER
        )


@pytest.mark.parametrize("value", [None, "false", 0, 1, []])
def test_exposure_flags_are_strict_booleans(value: object) -> None:
    """Invalid consumer metadata must not silently enable or disable entities."""
    with pytest.raises(ValueError, match="boolean"):
        library_configuration({"devices": [{"sensors": [{"ha_enabled": value}]}]})


def test_exposure_does_not_add_unsupported_resource_lists() -> None:
    """Ordinary legacy configurations must stay valid for the compatibility matrix."""
    source = {"devices": [{"can_id": 0x123, "model": 4, "name": "Relay"}]}
    assert library_configuration(source) == source


def test_legacy_resource_identity_matches_modern_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Existing qualified IDs must not acquire a second CAN prefix on upgrade."""
    monkeypatch.delattr(utils.library_config, "resource_id", raising=False)
    assert utils.qualified_resource_id(" Light 1 ", 0x123) == "00000123_light_1"
    assert utils.qualified_resource_id("00000123_LIGHT_1", 0x123) == "00000123_light_1"
