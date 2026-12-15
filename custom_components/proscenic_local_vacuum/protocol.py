"""Build the raw sweeper frames sent on the command DPS (15).

Two frame versions are used, both with checksum = sum(command + data) modulo 256:
- v1:  AA | length (2 bytes, big-endian) | command | data... | checksum
- v2:  AA 01 | length (4 bytes, big-endian) | command | data... | checksum
In both, length counts command + data.

Room cleaning (v1, 0x14) data:  passes | room_count | room_id...
The vacuum confirms a room selection with a 0x15 report carrying the same data.
Sending 0x15 without data queries the last room selection; the vacuum answers
with the same 0x15 report. There is no local query for the full room list.

Saved zone cleaning (v2, 0x4C) data:  00 | zone_count | zone_id (4 bytes) | 00 x5
The vacuum confirms with a 0x4D report carrying the same data. The meaning of the
leading and trailing zero bytes is unknown; they are sent as captured from the app.
Only a single zone per command has been verified.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

FRAME_HEADER = 0xAA
FRAME_VERSION_2 = 0x01
ROOM_CLEAN_COMMAND = 0x14
ROOM_SELECTION_REPORT = 0x15
ZONE_CLEAN_COMMAND = 0x4C

_V1_HEADER_SIZE = 3  # AA | length (2 bytes)
_V2_HEADER_SIZE = 6  # AA 01 | length (4 bytes)

MAX_BYTE = 0xFF
MAX_ZONE_ID = 0xFFFFFFFF

_ZONE_TRAILER = bytes(5)


@dataclass(frozen=True)
class RoomSelection:
    """Rooms the vacuum reports as selected, from a 0x15 report."""

    passes: int
    room_ids: tuple[int, ...]


def build_frame(command: int, data: bytes) -> bytes:
    """Wrap a command and its data into a v1 sweeper frame."""
    body = bytes([command]) + data
    return bytes([FRAME_HEADER]) + len(body).to_bytes(2, "big") + body + _checksum(body)


def build_frame_v2(command: int, data: bytes) -> bytes:
    """Wrap a command and its data into a v2 sweeper frame."""
    body = bytes([command]) + data
    header = bytes([FRAME_HEADER, FRAME_VERSION_2]) + len(body).to_bytes(4, "big")
    return header + body + _checksum(body)


def build_room_clean_command(room_ids: list[int], passes: int = 1) -> str:
    """Return the base64 DPS value that starts cleaning the given rooms.

    Raises:
        ValueError: If the room ids or passes are out of range.
    """
    _validate_room_ids(room_ids)
    _validate_range("passes", passes, minimum=1, maximum=MAX_BYTE)
    data = bytes([passes, len(room_ids), *room_ids])
    return _encode(build_frame(ROOM_CLEAN_COMMAND, data))


def build_zone_clean_command(zone_id: int) -> str:
    """Return the base64 DPS value that starts cleaning a zone saved in the app.

    Raises:
        ValueError: If the zone id is out of range.
    """
    _validate_range("zone id", zone_id, minimum=0, maximum=MAX_ZONE_ID)
    data = bytes([0x00, 1]) + zone_id.to_bytes(4, "big") + _ZONE_TRAILER
    return _encode(build_frame_v2(ZONE_CLEAN_COMMAND, data))


def build_room_selection_query() -> str:
    """Return the base64 DPS value that asks for the last room selection."""
    return _encode(build_frame(ROOM_SELECTION_REPORT, b""))


def parse_room_selection(value: object) -> RoomSelection | None:
    """Decode a 0x15 room selection report (v1 or v2 frame).

    Returns None for anything else, including malformed frames.
    """
    body = _frame_body(value)
    if body is None or body[0] != ROOM_SELECTION_REPORT or len(body) < 3:
        return None
    passes, room_count, room_ids = body[1], body[2], body[3:]
    if room_count == 0 or len(room_ids) != room_count:
        return None
    return RoomSelection(passes=passes, room_ids=tuple(room_ids))


def _frame_body(value: object) -> bytes | None:
    """Return command + data of a sweeper frame if its checksum is valid."""
    if not isinstance(value, str):
        return None
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) < _V1_HEADER_SIZE + 2 or raw[0] != FRAME_HEADER:
        return None
    if raw[1] == FRAME_VERSION_2 and len(raw) >= _V2_HEADER_SIZE + 2:
        length = int.from_bytes(raw[2:_V2_HEADER_SIZE], "big")
        start = _V2_HEADER_SIZE
    else:
        length = int.from_bytes(raw[1:_V1_HEADER_SIZE], "big")
        start = _V1_HEADER_SIZE
    body, checksum = raw[start:-1], raw[-1:]
    if length == 0 or len(body) != length or _checksum(body) != checksum:
        return None
    return body


def _checksum(body: bytes) -> bytes:
    return bytes([sum(body) & MAX_BYTE])


def _encode(frame: bytes) -> str:
    return base64.b64encode(frame).decode()


def _validate_room_ids(room_ids: list[int]) -> None:
    if not room_ids:
        raise ValueError("at least one room id is required")
    if len(set(room_ids)) != len(room_ids):
        raise ValueError("room ids must be unique")
    for room_id in room_ids:
        _validate_range("room id", room_id, minimum=0, maximum=MAX_BYTE)


def _validate_range(name: str, value: int, minimum: int, maximum: int) -> None:
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}, got {value}")
