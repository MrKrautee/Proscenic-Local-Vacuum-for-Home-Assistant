"""Buttons that clean a room or saved zone, and one that searches for rooms."""
from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, STATUS_CHARGE_DONE, STATUS_CHARGING
from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity
from .map_targets import MapTarget


def _room_unique_id(coordinator: ProscenicLocalCoordinator, room_id: int) -> str:
    return f"{coordinator.device_id}_clean_room_{room_id}"


def _zone_unique_id(coordinator: ProscenicLocalCoordinator, zone_id: int) -> str:
    return f"{coordinator.device_id}_clean_zone_{zone_id}"


def _target_id_from_unique_id(unique_id: str, zero_unique_id: str) -> int | None:
    """Return the room or zone ID of a unique ID built like zero_unique_id."""
    prefix = zero_unique_id.removesuffix("0")
    suffix = unique_id.removeprefix(prefix)
    return int(suffix) if suffix != unique_id and suffix.isdigit() else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the room search button and one button per room and saved zone."""
    coordinator = entry.runtime_data
    buttons: list[ButtonEntity] = [
        ProscenicSearchRoomsButton(coordinator),
        ProscenicEmptyDustBinButton(coordinator),
    ]
    buttons += [ProscenicRoomButton(coordinator, room) for room in coordinator.rooms]
    buttons += [ProscenicZoneButton(coordinator, zone) for zone in coordinator.zones]
    _remove_stale_buttons(hass, entry, {button.unique_id for button in buttons})
    async_add_entities(buttons)

    entry.async_on_unload(
        coordinator.async_add_room_listener(
            _sync_room_buttons(hass, entry, async_add_entities, buttons)
        )
    )
    entry.async_on_unload(
        coordinator.async_add_zone_listener(
            _sync_zone_buttons(hass, entry, async_add_entities, buttons)
        )
    )
    entry.async_on_unload(_listen_for_renames(hass, entry))


def _sync_room_buttons(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
    initial_buttons: list[ButtonEntity],
) -> Callable[[], None]:
    """Return a listener that adds buttons for new rooms and applies new names.

    Rooms are never removed this way; a room renamed in the app drops a
    differing name given in Home Assistant.
    """
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    room_buttons = {
        button.target_id: button
        for button in initial_buttons
        if isinstance(button, ProscenicRoomButton)
    }

    @callback
    def sync() -> None:
        rooms = {room.target_id: room for room in coordinator.rooms}
        _apply_names(registry, room_buttons, rooms)
        new_buttons = [
            ProscenicRoomButton(coordinator, room)
            for room_id, room in rooms.items()
            if room_id not in room_buttons
        ]
        room_buttons.update((button.target_id, button) for button in new_buttons)
        async_add_entities(new_buttons)

    return sync


def _sync_zone_buttons(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
    initial_buttons: list[ButtonEntity],
) -> Callable[[], None]:
    """Return a listener that matches the zone buttons to the vacuum's zones.

    The vacuum's zone list wins: buttons of deleted zones are removed, and a
    zone renamed in the app drops a differing name given in Home Assistant.
    """
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    zone_buttons = {
        button.target_id: button
        for button in initial_buttons
        if isinstance(button, ProscenicZoneButton)
    }

    @callback
    def sync() -> None:
        zones = {zone.target_id: zone for zone in coordinator.zones}
        for zone_id in zone_buttons.keys() - zones.keys():
            button = zone_buttons.pop(zone_id)
            if button.entity_id and registry.async_get(button.entity_id):
                registry.async_remove(button.entity_id)
        new_buttons = [
            ProscenicZoneButton(coordinator, zone)
            for zone_id, zone in zones.items()
            if zone_id not in zone_buttons
        ]
        _apply_names(registry, zone_buttons, zones)
        zone_buttons.update((button.target_id, button) for button in new_buttons)
        async_add_entities(new_buttons)

    return sync


@callback
def _apply_names(
    registry: er.EntityRegistry,
    buttons: dict[int, ProscenicTargetButton],
    targets: dict[int, MapTarget],
) -> None:
    """Show the vacuum's names; drop names given in HA that differ from them."""
    for target_id, button in buttons.items():
        name = targets[target_id].name
        button.async_set_target_name(name)
        entity_entry = registry.async_get(button.entity_id) if button.entity_id else None
        if entity_entry and entity_entry.name and entity_entry.name != name:
            registry.async_update_entity(button.entity_id, name=None)


