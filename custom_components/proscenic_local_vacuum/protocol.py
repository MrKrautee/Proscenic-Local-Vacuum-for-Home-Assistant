"""Build the raw sweeper frames sent on the command DPS (15).

Frame layout:  AA | length (2 bytes, big-endian) | command | data... | checksum
- length counts command + data
- checksum is the sum of command + data, modulo 256

Room cleaning (0x14) data:  passes | room_count | room_id...
The vacuum confirms a room selection with a 0x15 report carrying the same data.

This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

import base64

FRAME_HEADER = 0xAA
ROOM_CLEAN_COMMAND = 0x14

MAX_BYTE = 0xFF


def build_frame(command: int, data: bytes) -> bytes:
    """Wrap a command and its data into a sweeper frame."""
    body = bytes([command]) + data
    checksum = sum(body) & MAX_BYTE
    return bytes([FRAME_HEADER]) + len(body).to_bytes(2, "big") + body + bytes([checksum])


def build_room_clean_command(room_ids: list[int], passes: int = 1) -> str:
    """Return the base64 DPS value that starts cleaning the given rooms.

    Raises:
        ValueError: If the room ids or passes are out of range.
    """
    _validate_room_ids(room_ids)
    _validate_byte("passes", passes, minimum=1)
    data = bytes([passes, len(room_ids), *room_ids])
    return base64.b64encode(build_frame(ROOM_CLEAN_COMMAND, data)).decode()


def _validate_room_ids(room_ids: list[int]) -> None:
    if not room_ids:
        raise ValueError("at least one room id is required")
    if len(set(room_ids)) != len(room_ids):
        raise ValueError("room ids must be unique")
    for room_id in room_ids:
        _validate_byte("room id", room_id, minimum=0)


def _validate_byte(name: str, value: int, minimum: int) -> None:
    if not minimum <= value <= MAX_BYTE:
        raise ValueError(f"{name} must be between {minimum} and {MAX_BYTE}, got {value}")
