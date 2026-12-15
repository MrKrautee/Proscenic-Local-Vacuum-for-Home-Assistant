"""Select entities for Proscenic Local vacuum."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .auto_empty import (
    AUTO_EMPTY_OPTIONS,
    option_from_runs,
    runs_from_option,
)
from .cleaning_passes import PASSES_AUTO, PASSES_OPTIONS, passes_from_option
from .const import FAN_SPEEDS
from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Proscenic Local selects from a config entry."""
    coordinator = entry.runtime_data
    entities: list[SelectEntity] = [
        ProscenicSuctionSelect(coordinator),
        ProscenicPassesSelect(coordinator),
    ]
    # Only models with a self-emptying dock report the auto-empty DPS.
    if coordinator.auto_empty_runs is not None:
        entities.append(ProscenicAutoEmptySelect(coordinator))
    async_add_entities(entities)


class ProscenicSuctionSelect(ProscenicLocalEntity, SelectEntity):
    """Suction power level, the same setting as the vacuum's fan speed."""

    _attr_entity_category = EntityCategory.CONFIG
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


class ProscenicPassesSelect(ProscenicLocalEntity, SelectEntity, RestoreEntity):
    """Cleaning passes for the room buttons, kept in Home Assistant.

    The vacuum takes the pass count with every room job, so there is no device
    state to read; the choice is restored after a restart instead. "auto" uses
    two passes in matrix mode and one otherwise.
    """

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "passes"
    _attr_options = PASSES_OPTIONS

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_passes"
        self._attr_current_option = PASSES_AUTO

    async def async_added_to_hass(self) -> None:
        """Restore the last choice."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self.options:
            self._apply(last_state.state)

    async def async_select_option(self, option: str) -> None:
        """Use the chosen pass count for the next room jobs."""
        self._apply(option)
        self.async_write_ha_state()

    def _apply(self, option: str) -> None:
        self._attr_current_option = option
        self.coordinator.button_passes = passes_from_option(option)


class ProscenicAutoEmptySelect(ProscenicLocalEntity, SelectEntity):
    """How often the dock empties the dust bin, as in the app."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "auto_empty"
    _attr_options = AUTO_EMPTY_OPTIONS

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_auto_empty"

    @property
    def current_option(self) -> str | None:
        """Return the current setting, if the vacuum reports a known value."""
        return option_from_runs(self.coordinator.auto_empty_runs)

    async def async_select_option(self, option: str) -> None:
        """Set how often the dock empties the bin."""
        await self.coordinator.async_set_auto_empty(runs_from_option(option))
