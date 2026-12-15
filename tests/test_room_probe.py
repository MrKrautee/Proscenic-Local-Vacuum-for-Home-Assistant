"""Tests for finding rooms by trying room IDs."""
from room_probe import (
    ROOM_NOT_REACHABLE_NOTICE,
    ProbeObserver,
    ProbeResult,
    probe_rooms,
)

REACHABLE_ROOM_PUSHES = [
    {"dps": {"198": 20003}},
    {"dps": {"5": "select_room", "4": "select_room", "1": True}},
]
UNREACHABLE_ROOM_PUSHES = [
    {"dps": {"5": "select_room", "4": "select_room", "1": True}},
    {"dps": {"199": ROOM_NOT_REACHABLE_NOTICE}},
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

    def __init__(self, reachable_rooms: set[int]) -> None:
        self.reachable_rooms = reachable_rooms
        self.writes: list[tuple[int, object]] = []
        self._pending: list[dict] = []

    def set_value(self, index: int, value: object) -> None:
        self.writes.append((index, value))
        if index == 15:
            room_id = int(str(value).removeprefix("room-"))
            pushes = (
                REACHABLE_ROOM_PUSHES
                if room_id in self.reachable_rooms
                else UNREACHABLE_ROOM_PUSHES
            )
            self._pending = list(pushes)

    def receive(self) -> dict | None:
        return self._pending.pop(0) if self._pending else None

    @property
    def probed_room_ids(self) -> list[int]:
        return [
            int(str(value).removeprefix("room-"))
            for index, value in self.writes
            if index == 15
        ]


def _no_sleep(_seconds: float) -> None:
    pass


def _room_command(room_ids: list[int]) -> str:
    return f"room-{room_ids[0]}"


def _probe(vacuum: FakeVacuum, **kwargs) -> dict[int, ProbeResult]:
    return probe_rooms(
        vacuum, _room_command, clock=FakeClock(), sleep=_no_sleep, **kwargs
    )


def test_observer_reports_reachable_room():
    observer = ProbeObserver()
    for push in REACHABLE_ROOM_PUSHES:
        observer.update(push["dps"])
    assert observer.result is ProbeResult.REACHABLE


def test_observer_reports_unreachable_room_even_though_it_started():
    observer = ProbeObserver()
    for push in UNREACHABLE_ROOM_PUSHES:
        observer.update(push["dps"])
    assert observer.result is ProbeResult.UNREACHABLE


def test_observer_without_reaction():
    observer = ProbeObserver()
    observer.update({"8": 90})
    assert observer.result is ProbeResult.NO_REACTION


def test_probe_classifies_each_id():
    results = _probe(FakeVacuum(reachable_rooms={1, 3}))
    assert results == {
        1: ProbeResult.REACHABLE,
        2: ProbeResult.UNREACHABLE,
        3: ProbeResult.REACHABLE,
        4: ProbeResult.UNREACHABLE,
        5: ProbeResult.UNREACHABLE,
        6: ProbeResult.UNREACHABLE,
    }


def test_probe_sends_vacuum_home_after_each_reachable_room():
    vacuum = FakeVacuum(reachable_rooms={1})
    _probe(vacuum, stop_after_unreachable=1)
    assert vacuum.writes == [(15, "room-1"), (3, True), (15, "room-2")]


def test_probe_bridges_a_gap_of_two_ids():
    # Map seen on a real vacuum: 5 and 6 gone after merging rooms.
    vacuum = FakeVacuum(reachable_rooms={1, 2, 3, 4, 7, 8})
    _probe(vacuum)
    assert vacuum.probed_room_ids == list(range(1, 12))


def test_probe_stops_at_the_highest_id():
    vacuum = FakeVacuum(reachable_rooms=set(range(1, 40)))
    _probe(vacuum, max_room_id=5)
    assert vacuum.probed_room_ids == [1, 2, 3, 4, 5]
