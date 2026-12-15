"""Find the vacuum's rooms by trying room IDs one after another.

The vacuum has no local command that returns its room list. Starting a room
job tells whether the vacuum can reach a room, though (measured on a Q20 Plus):

- reachable room:   status turns to ``select_room`` and the vacuum starts cleaning
- unreachable room: status turns to ``select_room``, then DP 199 reports 21015
  ("room not reachable") within a few seconds and the vacuum returns by itself

"Unreachable" covers room IDs that do not exist as well as rooms the map marks
as blocked, for example behind a door that was closed during the last run; the
vacuum keeps that until it drives there again. So an unreachable ID is never
treated as proof that a room does not exist.

A reachable room is sent back to the dock right away. The probe drives the
vacuum briefly out of the dock for every ID, so it is meant for a one-time
setup, started by the user. Room IDs usually start at 1 with few gaps (merging
or splitting rooms leaves some), so the probe stops after a run of unreachable
IDs instead of trying every possible ID.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

from collections.abc import Callable
from enum import Enum
import time
from typing import Any, Protocol

DPS_STATUS = "5"
DPS_RETURN_HOME = "3"
DPS_COMMAND_TRANS = "15"
DPS_NOTICE = "199"

STATUS_SELECT_ROOM = "select_room"
ROOM_NOT_REACHABLE_NOTICE = 21015

FIRST_ROOM_ID = 1
MAX_PROBE_ROOM_ID = 31
# A gap of two IDs was seen on a real map (5 and 6 gone after merging rooms).
STOP_AFTER_UNREACHABLE = 3
PROBE_TIMEOUT = 10.0  # seconds; the not-reachable notice arrived after 1-6 s
SETTLE_TIME = 3.0  # seconds between two IDs, so the vacuum can turn back


class ProbeResult(Enum):
    """Outcome of trying one room ID."""

    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    NO_REACTION = "no_reaction"


class ProbeObserver:
    """Classify the vacuum's pushed DPS updates after a room clean command."""

    def __init__(self) -> None:
        """Start without any observed reaction."""
        self.started = False
        self.not_reachable = False

    def update(self, dps: dict[str, Any]) -> None:
        """Feed one pushed DPS update."""
        if dps.get(DPS_STATUS) == STATUS_SELECT_ROOM:
            self.started = True
        if dps.get(DPS_NOTICE) == ROOM_NOT_REACHABLE_NOTICE:
            self.not_reachable = True

    @property
    def result(self) -> ProbeResult:
        """Return the outcome once the observation window has passed."""
        if self.not_reachable:
            return ProbeResult.UNREACHABLE
        return ProbeResult.REACHABLE if self.started else ProbeResult.NO_REACTION


class ProbeDevice(Protocol):
    """The part of a persistent tinytuya device the probe needs."""

    def set_value(self, index: int, value: Any) -> Any:
        """Write one DPS value."""

    def receive(self) -> Any:
        """Return the next pushed message, or None after the socket timeout."""


def probe_rooms(
    device: ProbeDevice,
    build_room_command: Callable[[list[int]], str],
    max_room_id: int = MAX_PROBE_ROOM_ID,
    stop_after_unreachable: int = STOP_AFTER_UNREACHABLE,
    timeout: float = PROBE_TIMEOUT,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[int, ProbeResult]:
    """Try room IDs from 1 upwards and return what the vacuum did (blocking).

    Stops after ``stop_after_unreachable`` IDs in a row that are not reachable,
    or at ``max_room_id``. The vacuum is sent back after every reachable room.
    """
    results: dict[int, ProbeResult] = {}
    misses_in_a_row = 0
    for room_id in range(FIRST_ROOM_ID, max_room_id + 1):
        result = _probe_room(device, build_room_command, room_id, timeout, clock)
        results[room_id] = result
        if result is ProbeResult.REACHABLE:
            device.set_value(int(DPS_RETURN_HOME), True)
            misses_in_a_row = 0
        else:
            misses_in_a_row += 1
        sleep(SETTLE_TIME)
        if misses_in_a_row >= stop_after_unreachable:
            break
    return results


def _probe_room(
    device: ProbeDevice,
    build_room_command: Callable[[list[int]], str],
    room_id: int,
    timeout: float,
    clock: Callable[[], float],
) -> ProbeResult:
    device.set_value(int(DPS_COMMAND_TRANS), build_room_command([room_id]))
    observer = ProbeObserver()
    deadline = clock() + timeout
    while clock() < deadline and not observer.not_reachable:
        message = device.receive()
        if isinstance(message, dict) and isinstance(message.get("dps"), dict):
            observer.update(message["dps"])
    return observer.result
