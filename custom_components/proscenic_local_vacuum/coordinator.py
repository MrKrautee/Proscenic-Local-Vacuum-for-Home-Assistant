"""DataUpdateCoordinator for Proscenic Local vacuum."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
import threading
from typing import Any

import tinytuya

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .cleaning_passes import resolve_room_passes
from .const import (
    DPS_AUTO_EMPTY,
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MAC,
    CONF_POLL_INTERVAL,
    CONF_PROTOCOL_VERSION,
    CONF_ROOMS,
    CONF_UNREACHABLE_ROOMS,
    CONF_ZONES,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
    DPS_COMMAND_TRANS,
    DPS_EMPTY_BIN,
    DPS_LOCATION,
    DPS_MATRIX_MODE,
    DPS_MODE_COMMAND,
    DPS_PAUSE,
    DPS_RETURN_HOME,
    DPS_START_CLEAN,
    DPS_STATUS,
    DPS_SUCTION,
    MODE_SMART,
    STATUS_CHARGE_DONE,
    STATUS_CHARGING,
    STATUS_GOTO_CHARGE,
    STATUS_SELECT_ROOM,
)
from .device import async_scan_lan, create_device, fetch_status
from .map_targets import (
    MapTarget,
    add_discovered_rooms,
    rename_target,
    targets_from_options,
    targets_to_options,
)
from .protocol import (
    RoomName,
    ZoneList,
    build_room_clean_command,
    build_room_name_command,
    build_room_selection_query,
    build_zone_clean_command,
    build_zone_list_command,
    parse_room_name,
    parse_room_selection,
    parse_zone_list,
    rename_zone,
)
from .push_listener import PushListener
from .room_probe import ProbeResult, probe_rooms
from .zone_chain import FollowUpAction, FollowUpZoneTracker

_LOGGER = logging.getLogger(__name__)

COMMAND_RETRY_DELAY = 0.5  # seconds between retries
MAX_COMMAND_RETRIES = 3

# Follow-up zone after room cleaning: the vacuum must be caught right when it
# heads back to the dock, so poll much faster than the regular interval.
CHAIN_POLL_INTERVAL = 2  # seconds
CHAIN_START_TIMEOUT = timedelta(minutes=1)
CHAIN_MAX_DURATION = timedelta(hours=1)
STATUS_POLL_ATTEMPTS = 3
# Regular polls: one quick retry before the vacuum counts as unavailable.
POLL_ATTEMPTS = 2
POLL_RETRY_DELAY = 1.0  # seconds
FINISHED_STATUSES = (STATUS_GOTO_CHARGE, STATUS_CHARGING, STATUS_CHARGE_DONE)

# LAN rediscovery can take up to SCAN_TIME; avoid hammering the network.
HOST_RESOLVE_COOLDOWN = timedelta(minutes=5)

type ProscenicConfigEntry = ConfigEntry[ProscenicLocalCoordinator]


PROBE_NOTIFICATION_TITLE = "Proscenic room search"
PROBE_STARTED_MESSAGE = (
    "Searching rooms. The vacuum drives to one room after another and "
    "the Proscenic app shows \"room not reachable\" for IDs it cannot reach. "
    "This takes a minute or two."
)
PROBE_FINISHED_MESSAGE = (
    "Room search finished.\n\n"
    "Reachable rooms: {reachable}\n\n"
    "Not reachable: {unreachable}\n\n"
    "A room behind a door that was closed during the last run counts as not "
    "reachable until the vacuum has driven there again. Add such rooms under "
    "Configure, or search again later."
)
PROBE_FAILED_MESSAGE = "Room search failed: the vacuum did not react."


def _ids_with(results: dict[int, ProbeResult], wanted: ProbeResult) -> tuple[int, ...]:
    return tuple(room_id for room_id, result in results.items() if result is wanted)


def _format_ids(room_ids: tuple[int, ...]) -> str:
    return ", ".join(str(room_id) for room_id in room_ids) or "none"


def _add_listener(
    listeners: list[Callable[[], None]], listener: Callable[[], None]
) -> Callable[[], None]:
    listeners.append(listener)

    def remove_listener() -> None:
        listeners.remove(listener)

    return remove_listener


def get_poll_interval(entry: ConfigEntry) -> timedelta:
    """Return the configured polling interval for an entry."""
    return timedelta(
        seconds=entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
    )


def get_rooms(entry: ConfigEntry) -> list[MapTarget]:
    """Return the rooms configured for an entry."""
    return targets_from_options(entry.options.get(CONF_ROOMS))


def get_zones(entry: ConfigEntry) -> list[MapTarget]:
    """Return the saved zones configured for an entry."""
    return targets_from_options(entry.options.get(CONF_ZONES))


class ProscenicLocalCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for polling Proscenic Local vacuum data."""

    config_entry: ProscenicConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ProscenicConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=get_poll_interval(entry),
        )
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self._host: str = entry.data[CONF_HOST]
        self._local_key: str = entry.data[CONF_LOCAL_KEY]
        self._protocol_version: float = float(
            entry.data.get(CONF_PROTOCOL_VERSION, DEFAULT_PROTOCOL_VERSION)
        )
        self.device_mac: str | None = None
        if raw_mac := entry.data.get(CONF_MAC):
            try:
                self.device_mac = format_mac(str(raw_mac))
            except ValueError:
                _LOGGER.warning("Invalid stored MAC ignored: %s", raw_mac)
        self._last_host_resolve_attempt: datetime | None = None
        self._lock = asyncio.Lock()
        # Editing rooms or zones in the options reloads the entry; rooms can
        # also grow at runtime when the vacuum reports an unknown room.
        self.rooms: list[MapTarget] = get_rooms(entry)
        self.zones: list[MapTarget] = get_zones(entry)
        self._room_listeners: list[Callable[[], None]] = []
        self._zone_listeners: list[Callable[[], None]] = []
        # The vacuum's zone list as last pushed; None while it may be outdated.
        self._zone_list: ZoneList | None = None
        self._last_status: str | None = None
        self.probing_rooms = False
        # Pass count for room buttons from the passes select; None = automatic.
        self.button_passes: int | None = None
        self._unreachable_room_ids: set[int] = set(
            entry.options.get(CONF_UNREACHABLE_ROOMS, [])
        )
        self._zone_chain_task: asyncio.Task[None] | None = None

    def _create_device(self) -> tinytuya.Device:
        return create_device(
            self._host, self.device_id, self._local_key, self._protocol_version
        )

    def _fetch_status(self) -> dict[str, Any]:
        dps = fetch_status(self._create_device())
        _LOGGER.debug("Got vacuum status: %s", dps)
        return dps

    def _mac_matches_discovered(self, discovered_mac: str | None) -> bool:
        if not self.device_mac or not discovered_mac:
            return True
        try:
            return format_mac(discovered_mac) == self.device_mac
        except ValueError:
            return True

    async def _async_try_resolve_host(self) -> bool:
        """Find the vacuum on the LAN after a failed poll; persist host if it changed.

        Tuya broadcasts carry the device ID but usually not the MAC, so the device
        is matched by ID; the stored MAC is only checked when a broadcast has one.

        Returns:
            True if the host was updated and the caller should retry immediately.
        """
        now = dt_util.utcnow()
        if (
            self._last_host_resolve_attempt is not None
            and now - self._last_host_resolve_attempt < HOST_RESOLVE_COOLDOWN
        ):
            return False

        self._last_host_resolve_attempt = now

        found = next(
            (
                device
                for device in await async_scan_lan(self.hass, self.device_id)
                if device.device_id == self.device_id
            ),
            None,
        )
        if found is None:
            _LOGGER.debug("LAN discovery did not find device %s", self.device_id)
            return False

        if not self._mac_matches_discovered(found.mac):
            _LOGGER.warning(
                "Ignoring LAN discovery result for %s: MAC mismatch (expected %s, got %s)",
                self.device_id,
                self.device_mac,
                found.mac,
            )
            return False

        new_ip = found.ip
        if new_ip == self._host:
            return False

        _LOGGER.warning(
            "Updating vacuum host after failed poll: %s -> %s", self._host, new_ip
        )
        self._host = new_ip
        self.hass.config_entries.async_update_entry(
            self.config_entry, data={**self.config_entry.data, CONF_HOST: new_ip}
        )
        return True

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from the vacuum, rediscovering its IP if it moved.

        A failed poll is retried once right away: the vacuum sometimes answers
        with an unreadable payload, e.g. while another client connects, and
        should not show as unavailable until the next regular poll for that.
        """
        async with self._lock:
            for attempt in range(1, POLL_ATTEMPTS + 1):
                try:
                    data = await self.hass.async_add_executor_job(self._fetch_status)
                except Exception as err:
                    error: Exception = err
                    _LOGGER.debug("Status poll %d failed: %s", attempt, err)
                    if attempt < POLL_ATTEMPTS:
                        await asyncio.sleep(POLL_RETRY_DELAY)
                else:
                    self._last_host_resolve_attempt = None
                    return self._merge_dps(data)

            if await self._async_try_resolve_host():
                try:
                    data = await self.hass.async_add_executor_job(self._fetch_status)
                except Exception as err:
                    error = err
                else:
                    self._last_host_resolve_attempt = None
                    return self._merge_dps(data)

            raise UpdateFailed(f"Error communicating with vacuum: {error}") from error

    @callback
    def async_setup_room_discovery(self) -> None:
        """Learn rooms from the vacuum's room selection reports.

        The vacuum has no local query for its room list, only for the last
        room selection, which it keeps after the job ends. It is queried once
        now and on every status change, so even a short room job started from
        the Proscenic app between two polls is picked up afterwards.
        """
        self.config_entry.async_on_unload(
            self.async_add_listener(self._async_check_status_changed)
        )
        self._async_schedule_room_discovery()

    @callback
    def async_add_room_listener(
        self, listener: Callable[[], None]
    ) -> Callable[[], None]:
        """Call listener whenever rooms were added or renamed; return an unsubscribe."""
        return _add_listener(self._room_listeners, listener)

    @callback
    def async_add_zone_listener(
        self, listener: Callable[[], None]
    ) -> Callable[[], None]:
        """Call listener whenever the zones changed; return an unsubscribe."""
        return _add_listener(self._zone_listeners, listener)

    @callback
    def async_start_push_listener(self) -> None:
        """Listen for pushed messages on a persistent connection until unload.

        Pushed values update the state right away. The saved zone list and
        room names set in the app are only available this way: the vacuum
        pushes the zone list when the app opens the map and after every zone
        change, and a room's name when it is renamed.
        """
        loop = self.hass.loop
        listener = PushListener(
            self._create_device,
            on_dps=lambda dps: loop.call_soon_threadsafe(self._async_handle_push, dps),
            on_connected=lambda connected: loop.call_soon_threadsafe(
                self._async_handle_push_connection, connected
            ),
        )
        thread = threading.Thread(
            target=listener.run, name=f"{DOMAIN} push listener", daemon=True
        )
        thread.start()
        self.config_entry.async_on_unload(listener.stop)

    @callback
    def _async_handle_push(self, dps: dict[str, Any]) -> None:
        _LOGGER.debug("Pushed values: %s", dps)
        self.async_set_updated_data(self._merge_dps(dps))
        report = dps.get(DPS_COMMAND_TRANS)
        if (zone_list := parse_zone_list(report)) is not None:
            self._async_apply_zone_list(zone_list)
        elif (room_name := parse_room_name(report)) is not None:
            self._async_apply_room_name(room_name)

    @callback
    def _async_apply_room_name(self, room_name: RoomName) -> None:
        room_id, name = room_name.room_id, room_name.name
        if any(room.target_id == room_id for room in self.rooms):
            rooms = rename_target(self.rooms, room_id, name)
        elif room_id not in self._unreachable_room_ids:
            rooms = [*self.rooms, MapTarget(room_id, name)]
        else:
            return
        if rooms == self.rooms:
            return
        _LOGGER.info("Room %s is named %s on the vacuum", room_id, name)
        self._async_save_rooms(rooms)
        for listener in list(self._room_listeners):
            listener()

    @callback
    def _async_handle_push_connection(self, connected: bool) -> None:
        _LOGGER.debug("Push connection %s", "open" if connected else "lost")
        if not connected:
            # Zone changes pushed while disconnected were missed.
            self._zone_list = None

    @callback
    def _async_apply_zone_list(self, zone_list: ZoneList) -> None:
        self._zone_list = zone_list
        zones = [MapTarget(zone.zone_id, zone.name) for zone in zone_list.zones]
        if zones == self.zones:
            return
        _LOGGER.info(
            "Zones from the vacuum: %s",
            ", ".join(f"{zone.target_id} = {zone.name}" for zone in zones) or "none",
        )
        self.zones = zones
        # No update listener is registered, so this does not reload the entry.
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options={**self.config_entry.options, CONF_ZONES: targets_to_options(zones)},
        )
        for listener in list(self._zone_listeners):
            listener()

    @callback
    def _async_check_status_changed(self) -> None:
        status, previous = self.status, self._last_status
        self._last_status = status
        if previous is not None and status != previous:
            self._async_schedule_room_discovery()

    @callback
    def _async_schedule_room_discovery(self) -> None:
        self.config_entry.async_create_background_task(
            self.hass, self.async_discover_rooms(), name=f"{DOMAIN} room discovery"
        )

    async def async_discover_rooms(self) -> None:
        """Ask the vacuum for its last room selection and add unknown rooms."""
        async with self._lock:
            try:
                result = await self.hass.async_add_executor_job(
                    self._send_single_value,
                    DPS_COMMAND_TRANS,
                    build_room_selection_query(),
                )
            except Exception as err:  # tinytuya raises various socket errors
                _LOGGER.debug("Room selection query failed: %s", err)
                return

        dps = result.get("dps") if isinstance(result, dict) else None
        report = dps.get(DPS_COMMAND_TRANS) if isinstance(dps, dict) else None
        if (selection := parse_room_selection(report)) is None:
            _LOGGER.debug("No room selection in query response: %s", result)
            return
        self._async_add_rooms(selection.room_ids)

    async def async_probe_rooms(self) -> None:
        """Find rooms by starting a room job for each candidate ID.

        Drives the vacuum briefly out of the dock for every ID, see room_probe.
        Reachable rooms are added; unreachable IDs are only kept out of room
        discovery, since a closed door makes an existing room unreachable too.

        Raises:
            HomeAssistantError: If the vacuum did not react at all.
        """
        if self.probing_rooms:
            _LOGGER.debug("Room probe already running")
            return
        self.probing_rooms = True
        self._async_notify_probe(PROBE_STARTED_MESSAGE)
        try:
            async with self._lock:
                results = await self.hass.async_add_executor_job(self._probe_rooms)
                reachable = _ids_with(results, ProbeResult.REACHABLE)
                unreachable = _ids_with(results, ProbeResult.UNREACHABLE)
                # Saved before the lock is released: discovery queries queued
                # during the probe would otherwise see the last probed ID.
                self._unreachable_room_ids = (
                    self._unreachable_room_ids | set(unreachable)
                ) - set(reachable)
                self._async_save_rooms(self.rooms)
        except Exception:
            self._async_notify_probe(PROBE_FAILED_MESSAGE)
            raise
        finally:
            self.probing_rooms = False

        _LOGGER.info(
            "Room probe: %s",
            ", ".join(f"{room}={result.value}" for room, result in results.items()),
        )
        if not reachable and not unreachable:
            self._async_notify_probe(PROBE_FAILED_MESSAGE)
            raise HomeAssistantError("The vacuum did not react to the room probe")
        self._async_add_rooms(reachable)
        self._async_notify_probe(
            PROBE_FINISHED_MESSAGE.format(
                reachable=_format_ids(reachable),
                unreachable=_format_ids(unreachable),
            )
        )

    @callback
    def _async_notify_probe(self, message: str) -> None:
        persistent_notification.async_create(
            self.hass,
            message,
            title=PROBE_NOTIFICATION_TITLE,
            notification_id=f"{DOMAIN}_{self.device_id}_room_search",
        )

    def _probe_rooms(self) -> dict[int, ProbeResult]:
        device = self._create_device()
        device.set_socketPersistent(True)
        try:
            return probe_rooms(device, build_room_clean_command)
        finally:
            device.close()

    async def async_rename_room(self, room_id: int, name: str) -> None:
        """Rename a room in the Proscenic app and in the room list.

        Raises:
            HomeAssistantError: If the vacuum could not be reached.
        """
        try:
            command = build_room_name_command(room_id, name)
        except ValueError as err:
            raise HomeAssistantError(f"Invalid room name: {err}") from err
        await self._async_send_command(
            self._send_single_value, DPS_COMMAND_TRANS, command
        )
        _LOGGER.info("Renamed room %s to %s on the vacuum", room_id, name)
        self._async_save_rooms(rename_target(self.rooms, room_id, name))

    async def async_rename_zone(self, zone_id: int, name: str) -> None:
        """Rename a saved zone in the Proscenic app and in the zone list.

        The vacuum only accepts the whole zone list, so this needs the list it
        pushed since the push connection was last (re)opened; an older list
        could undo zone changes made in the app.

        Raises:
            HomeAssistantError: If the zone list is unknown, the zone or name
                is invalid, or the vacuum could not be reached.
        """
        if self._zone_list is None:
            raise HomeAssistantError(
                "The vacuum has not sent its zone list yet. Open the map in the "
                "Proscenic app once, then rename the zone again."
            )
        try:
            renamed = rename_zone(self._zone_list, zone_id, name)
            command = build_zone_list_command(renamed)
        except ValueError as err:
            raise HomeAssistantError(f"Cannot rename zone {zone_id}: {err}") from err
        await self._async_send_command(
            self._send_single_value, DPS_COMMAND_TRANS, command
        )
        _LOGGER.info("Renamed zone %s to %s on the vacuum", zone_id, name)
        self._async_apply_zone_list(renamed)

    @callback
    def _async_save_rooms(self, rooms: list[MapTarget]) -> None:
        self.rooms = rooms
        # No update listener is registered, so this does not reload the entry.
        options = {
            **self.config_entry.options,
            CONF_ROOMS: targets_to_options(rooms),
            CONF_UNREACHABLE_ROOMS: sorted(self._unreachable_room_ids),
        }
        self.hass.config_entries.async_update_entry(self.config_entry, options=options)

    @callback
    def _async_add_rooms(self, room_ids: tuple[int, ...]) -> None:
        # The vacuum reports any selected ID, even one it could not reach.
        room_ids = tuple(
            room_id for room_id in room_ids if room_id not in self._unreachable_room_ids
        )
        rooms = add_discovered_rooms(self.rooms, room_ids)
        if rooms == self.rooms:
            return
        _LOGGER.info(
            "Discovered rooms: %s",
            ", ".join(room.name for room in rooms[len(self.rooms) :]),
        )
        self._async_save_rooms(rooms)
        for listener in list(self._room_listeners):
            listener()

    async def async_start_cleaning(self) -> None:
        """Start smart cleaning."""
        self._cancel_zone_chain()
        await self._async_send_command(
            self._send_multi_value,
            {DPS_START_CLEAN: True, DPS_MODE_COMMAND: MODE_SMART},
        )

    async def async_clean_rooms(
        self,
        room_ids: list[int],
        passes: int | None = None,
        then_zone_id: int | None = None,
    ) -> None:
        """Start cleaning the given rooms, optionally followed by a saved zone.

        Without an explicit pass count, matrix mode cleans two passes so the
        second one runs across the first. The follow-up zone is started as soon
        as the vacuum heads back to the dock after the rooms, so it turns
        around instead of docking first.

        Raises:
            ValueError: If the room ids, passes or zone id are out of range.
        """
        room_command = build_room_clean_command(
            room_ids, resolve_room_passes(passes, self.matrix_mode)
        )
        zone_command = (
            build_zone_clean_command(then_zone_id) if then_zone_id is not None else None
        )
        self._cancel_zone_chain()
        await self._async_send_command(
            self._send_single_value, DPS_COMMAND_TRANS, room_command
        )
        if zone_command is not None:
            self._zone_chain_task = self.config_entry.async_create_background_task(
                self.hass,
                self._async_clean_zone_after_rooms(zone_command),
                name=f"{DOMAIN} follow-up zone {then_zone_id}",
            )

    async def async_clean_zone(self, zone_id: int) -> None:
        """Start cleaning a zone saved in the Proscenic app.

        Raises:
            ValueError: If the zone id is out of range.
        """
        command = build_zone_clean_command(zone_id)
        self._cancel_zone_chain()
        await self._async_send_command(
            self._send_single_value, DPS_COMMAND_TRANS, command
        )

    async def async_empty_dust_bin(self) -> None:
        """Let the dock empty the dust bin now, as the app's button does.

        The vacuum reports collecting_dust while the dock empties the bin and
        turns DPS 38 off again when done (about 20 seconds).
        """
        await self._async_send_command(self._send_single_value, DPS_EMPTY_BIN, True)

    async def async_pause(self) -> None:
        """Pause cleaning."""
        self._cancel_zone_chain()
        await self._async_send_command(self._send_single_value, DPS_PAUSE, True)

    async def async_return_home(self) -> None:
        """Return to charging dock."""
        self._cancel_zone_chain()
        await self._async_send_command(self._send_single_value, DPS_RETURN_HOME, True)

    @callback
    def _cancel_zone_chain(self) -> None:
        """Drop a pending follow-up zone; any new command supersedes it."""
        if self._zone_chain_task is not None and not self._zone_chain_task.done():
            _LOGGER.debug("Cancelling pending follow-up zone")
            self._zone_chain_task.cancel()
        self._zone_chain_task = None

    async def _async_clean_zone_after_rooms(self, zone_command: str) -> None:
        """Wait until the room cleaning ends, then start the follow-up zone.

        Every outcome other than starting the zone is logged as a warning so a
        skipped zone can be diagnosed from the regular log.
        """
        try:
            await self._async_wait_and_start_zone(zone_command)
        except asyncio.CancelledError:
            _LOGGER.warning(
                "Follow-up zone cancelled: another command was sent "
                "or the integration was reloaded"
            )
            raise

    async def _async_wait_and_start_zone(self, zone_command: str) -> None:
        tracker = FollowUpZoneTracker(STATUS_SELECT_ROOM, FINISHED_STATUSES)
        started_at = dt_util.utcnow()
        while dt_util.utcnow() - started_at < CHAIN_MAX_DURATION:
            await asyncio.sleep(CHAIN_POLL_INTERVAL)
            status = await self._async_poll_status()
            if status is None:
                continue
            action = tracker.update(status)
            if action is FollowUpAction.START_ZONE:
                _LOGGER.info("Room cleaning finished (%s); starting follow-up zone", status)
                try:
                    await self._async_send_command(
                        self._send_single_value, DPS_COMMAND_TRANS, zone_command
                    )
                except HomeAssistantError as err:
                    _LOGGER.warning("Could not start follow-up zone: %s", err)
                return
            if action is FollowUpAction.SKIP_ZONE:
                _LOGGER.warning(
                    "Room cleaning ended with status '%s'; skipping follow-up zone",
                    status,
                )
                return
            if (
                not tracker.room_cleaning_seen
                and dt_util.utcnow() - started_at > CHAIN_START_TIMEOUT
            ):
                _LOGGER.warning(
                    "Room cleaning did not start (status '%s'); skipping follow-up zone",
                    status,
                )
                return
        _LOGGER.warning("Room cleaning took too long; skipping follow-up zone")

    async def _async_poll_status(self) -> str | None:
        """Fetch the status outside the regular schedule.

        The vacuum sometimes answers with an unrelated push message instead of
        its full status, so polls without a status are retried a few times.

        Returns:
            The status, or None if the vacuum did not report one.
        """
        for _ in range(STATUS_POLL_ATTEMPTS):
            try:
                async with self._lock:
                    dps = await self.hass.async_add_executor_job(self._fetch_status)
            except Exception as err:  # noqa: BLE001 - transient errors are retried
                _LOGGER.debug("Status poll for follow-up zone failed: %s", err)
                continue
            self.async_set_updated_data(self._merge_dps(dps))
            if (status := dps.get(DPS_STATUS)) is not None:
                return status
            _LOGGER.debug("Status poll returned no status: %s", dps)
        return None

    def _merge_dps(self, dps: dict[str, Any]) -> dict[str, Any]:
        """Merge a (possibly partial) DPS response into the known values."""
        return {**(self.data or {}), **dps}

    async def async_set_suction(self, suction: str) -> None:
        """Set suction power level (gentle, normal, strong)."""
        await self._async_set_setting(DPS_SUCTION, suction)

    async def async_set_auto_empty(self, runs: int) -> None:
        """Set after how many cleaning runs the dock empties the bin (0 = off)."""
        await self._async_set_setting(DPS_AUTO_EMPTY, runs)

    async def async_set_matrix_mode(self, enabled: bool) -> None:
        """Turn the matrix (criss-cross) cleaning pattern on or off."""
        await self._async_set_setting(DPS_MATRIX_MODE, enabled)

    async def _async_set_setting(self, dps_id: str, value: Any) -> None:
        """Write a setting and use the new value right away.

        The refresh after a command is debounced and may come seconds later; a
        room job started in between (e.g. right after turning on matrix mode)
        would otherwise still see the old value.
        """
        await self._async_send_command(
            self._send_single_value, dps_id, value, assumed={dps_id: value}
        )

    async def _async_send_command(
        self,
        send: Callable[..., dict | None],
        *args: Any,
        assumed: dict[str, Any] | None = None,
    ) -> None:
        """Send a command with retries, then refresh the state.

        Args:
            assumed: DPS values to apply as soon as the command was accepted.

        Raises:
            HomeAssistantError: If every attempt failed.
        """
        last_error: str | None = None
        async with self._lock:
            for attempt in range(1, MAX_COMMAND_RETRIES + 1):
                try:
                    result = await self.hass.async_add_executor_job(send, *args)
                except Exception as err:
                    last_error = str(err)
                else:
                    # tinytuya often returns an empty response even on success,
                    # so only explicit error payloads count as failures.
                    if not self._is_error_response(result):
                        _LOGGER.debug("Command %s sent (result: %s)", args, result)
                        break
                    last_error = str(result)

                _LOGGER.warning(
                    "Command %s failed (attempt %d/%d): %s",
                    args,
                    attempt,
                    MAX_COMMAND_RETRIES,
                    last_error,
                )
                if attempt < MAX_COMMAND_RETRIES:
                    await asyncio.sleep(COMMAND_RETRY_DELAY)
            else:
                raise HomeAssistantError(
                    f"Failed to send command to vacuum after {MAX_COMMAND_RETRIES} "
                    f"attempts: {last_error}"
                )

        if assumed:
            self.async_set_updated_data(self._merge_dps(assumed))

        # The refresh takes the lock itself, so it must run after releasing it.
        await asyncio.sleep(1.0)
        await self.async_request_refresh()

    @staticmethod
    def _is_error_response(result: dict | None) -> bool:
        """Return True if tinytuya returned an explicit error payload."""
        return isinstance(result, dict) and any(
            key in result for key in ("Error", "Err", "error")
        )

    def _send_single_value(self, dps_id: str, value: Any) -> dict | None:
        """Send a single DPS value (blocking)."""
        return self._create_device().set_value(int(dps_id), value)

    def _send_multi_value(self, dps_values: dict[str, Any]) -> dict | None:
        """Send multiple DPS values in one command (blocking)."""
        device = self._create_device()
        payload = device.generate_payload(tinytuya.CONTROL, dps_values)
        return device.send(payload)

    @property
    def status(self) -> str | None:
        """Get current vacuum status."""
        return self.data.get(DPS_STATUS) if self.data else None

    @property
    def suction_level(self) -> str | None:
        """Get current suction level."""
        return self.data.get(DPS_SUCTION) if self.data else None

    @property
    def auto_empty_runs(self) -> int | None:
        """Return the auto-empty setting, or None if the vacuum lacks it."""
        return self.data.get(DPS_AUTO_EMPTY) if self.data else None

    @property
    def matrix_mode(self) -> bool | None:
        """Return whether matrix mode is on, or None if the vacuum lacks it."""
        return self.data.get(DPS_MATRIX_MODE) if self.data else None

    @property
    def location(self) -> str | None:
        """Get current location."""
        return self.data.get(DPS_LOCATION) if self.data else None
