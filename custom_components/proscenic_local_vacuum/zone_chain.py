"""Decide when to start a follow-up zone after room cleaning.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

from collections.abc import Collection
from enum import Enum


class FollowUpAction(Enum):
    """What to do after a status poll."""

    WAIT = "wait"
    START_ZONE = "start_zone"
    SKIP_ZONE = "skip_zone"


class FollowUpZoneTracker:
    """Track the room cleaning and tell when its follow-up zone should start.

    The zone starts once the room cleaning was seen and the vacuum is heading back
    to or already at the dock. Docked counts too, because the short return trip
    can fall between two polls. Any other status after the room cleaning (e.g.
    paused) means the job did not finish normally, so the zone is skipped.
    """

    def __init__(self, running_status: str, finished_statuses: Collection[str]) -> None:
        """Initialize with the vacuum's room cleaning and finished statuses."""
        self._running_status = running_status
        self._finished_statuses = frozenset(finished_statuses)
        self.room_cleaning_seen = False

    def update(self, status: str) -> FollowUpAction:
        """Feed the latest status and return the next action."""
        if status == self._running_status:
            self.room_cleaning_seen = True
            return FollowUpAction.WAIT
        if not self.room_cleaning_seen:
            return FollowUpAction.WAIT
        if status in self._finished_statuses:
            return FollowUpAction.START_ZONE
        return FollowUpAction.SKIP_ZONE
