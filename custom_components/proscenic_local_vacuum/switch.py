"""Switch entities for Proscenic Local vacuum."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Proscenic Local switches from a config entry."""
    coordinator = entry.runtime_data
    # Only models that report the matrix mode DPS get the switch.
    if coordinator.matrix_mode is not None:
        async_add_entities([ProscenicMatrixModeSwitch(coordinator)])


class ProscenicMatrixModeSwitch(ProscenicLocalEntity, SwitchEntity):
    """Switch for the matrix cleaning pattern."""

    _attr_translation_key = "matrix_mode"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the switch."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_matrix_mode"

    @property
    def is_on(self) -> bool | None:
        """Return whether matrix mode is on."""
        return self.coordinator.matrix_mode

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn matrix mode on."""
        await self.coordinator.async_set_matrix_mode(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn matrix mode off."""
        await self.coordinator.async_set_matrix_mode(False)
