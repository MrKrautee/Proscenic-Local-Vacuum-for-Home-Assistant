"""Buttons that clean a room or saved zone, and one that searches for rooms."""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity
from .map_targets import MapTarget


def _room_unique_id(coordinator: ProscenicLocalCoordinator, room_id: int) -> str:
    return f"{coordinator.device_id}_clean_room_{room_id}"


def _room_id_from_unique_id(
    coordinator: ProscenicLocalCoordinator, unique_id: str
) -> int | None:
    prefix = _room_unique_id(coordinator, 0).removesuffix("0")
    suffix = unique_id.removeprefix(prefix)
    return int(suffix) if suffix != unique_id and suffix.isdigit() else None


def _zone_unique_id(coordinator: ProscenicLocalCoordinator, zone_id: int) -> str:
    return f"{coordinator.device_id}_clean_zone_{zone_id}"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the room search button and one button per room and saved zone."""
    coordinator = entry.runtime_data
    buttons: list[ButtonEntity] = [ProscenicSearchRoomsButton(coordinator)]
    buttons += [ProscenicRoomButton(coordinator, room) for room in coordinator.rooms]
    buttons += [ProscenicZoneButton(coordinator, zone) for zone in coordinator.zones]
    _remove_stale_buttons(hass, entry, {button.unique_id for button in buttons})
    async_add_entities(buttons)

    known_room_ids = {room.target_id for room in coordinator.rooms}

    @callback
    def add_discovered_room_buttons() -> None:
        new_rooms = [
            room for room in coordinator.rooms if room.target_id not in known_room_ids
        ]
        known_room_ids.update(room.target_id for room in new_rooms)
        async_add_entities(ProscenicRoomButton(coordinator, room) for room in new_rooms)

    entry.async_on_unload(
        coordinator.async_add_room_listener(add_discovered_room_buttons)
    )
    entry.async_on_unload(_listen_for_room_renames(hass, entry))


@callback
def _listen_for_room_renames(
    hass: HomeAssistant, entry: ProscenicConfigEntry
) -> Callable[[], None]:
    """Rename a room in the Proscenic app when its button is renamed."""
    coordinator = entry.runtime_data
    registry = er.async_get(hass)

    @callback
    def handle_registry_update(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] != "update" or "name" not in event.data["changes"]:
            return
        entity_entry = registry.async_get(event.data["entity_id"])
        if entity_entry is None or entity_entry.config_entry_id != entry.entry_id:
            return
        room_id = _room_id_from_unique_id(coordinator, entity_entry.unique_id)
        # A cleared name falls back to the room list name; nothing to send.
        if room_id is None or not entity_entry.name:
            return
        entry.async_create_background_task(
            hass,
            coordinator.async_rename_room(room_id, entity_entry.name),
            name=f"rename room {room_id}",
        )

    return hass.bus.async_listen(
        er.EVENT_ENTITY_REGISTRY_UPDATED, handle_registry_update
    )


@callback
def _remove_stale_buttons(
    hass: HomeAssistant, entry: ProscenicConfigEntry, current_unique_ids: set[str | None]
) -> None:
    """Remove buttons of rooms or zones that were deleted from the options."""
    registry = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            entity_entry.domain == Platform.BUTTON
            and entity_entry.unique_id not in current_unique_ids
        ):
            registry.async_remove(entity_entry.entity_id)


class ProscenicSearchRoomsButton(ProscenicLocalEntity, ButtonEntity):
    """Finds the vacuum's rooms by trying room IDs; see room_probe."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "search_rooms"

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_search_rooms"

    async def async_press(self) -> None:
        """Search for rooms; found rooms get their own buttons."""
        await self.coordinator.async_probe_rooms()


class ProscenicRoomButton(ProscenicLocalEntity, ButtonEntity):
    """Starts cleaning a single room."""

    _attr_icon = "mdi:floor-plan"

    def __init__(self, coordinator: ProscenicLocalCoordinator, room: MapTarget) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._room_id = room.target_id
        self._attr_name = room.name
        self._attr_unique_id = _room_unique_id(coordinator, room.target_id)

    async def async_press(self) -> None:
        """Start cleaning the room."""
        await self.coordinator.async_clean_rooms(
            [self._room_id], passes=self.coordinator.button_passes
        )


class ProscenicZoneButton(ProscenicLocalEntity, ButtonEntity):
    """Starts cleaning a zone saved in the Proscenic app."""

    _attr_icon = "mdi:selection-drag"

    def __init__(self, coordinator: ProscenicLocalCoordinator, zone: MapTarget) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._zone_id = zone.target_id
        self._attr_name = zone.name
        self._attr_unique_id = _zone_unique_id(coordinator, zone.target_id)

    async def async_press(self) -> None:
        """Start cleaning the zone."""
        await self.coordinator.async_clean_zone(self._zone_id)
