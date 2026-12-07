"""Buttons that start cleaning a configured room."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity
from .rooms import Room


def _room_unique_id(coordinator: ProscenicLocalCoordinator, room_id: int) -> str:
    return f"{coordinator.device_id}_clean_room_{room_id}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up one button per configured room."""
    coordinator = entry.runtime_data
    _remove_stale_room_buttons(hass, entry, coordinator)
    async_add_entities(
        ProscenicRoomButton(coordinator, room) for room in coordinator.rooms
    )


@callback
def _remove_stale_room_buttons(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    coordinator: ProscenicLocalCoordinator,
) -> None:
    """Remove buttons of rooms that were deleted from the options."""
    registry = er.async_get(hass)
    current = {_room_unique_id(coordinator, room.room_id) for room in coordinator.rooms}
    for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            entity_entry.domain == Platform.BUTTON
            and entity_entry.unique_id not in current
        ):
            registry.async_remove(entity_entry.entity_id)


class ProscenicRoomButton(ProscenicLocalEntity, ButtonEntity):
    """Starts cleaning a single room."""

    _attr_icon = "mdi:floor-plan"

    def __init__(self, coordinator: ProscenicLocalCoordinator, room: Room) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._room = room
        self._attr_name = room.name
        self._attr_unique_id = _room_unique_id(coordinator, room.room_id)

    async def async_press(self) -> None:
        """Start cleaning the room."""
        await self.coordinator.async_clean_rooms([self._room.room_id])
