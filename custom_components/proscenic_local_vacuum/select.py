"""Select entities for Proscenic Local vacuum."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import FAN_SPEEDS
from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Proscenic Local selects from a config entry."""
    async_add_entities([ProscenicSuctionSelect(entry.runtime_data)])


class ProscenicSuctionSelect(ProscenicLocalEntity, SelectEntity):
    """Suction power level, the same setting as the vacuum's fan speed."""

    _attr_translation_key = "suction"
    _attr_options = FAN_SPEEDS

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_suction"

    @property
    def current_option(self) -> str | None:
        """Return the current suction level, if it is a known option."""
        level = self.coordinator.suction_level
        return level if level in self.options else None

    async def async_select_option(self, option: str) -> None:
        """Set the suction level."""
        await self.coordinator.async_set_suction(option)
