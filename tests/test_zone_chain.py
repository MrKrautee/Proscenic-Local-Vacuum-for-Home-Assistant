"""Tests for the follow-up zone decision."""
import pytest

from zone_chain import FollowUpAction, FollowUpZoneTracker

FINISHED = ("goto_charge", "charging", "charge_done")


def _tracker() -> FollowUpZoneTracker:
    return FollowUpZoneTracker("select_room", FINISHED)


def _feed(tracker: FollowUpZoneTracker, statuses: list[str]) -> list[FollowUpAction]:
    return [tracker.update(status) for status in statuses]


def test_waits_while_still_docked_before_room_cleaning_starts():
    assert _feed(_tracker(), ["charging", "charge_done"]) == [FollowUpAction.WAIT] * 2


def test_starts_zone_when_returning_after_room_cleaning():
    actions = _feed(_tracker(), ["charging", "select_room", "select_room", "goto_charge"])
    assert actions[-1] is FollowUpAction.START_ZONE
    assert set(actions[:-1]) == {FollowUpAction.WAIT}


@pytest.mark.parametrize("docked_status", ["charging", "charge_done"])
def test_starts_zone_when_return_trip_was_missed(docked_status):
    assert _feed(_tracker(), ["select_room", docked_status])[-1] is FollowUpAction.START_ZONE


@pytest.mark.parametrize("status", ["paused", "smart", "zone_clean", "sleep"])
def test_skips_zone_when_room_cleaning_ends_otherwise(status):
    assert _feed(_tracker(), ["select_room", status])[-1] is FollowUpAction.SKIP_ZONE
