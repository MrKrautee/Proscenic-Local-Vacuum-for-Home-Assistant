"""Tests for finding rooms by trying room IDs."""
import base64

from protocol import build_room_clean_command
from room_probe import (
    ROOM_NOT_REACHABLE_NOTICE,
    ProbeObserver,
    ProbeResult,
    probe_rooms,
    room_selection_echo,
)

NOT_REACHABLE_PUSHES = [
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
    """Answers room commands like the Q20 Plus and records what was written.

    The command returns the 0x15 echo. The status turns to select_room only
    when the vacuum was not on a room job already, as measured on the device.
    A command sent while an unreachable job is still aborting (before its
    goto_charge was received) is echoed but dropped without any notice.
    """

    def __init__(self, reachable_rooms: set[int]) -> None:
        self.reachable_rooms = reachable_rooms
        self.writes: list[tuple[int, object]] = []
        self.status = "charging"
        self._pending: list[dict] = []

    def set_value(self, index: int, value: object) -> dict | None:
        self.writes.append((index, value))
        if index == 3:
            self.status = "goto_charge"
            return None
        echo = {"dps": {"15": room_selection_echo(str(value))}}
        if self._aborting:
            return echo
        self._pending = []
        if self.status != "select_room":
            self.status = "select_room"
            self._pending.append({"dps": {"5": "select_room"}})
        if _room_id(value) not in self.reachable_rooms:
            self._pending += NOT_REACHABLE_PUSHES
            self.status = "goto_charge"
        return echo

    @property
    def _aborting(self) -> bool:
        return any(push["dps"].get("5") == "goto_charge" for push in self._pending)

    def receive(self) -> dict | None:
        return self._pending.pop(0) if self._pending else None

    @property
    def probed_room_ids(self) -> list[int]:
        return [_room_id(value) for index, value in self.writes if index == 15]


def _room_id(command: object) -> int:
    return base64.b64decode(str(command))[-2]


def _no_sleep(_seconds: float) -> None:
    pass


def _probe(vacuum: FakeVacuum, **kwargs) -> dict[int, ProbeResult]:
    return probe_rooms(
        vacuum, build_room_clean_command, clock=FakeClock(), sleep=_no_sleep, **kwargs
    )


def test_echo_matches_the_captured_report():
    # Room 2 selected from the app: command qgAEFAEBAhg=, report qgAEFQEBAhk=.
    assert room_selection_echo(build_room_clean_command([2])) == "qgAEFQEBAhk="


def test_echo_of_something_else_is_none():
    assert room_selection_echo("not base64!") is None
    assert room_selection_echo("qgABFRU=") is None  # a query, not a command


def test_observer_counts_select_room_as_reachable():
    observer = ProbeObserver()
    observer.update({"5": "select_room"})
    assert observer.result is ProbeResult.REACHABLE


def test_observer_counts_the_echo_as_reachable():
    command = build_room_clean_command([2])
    observer = ProbeObserver(room_selection_echo(command))
    observer.update({"15": "qgAEFQEBAhk="})
    assert observer.result is ProbeResult.REACHABLE


def test_observer_ignores_the_echo_of_another_room():
    observer = ProbeObserver(room_selection_echo(build_room_clean_command([3])))
    observer.update({"15": "qgAEFQEBAhk="})
    assert observer.result is ProbeResult.NO_REACTION


def test_not_reachable_wins_over_a_started_job():
    observer = ProbeObserver()
    observer.update({"5": "select_room"})
    observer.update({"199": ROOM_NOT_REACHABLE_NOTICE})
    assert observer.result is ProbeResult.UNREACHABLE


def test_probe_classifies_rooms_on_one_trip():
    # Rooms 2 and 3 follow while the vacuum is already on a room job, so only
    # the echo tells that they were accepted.
    results = _probe(FakeVacuum(reachable_rooms={1, 2, 3}))
    assert results == {
        1: ProbeResult.REACHABLE,
        2: ProbeResult.REACHABLE,
        3: ProbeResult.REACHABLE,
        4: ProbeResult.UNREACHABLE,
        5: ProbeResult.UNREACHABLE,
        6: ProbeResult.UNREACHABLE,
    }


def test_probe_sends_vacuum_home_only_at_the_end():
    vacuum = FakeVacuum(reachable_rooms={1, 2})
    _probe(vacuum)
    home_writes = [write for write in vacuum.writes if write[0] == 3]
    assert home_writes == [(3, True)]
    assert vacuum.writes[-1] == (3, True)


def test_probe_sends_vacuum_home_when_it_fails():
    class BrokenVacuum(FakeVacuum):
        def receive(self) -> dict | None:
            raise ConnectionError

    vacuum = BrokenVacuum(reachable_rooms={1})
    try:
        _probe(vacuum)
    except ConnectionError:
        pass
    assert vacuum.writes[-1] == (3, True)


def test_probe_bridges_a_gap_of_two_ids():
    # Map seen on a real vacuum: 5 and 6 gone after merging rooms.
    vacuum = FakeVacuum(reachable_rooms={1, 2, 3, 4, 7, 8})
    _probe(vacuum)
    assert vacuum.probed_room_ids == list(range(1, 12))


def test_probe_stops_at_the_highest_id():
    vacuum = FakeVacuum(reachable_rooms=set(range(1, 40)))
    _probe(vacuum, max_room_id=5)
    assert vacuum.probed_room_ids == [1, 2, 3, 4, 5]


def test_probe_waits_for_the_abort_after_an_unreachable_id():
    # Measured: ID 6 sent right after ID 5 was unreachable got dropped by the
    # abort of ID 5 and was counted as reachable.
    vacuum = FakeVacuum(reachable_rooms={4, 7})
    results = _probe(vacuum, first_room_id=4, max_room_id=7)
    assert results == {
        4: ProbeResult.REACHABLE,
        5: ProbeResult.UNREACHABLE,
        6: ProbeResult.UNREACHABLE,
        7: ProbeResult.REACHABLE,
    }
