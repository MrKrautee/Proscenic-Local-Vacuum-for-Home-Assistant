"""Vacuum entity for Proscenic."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components.vacuum import (
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ATTR_PASSES,
    ATTR_ROOM_IDS,
    FAN_SPEEDS,
    SERVICE_CLEAN_ROOMS,
    STATUS_CHARGE_DONE,
    STATUS_CHARGING,
    STATUS_GOTO_CHARGE,
    STATUS_PAUSED,
    STATUS_SELECT_ROOM,
    STATUS_SLEEP,
    STATUS_SMART,
)
from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity

_LOGGER = logging.getLogger(__name__)

STATUS_TO_ACTIVITY = {
    STATUS_SMART: VacuumActivity.CLEANING,
    STATUS_SELECT_ROOM: VacuumActivity.CLEANING,
    STATUS_PAUSED: VacuumActivity.PAUSED,
    STATUS_GOTO_CHARGE: VacuumActivity.RETURNING,
    STATUS_SLEEP: VacuumActivity.IDLE,
    STATUS_CHARGING: VacuumActivity.DOCKED,
    STATUS_CHARGE_DONE: VacuumActivity.DOCKED,
    # STATUS_STANDBY is not mapped - HA doesn't have a standby state
}

_BYTE = vol.All(vol.Coerce(int), vol.Range(min=0, max=255))

CLEAN_ROOMS_SCHEMA: dict = {
    vol.Required(ATTR_ROOM_IDS): vol.All(cv.ensure_list, [_BYTE], vol.Length(min=1)),
    vol.Optional(ATTR_PASSES, default=1): vol.All(
        vol.Coerce(int), vol.Range(min=1, max=255)
    ),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Proscenic vacuum from a config entry."""
    async_add_entities([ProscenicLocalVacuum(entry.runtime_data)])

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service(
        SERVICE_CLEAN_ROOMS, CLEAN_ROOMS_SCHEMA, "async_clean_rooms"
    )


class ProscenicLocalVacuum(ProscenicLocalEntity, StateVacuumEntity):
    """Representation of a Proscenic vacuum."""

    _attr_name = None
    _attr_supported_features = (
        VacuumEntityFeature.START
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.RETURN_HOME
        | VacuumEntityFeature.FAN_SPEED
        | VacuumEntityFeature.STATE
        | VacuumEntityFeature.SEND_COMMAND
    )
    _attr_fan_speed_list = FAN_SPEEDS

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the vacuum entity."""
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.device_id

    @property
    def activity(self) -> VacuumActivity | None:
        """Return the current vacuum activity."""
        status = self.coordinator.status
        if status is None:
            return None

        activity = STATUS_TO_ACTIVITY.get(status)
        if activity is None:
            _LOGGER.debug("Unmapped vacuum status: '%s'", status)
        return activity

    @property
    def fan_speed(self) -> str | None:
        """Return the current suction level (gentle, normal, strong)."""
        return self.coordinator.suction_level

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        if not self.coordinator.data:
            return {}
        attrs: dict[str, Any] = {"raw_status": self.coordinator.status}
        if (location := self.coordinator.location) is not None:
            attrs["location"] = location
        return attrs

    async def async_start(self) -> None:
        """Start or resume cleaning."""
        await self.coordinator.async_start_cleaning()

    async def async_pause(self) -> None:
        """Pause cleaning."""
        await self.coordinator.async_pause()

    async def async_return_to_base(self, **kwargs: Any) -> None:
        """Return to charging dock."""
        await self.coordinator.async_return_home()

    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        """Set fan speed (suction power)."""
        if fan_speed not in FAN_SPEEDS:
            raise ServiceValidationError(
                f"Invalid fan speed '{fan_speed}'. Valid options: {', '.join(FAN_SPEEDS)}"
            )
        await self.coordinator.async_set_suction(fan_speed)

    async def async_clean_rooms(self, room_ids: list[int], passes: int = 1) -> None:
        """Clean the given rooms (room ids as used by the Proscenic app's map)."""
        try:
            await self.coordinator.async_clean_rooms(room_ids, passes)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def async_send_command(
        self,
        command: str,
        params: dict[str, Any] | list[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Send a named command; supports clean_rooms with room_ids and passes."""
        if command != SERVICE_CLEAN_ROOMS:
            raise ServiceValidationError(
                f"Unsupported command '{command}'. Supported: {SERVICE_CLEAN_ROOMS}"
            )
        if not isinstance(params, dict):
            raise ServiceValidationError(
                f"'{SERVICE_CLEAN_ROOMS}' needs params like "
                f"{{'{ATTR_ROOM_IDS}': [2, 4], '{ATTR_PASSES}': 1}}"
            )
        try:
            validated = vol.Schema(CLEAN_ROOMS_SCHEMA)(params)
        except vol.Invalid as err:
            raise ServiceValidationError(f"Invalid params: {err}") from err
        await self.async_clean_rooms(validated[ATTR_ROOM_IDS], validated[ATTR_PASSES])
