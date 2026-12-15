"""Find the vacuum's rooms by trying room IDs one after another.

The vacuum has no local command that returns its room list. Starting a room
job reveals whether a room exists, though (measured on a Q20 Plus):

- existing room: status turns to ``select_room`` and the vacuum starts cleaning
- unknown room:  status turns to ``select_room``, then DP 199 reports 21015
  ("room not reachable") within about 5 seconds and the vacuum returns by itself

An existing room is sent back to the dock right away. The probe drives the
vacuum briefly out of the dock for every ID, so it is meant for a one-time
setup, started by the user.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from enum import Enum
import time
from typing import Any, Protocol

DPS_STATUS = "5"
DPS_RETURN_HOME = "3"
DPS_COMMAND_TRANS = "15"
DPS_NOTICE = "199"

STATUS_SELECT_ROOM = "select_room"
ROOM_NOT_FOUND_NOTICE = 21015

PROBE_ROOM_IDS = range(1, 11)
PROBE_TIMEOUT = 10.0  # seconds; the not-found notice arrived after ~5 s
SETTLE_TIME = 3.0  # seconds between two IDs, so the vacuum can turn back


class ProbeResult(Enum):
    """Outcome of trying one room ID."""

    EXISTS = "exists"
    MISSING = "missing"
    NO_REACTION = "no_reaction"


class ProbeObserver:
    """Classify the vacuum's pushed DPS updates after a room clean command."""

    def __init__(self) -> None:
        """Start without any observed reaction."""
        self.started = False
        self.not_found = False

    def update(self, dps: dict[str, Any]) -> None:
        """Feed one pushed DPS update."""
        if dps.get(DPS_STATUS) == STATUS_SELECT_ROOM:
            self.started = True
        if dps.get(DPS_NOTICE) == ROOM_NOT_FOUND_NOTICE:
            self.not_found = True

    @property
    def result(self) -> ProbeResult:
        """Return the outcome once the observation window has passed."""
        if self.not_found:
            return ProbeResult.MISSING
        return ProbeResult.EXISTS if self.started else ProbeResult.NO_REACTION


class ProbeDevice(Protocol):
    """The part of a persistent tinytuya device the probe needs."""

    def set_value(self, index: int, value: Any) -> Any:
        """Write one DPS value."""

    def receive(self) -> Any:
        """Return the next pushed message, or None after the socket timeout."""


def probe_rooms(
    device: ProbeDevice,
    room_ids: Iterable[int],
    build_room_command: Callable[[list[int]], str],
    timeout: float = PROBE_TIMEOUT,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[int, ProbeResult]:
    """Try each room ID and return what the vacuum did (blocking).

    The vacuum is sent back to the dock after every room that exists.
    """
    results: dict[int, ProbeResult] = {}
    for room_id in room_ids:
        device.set_value(int(DPS_COMMAND_TRANS), build_room_command([room_id]))
        observer = ProbeObserver()
        deadline = clock() + timeout
        while clock() < deadline and not observer.not_found:
            message = device.receive()
            if isinstance(message, dict) and isinstance(message.get("dps"), dict):
                observer.update(message["dps"])
        results[room_id] = observer.result
        if observer.result is ProbeResult.EXISTS:
            device.set_value(int(DPS_RETURN_HOME), True)
        sleep(SETTLE_TIME)
    return results