@callback
def _listen_for_renames(
    hass: HomeAssistant, entry: ProscenicConfigEntry
) -> Callable[[], None]:
    """Rename a room or zone in the Proscenic app when its button is renamed."""
    coordinator = entry.runtime_data
    registry = er.async_get(hass)
    room_zero_id = _room_unique_id(coordinator, 0)
    zone_zero_id = _zone_unique_id(coordinator, 0)

    @callback
    def handle_registry_update(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if event.data["action"] != "update" or "name" not in event.data["changes"]:
            return
        entity_entry = registry.async_get(event.data["entity_id"])
        if entity_entry is None or entity_entry.config_entry_id != entry.entry_id:
            return
        # A cleared name falls back to the list name; nothing to send.
        if not (name := entity_entry.name):
            return
        unique_id = entity_entry.unique_id
        if (room_id := _target_id_from_unique_id(unique_id, room_zero_id)) is not None:
            rename, label = coordinator.async_rename_room(room_id, name), "room"
        elif (zone_id := _target_id_from_unique_id(unique_id, zone_zero_id)) is not None:
            rename, label = coordinator.async_rename_zone(zone_id, name), "zone"
        else:
            return
        entry.async_create_background_task(
            hass, _async_rename(hass, coordinator, rename), name=f"rename {label}"
        )

    return hass.bus.async_listen(
        er.EVENT_ENTITY_REGISTRY_UPDATED, handle_registry_update
    )


async def _async_rename(
    hass: HomeAssistant,
    coordinator: ProscenicLocalCoordinator,
    rename: Coroutine[Any, Any, None],
) -> None:
    """Run a rename and tell the user if it failed; the name is set in HA only."""
    try:
        await rename
    except HomeAssistantError as err:
        persistent_notification.async_create(
            hass,
            f"The new name was not sent to the vacuum: {err}",
            title="Proscenic rename",
            notification_id=f"{DOMAIN}_{coordinator.device_id}_rename",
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


class ProscenicEmptyDustBinButton(ProscenicLocalEntity, ButtonEntity):
    """Makes the dock empty the dust bin right away.

    Only available while the vacuum sits in the dock (charging or charged),
    like the button in the app; it is greyed out otherwise.
    """

    _attr_icon = "mdi:delete-empty"
    _attr_translation_key = "empty_dust_bin"

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_empty_dust_bin"

    @property
    def available(self) -> bool:
        """Return True while the vacuum is docked and not emptying already."""
        return super().available and self.coordinator.status in (
            STATUS_CHARGING,
            STATUS_CHARGE_DONE,
        )

    async def async_press(self) -> None:
        """Empty the dust bin."""
        await self.coordinator.async_empty_dust_bin()


class ProscenicTargetButton(ProscenicLocalEntity, ButtonEntity):
    """A button for a room or zone, named after it."""

    def __init__(
        self,
        coordinator: ProscenicLocalCoordinator,
        target: MapTarget,
        unique_id: str,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self.target_id = target.target_id
        self._attr_name = target.name
        self._attr_unique_id = unique_id

    @callback
    def async_set_target_name(self, name: str) -> None:
        """Show the room's or zone's current name."""
        if name == self._attr_name:
            return
        self._attr_name = name
        if self.hass is not None:
            self.async_write_ha_state()


class ProscenicRoomButton(ProscenicTargetButton):
    """Starts cleaning a single room."""

    _attr_icon = "mdi:floor-plan"

    def __init__(self, coordinator: ProscenicLocalCoordinator, room: MapTarget) -> None:
        """Initialize the button."""
        super().__init__(coordinator, room, _room_unique_id(coordinator, room.target_id))

    async def async_press(self) -> None:
        """Start cleaning the room."""
        await self.coordinator.async_clean_rooms(
            [self.target_id], passes=self.coordinator.button_passes
        )


class ProscenicZoneButton(ProscenicTargetButton):
    """Starts cleaning a zone saved in the Proscenic app."""

    _attr_icon = "mdi:selection-drag"

    def __init__(self, coordinator: ProscenicLocalCoordinator, zone: MapTarget) -> None:
        """Initialize the button."""
        super().__init__(coordinator, zone, _zone_unique_id(coordinator, zone.target_id))

    async def async_press(self) -> None:
        """Start cleaning the zone."""
        await self.coordinator.async_clean_zone(self.target_id)
