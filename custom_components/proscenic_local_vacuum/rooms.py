"""Room list configured in the options flow.

Users enter one room per line as ``<room id> = <name>`` (``:`` works too), e.g.::

    2 = Kitchen
    4 = Living room

The rooms are stored in the config entry options as a list of dicts.
This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

MAX_ROOM_ID = 0xFF

_LINE_PATTERN = re.compile(r"^\s*(\d+)\s*[=:]\s*(.+?)\s*$")


@dataclass(frozen=True)
class Room:
    """A room on the vacuum's map."""

    room_id: int
    name: str


class RoomParseError(ValueError):
    """Raised when the room text cannot be parsed."""


def parse_rooms(text: str) -> list[Room]:
    """Parse the options text into rooms, ignoring blank lines.

    Raises:
        RoomParseError: For malformed lines, out-of-range or duplicate ids.
    """
    rooms: list[Room] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        match = _LINE_PATTERN.match(line)
        if match is None:
            raise RoomParseError(f"line {line_number}: expected '<id> = <name>'")
        room_id = int(match.group(1))
        if room_id > MAX_ROOM_ID:
            raise RoomParseError(f"line {line_number}: room id must be 0-{MAX_ROOM_ID}")
        if any(room.room_id == room_id for room in rooms):
            raise RoomParseError(f"line {line_number}: room id {room_id} is used twice")
        rooms.append(Room(room_id=room_id, name=match.group(2)))
    return rooms


def format_rooms(rooms: list[Room]) -> str:
    """Render rooms back into the options text format."""
    return "\n".join(f"{room.room_id} = {room.name}" for room in rooms)


def rooms_to_options(rooms: list[Room]) -> list[dict[str, Any]]:
    """Convert rooms into a JSON-serializable form for the config entry."""
    return [{"id": room.room_id, "name": room.name} for room in rooms]


def rooms_from_options(raw: list[dict[str, Any]] | None) -> list[Room]:
    """Read rooms stored by rooms_to_options; missing options mean no rooms."""
    return [Room(room_id=int(item["id"]), name=str(item["name"])) for item in raw or []]
