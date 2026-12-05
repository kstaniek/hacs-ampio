"""Location backups must be portable without rewriting legacy identifiers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import floor_registry as fr

from custom_components.ampio.panel_locations import location_catalog, with_locations
from custom_components.ampio.panel_project import compile_project

from .test_panel_project import project_for

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_used_registry_locations_are_included_without_registry_writes(
    hass: HomeAssistant,
) -> None:
    """Export both floor-bound rooms and outdoor areas, omitting unused rooms."""
    floors, areas = fr.async_get(hass), ar.async_get(hass)
    floor = floors.async_create("Ground", level=0)
    salon = areas.async_create("Salon", floor_id=floor.floor_id, icon="mdi:sofa")
    garden = areas.async_create("Garden", icon="mdi:flower")
    areas.async_create("Unused")
    source = {
        "devices": [
            {
                "can_id": 1,
                "model": 4,
                "name": "Relay",
                "area": "Salon",
                "binary_sensors": [
                    {
                        "id": "input1",
                        "name": "Input",
                        "area": "Garden",
                        "states": ["binout.1"],
                    }
                ],
            }
        ]
    }
    target = with_locations(source, location_catalog(hass))
    assert target["floors"] == [
        {
            "id": floor.floor_id,
            "name": "Ground",
            "level": 0,
            "areas": [{"id": salon.id, "name": "Salon", "icon": "mdi:sofa"}],
        }
    ]
    assert target["areas"] == [
        {"id": garden.id, "name": "Garden", "icon": "mdi:flower"}
    ]
    assert "floors" not in source
    assert areas.async_get_area(salon.id) is salon
    assert areas.async_get_area(garden.id) is garden
    report = compile_project(
        source, project_for(source), locations=location_catalog(hass)
    )
    assert report["summary"]["entities"] == 1
    assert {c["name"] for c in report["changes"]} == {"Ground", "Salon", "Garden"}
    assert {c["kind"] for c in report["changes"]} == {"floor", "area"}


def test_legacy_location_ids_and_metadata_are_preserved() -> None:
    """Native HA identifiers must never replace old YAML IDs by coincidence."""
    source = {
        "floors": [
            {
                "id": "parter1",
                "name": "Ground",
                "level": 0,
                "areas": [{"id": "salon1", "name": "Salon", "icon": "mdi:sofa"}],
            }
        ],
        "devices": [{"can_id": 1, "model": 4, "name": "Relay", "area": "Salon"}],
    }
    catalog = [
        {
            "id": "salon",
            "name": "Salon",
            "icon": "mdi:home",
            "floor": {"id": "ground", "name": "Ground", "level": 1},
        }
    ]
    assert with_locations(source, catalog) == source


def test_missing_room_uses_existing_floor_and_avoids_legacy_id_collisions() -> None:
    """Append a room while retaining the existing floor and distinct legacy area."""
    source = {
        "floors": [
            {
                "id": "floor1",
                "name": "Ground",
                "areas": [{"id": "room", "name": "Old room"}],
            }
        ],
        "devices": [{"can_id": 1, "model": 4, "name": "Relay", "area": "New room"}],
    }
    catalog = [
        {
            "id": "room",
            "name": "New room",
            "icon": None,
            "floor": {"id": "ground", "name": "Ground", "level": 0},
        }
    ]
    target = with_locations(source, catalog)
    assert len(target["floors"]) == 1
    assert target["floors"][0]["id"] == "floor1"
    assert target["floors"][0]["areas"] == [
        {"id": "room", "name": "Old room"},
        {"id": "ha_room_1", "name": "New room"},
    ]
    assert with_locations(target, catalog) == target


def test_empty_configuration_does_not_export_unrelated_house_metadata() -> None:
    """A blank Ampio connection remains a blank portable configuration."""
    assert with_locations(
        {"devices": []}, [{"id": "room", "name": "Room", "floor": None}]
    ) == {"devices": []}
