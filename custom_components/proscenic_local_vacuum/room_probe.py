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

The vacuum accepts a new room command while it is still driving to the last
one; it then confirms with the 0x15 echo but does not report ``select_room``
again. So the echo counts as acceptance too, and the vacuum is sent back to the
dock only once, after the last ID. The probe drives the vacuum out of the dock,
so it is meant for a one-time setup, started by the user.

After "room not reachable" the vacuum takes about 2.5 seconds to abort the job
and reports ``goto_charge`` when done. A room command sent before that is
echoed but then dropped by the abort without any notice, so the probe waits
for ``goto_charge`` before trying the next ID.

Room IDs usually start at 1 with few gaps (merging or splitting rooms leaves
some), so the probe stops after a run of unreachable IDs instead of trying
every possible ID.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from enum import Enum
import time
from typing import Any, Protocol

DPS_STATUS = "5"
DPS_RETURN_HOME = "3"
DPS_COMMAND_TRANS = "15"
DPS_NOTICE = "199"

STATUS_SELECT_ROOM = "select_room"
STATUS_GOTO_CHARGE = "goto_charge"
ROOM_NOT_REACHABLE_NOTICE = 21015

FIRST_ROOM_ID = 1
MAX_PROBE_ROOM_ID = 31
# A gap of two IDs was seen on a real map (5 and 6 gone after merging rooms).
STOP_AFTER_UNREACHABLE = 3
PROBE_TIMEOUT = 7.0  # seconds; the not-reachable notice arrived after 1-6 s
SETTLE_TIME = 1.0  # seconds between two IDs
ABORT_TIMEOUT = 6.0  # seconds; goto_charge followed the notice after ~2.5 s

_ROOM_CLEAN_COMMAND = 0x14
_ROOM_SELECTION_REPORT = 0x15
_V1_COMMAND_INDEX = 3  # AA | length (2 bytes) | command


class ProbeResult(Enum):
    """Outcome of trying one room ID."""

    REACHABLE = "reachable"
    UNREACHABLE = "unreachable"
    NO_REACTION = "no_reaction"


def room_selection_echo(command: str) -> str | None:
    """Return the 0x15 echo the vacuum sends for a v1 room clean command."""
    try:
        frame = bytearray(base64.b64decode(command, validate=True))
    except (binascii.Error, ValueError):
        return None
    is_room_command = (
        len(frame) > _V1_COMMAND_INDEX + 1
        and frame[_V1_COMMAND_INDEX] == _ROOM_CLEAN_COMMAND
    )
    if not is_room_command:
        return None
    frame[_V1_COMMAND_INDEX] = _ROOM_SELECTION_REPORT
    frame[-1] = sum(frame[_V1_COMMAND_INDEX:-1]) & 0xFF
    return base64.b64encode(bytes(frame)).decode()


class ProbeObserver:
    """Classify the vacuum's DPS updates after a room clean command."""

    def __init__(self, expected_echo: str | None = None) -> None:
        """Start without any observed reaction."""
        self.expected_echo = expected_echo
        self.started = False
        self.not_reachable = False
        self.aborted = False

    def update(self, dps: dict[str, Any]) -> None:
        """Feed one DPS update, pushed or returned by the command."""
        if dps.get(DPS_STATUS) == STATUS_SELECT_ROOM:
            self.started = True
        if self.expected_echo and dps.get(DPS_COMMAND_TRANS) == self.expected_echo:
            self.started = True
        if dps.get(DPS_NOTICE) == ROOM_NOT_REACHABLE_NOTICE:
            self.not_reachable = True
        if self.not_reachable and dps.get(DPS_STATUS) == STATUS_GOTO_CHARGE:
            self.aborted = True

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
    first_room_id: int = FIRST_ROOM_ID,
    max_room_id: int = MAX_PROBE_ROOM_ID,
    stop_after_unreachable: int = STOP_AFTER_UNREACHABLE,
    timeout: float = PROBE_TIMEOUT,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[int, ProbeResult]:
    """Try room IDs upwards and return what the vacuum did (blocking).

    Stops after ``stop_after_unreachable`` IDs in a row that are not reachable,
    or at ``max_room_id``, then sends the vacuum back to the dock.
    """
    results: dict[int, ProbeResult] = {}
    misses_in_a_row = 0
    try:
        for room_id in range(first_room_id, max_room_id + 1):
            result = _probe_room(device, build_room_command, room_id, timeout, clock)
            results[room_id] = result
            if result is ProbeResult.REACHABLE:
                misses_in_a_row = 0
            else:
                misses_in_a_row += 1
            if misses_in_a_row >= stop_after_unreachable:
                break
            sleep(SETTLE_TIME)
    finally:
        device.set_value(int(DPS_RETURN_HOME), True)
    return results


def _probe_room(
    device: ProbeDevice,
    build_room_command: Callable[[list[int]], str],
    room_id: int,
    timeout: float,
    clock: Callable[[], float],
) -> ProbeResult:
    command = build_room_command([room_id])
    observer = ProbeObserver(room_selection_echo(command))
    _feed(observer, device.set_value(int(DPS_COMMAND_TRANS), command))
    deadline = clock() + timeout
    while clock() < deadline and not observer.not_reachable:
        _feed(observer, device.receive())
    if observer.not_reachable:
        _wait_for_abort(device, observer, clock)
    return observer.result


def _wait_for_abort(
    device: ProbeDevice, observer: ProbeObserver, clock: Callable[[], float]
) -> None:
    deadline = clock() + ABORT_TIMEOUT
    while clock() < deadline and not observer.aborted:
        _feed(observer, device.receive())


def _feed(observer: ProbeObserver, message: Any) -> None:
    if isinstance(message, dict) and isinstance(message.get("dps"), dict):
        observer.update(message["dps"])
