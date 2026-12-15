"""Tests for finding rooms by trying room IDs."""
from room_probe import (
    ROOM_NOT_FOUND_NOTICE,
    ProbeObserver,
    ProbeResult,
    probe_rooms,
)

EXISTING_ROOM_PUSHES = [
    {"dps": {"198": 20003}},
    {"dps": {"5": "select_room", "4": "select_room", "1": True}},
]
MISSING_ROOM_PUSHES = [
    {"dps": {"5": "select_room", "4": "select_room", "1": True}},
    {"dps": {"199": ROOM_NOT_FOUND_NOTICE}},
    {"dps": {"5": "goto_charge", "3": True}},
]


class FakeClock:
    """Advances one second per call so the probe's timeout loop terminates."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


class FakeVacuum:
    """Replays pushed messages per room ID and records what was written."""

    def __init__(self, existing_rooms: set[int]) -> None:
        self.existing_rooms = existing_rooms
        self.writes: list[tuple[int, object]] = []
        self._pending: list[dict] = []

    def set_value(self, index: int, value: object) -> None:
        self.writes.append((index, value))
        if index == 15:
            room_id = int(str(value).removeprefix("room-"))
            pushes = (
                EXISTING_ROOM_PUSHES
                if room_id in self.existing_rooms
                else MISSING_ROOM_PUSHES
            )
            self._pending = list(pushes)

    def receive(self) -> dict | None:
        return self._pending.pop(0) if self._pending else None


def _no_sleep(_seconds: float) -> None:
    pass


def _room_command(room_ids: list[int]) -> str:
    return f"room-{room_ids[0]}"


def test_observer_reports_existing_room():
    observer = ProbeObserver()
    for push in EXISTING_ROOM_PUSHES:
        observer.update(push["dps"])
    assert observer.result is ProbeResult.EXISTS


def test_observer_reports_missing_room_even_though_it_started():
    observer = ProbeObserver()
    for push in MISSING_ROOM_PUSHES:
        observer.update(push["dps"])
    assert observer.result is ProbeResult.MISSING


def test_observer_without_reaction():
    observer = ProbeObserver()
    observer.update({"8": 90})
    assert observer.result is ProbeResult.NO_REACTION


def test_probe_rooms_classifies_each_id():
    vacuum = FakeVacuum(existing_rooms={1, 3})
    results = probe_rooms(vacuum, [1, 2, 3], _room_command, clock=FakeClock(), sleep=_no_sleep)
    assert results == {
        1: ProbeResult.EXISTS,
        2: ProbeResult.MISSING,
        3: ProbeResult.EXISTS,
    }


def test_probe_rooms_sends_vacuum_home_after_each_existing_room():
    vacuum = FakeVacuum(existing_rooms={1, 3})
    probe_rooms(vacuum, [1, 2, 3], _room_command, clock=FakeClock(), sleep=_no_sleep)
    assert vacuum.writes == [
        (15, "room-1"),
        (3, True),
        (15, "room-2"),
        (15, "room-3"),
        (3, True),
    ]
