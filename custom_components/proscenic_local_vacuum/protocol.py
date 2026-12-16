"""Build the raw sweeper frames sent on the command DPS (15).

Two frame versions are used, both with checksum = sum(command + data) modulo 256:
- v1:  AA | length (2 bytes, big-endian) | command | data... | checksum
- v2:  AA 01 | length (4 bytes, big-endian) | command | data... | checksum
In both, length counts command + data.

Room cleaning (v1, 0x14) data:  passes | room_count | room_id...
The vacuum confirms a room selection with a 0x15 report carrying the same data.
Sending 0x15 without data queries the last room selection; the vacuum answers
with the same 0x15 report. There is no local query for the full room list.

Room naming (v2, 0x24) data:  room_count 01 | room_id | name_length | name (19 bytes)
The name is UTF-8, zero padded to a fixed 19-byte field. The vacuum confirms with
a 0x25 report carrying the same data, and also pushes 0x25 when a room is renamed
in the app. It accepts names for room IDs that do not exist.

Saved zone cleaning (v2, 0x4C) data:  00 | zone_count | zone_id (4 bytes) | 00 x5
The vacuum confirms with a 0x4D report carrying the same data. The meaning of the
leading and trailing zero bytes is unknown; they are sent as captured from the app.
Only a single zone per command has been verified.

Saved zone list (v2, 0x3B report / 0x3A command) data:
    03 | zone_count | zone...
    zone: zone_id (4 bytes) | 01 | point_count (2 bytes) | x, y (2 bytes each,
          signed) per point | 01 | index | 00 ff ff 00 00 00 00 00 |
          name_length | name (19 bytes)
The vacuum pushes the 0x3B report when the app opens the map and after every
zone change; it does not answer a query. Sending 0x3A with the same data replaces
the whole zone list, which is how a zone is renamed. Zone IDs count up from 1.
Bytes whose meaning is unknown are kept as received when writing the list back.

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
ROOM_NAME_COMMAND = 0x24
ROOM_NAME_REPORT = 0x25
ZONE_CLEAN_COMMAND = 0x4C
ZONE_LIST_COMMAND = 0x3A
ZONE_LIST_REPORT = 0x3B
ROOM_NAME_FIELD_SIZE = 19
NAME_FIELD_SIZE = ROOM_NAME_FIELD_SIZE

_V1_HEADER_SIZE = 3  # AA | length (2 bytes)
_V2_HEADER_SIZE = 6  # AA 01 | length (4 bytes)

MAX_BYTE = 0xFF
MAX_ZONE_ID = 0xFFFFFFFF

_ZONE_TRAILER = bytes(5)


_ZONE_ID_SIZE = 4
_ZONE_POINT_HEADER_SIZE = 3  # 01 | point_count (2 bytes)
_ZONE_POINT_SIZE = 4
_ZONE_SETTINGS_SIZE = 10  # 01 | index | 00 ff ff 00 00 00 00 00


@dataclass(frozen=True)
class SavedZone:
    """A zone from the vacuum's zone list.

    ``settings`` holds the bytes between the zone ID and the name length
    (shape and unknown flags), kept verbatim so the list can be written back.
    """

    zone_id: int
    name: str
    settings: bytes


@dataclass(frozen=True)
class ZoneList:
    """The vacuum's saved zones, from a 0x3B report."""

    prefix: int
    zones: tuple[SavedZone, ...]


@dataclass(frozen=True)
class RoomName:
    """A room's name from a 0x25 report."""

    room_id: int
    name: str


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


def build_room_name_command(room_id: int, name: str) -> str:
    """Return the base64 DPS value that renames a room in the Proscenic app.

    Names longer than the 19-byte field are shortened without splitting a
    UTF-8 character.

    Raises:
        ValueError: If the room id is out of range or the name is blank.
    """
    _validate_range("room id", room_id, minimum=0, maximum=MAX_BYTE)
    data = bytes([1, room_id]) + _name_field(_fit_name(name))
    return _encode(build_frame_v2(ROOM_NAME_COMMAND, data))


def _fit_name(name: str) -> bytes:
    encoded = name.strip().encode("utf-8")
    if not encoded:
        raise ValueError("name must not be blank")
    shortened = encoded[:NAME_FIELD_SIZE]
    return shortened.decode("utf-8", errors="ignore").encode("utf-8")


def _name_field(encoded: bytes) -> bytes:
    return bytes([len(encoded)]) + encoded.ljust(NAME_FIELD_SIZE, b"\0")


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


def parse_room_name(value: object) -> RoomName | None:
    """Decode a 0x25 room name report (v2 frame) with a single room.

    Returns None for anything else, including malformed frames.
    """
    body = _frame_body(value)
    if body is None or body[0] != ROOM_NAME_REPORT:
        return None
    if len(body) != 4 + NAME_FIELD_SIZE or body[1] != 1:
        return None
    room_id, name_length = body[2], body[3]
    if not 0 < name_length <= NAME_FIELD_SIZE:
        return None
    name = body[4 : 4 + name_length].decode("utf-8", "replace")
    return RoomName(room_id=room_id, name=name)


def parse_zone_list(value: object) -> ZoneList | None:
    """Decode a 0x3B zone list report (v2 frame).

    Returns None for anything else, including malformed or truncated lists.
    """
    body = _frame_body(value)
    if body is None or body[0] != ZONE_LIST_REPORT or len(body) < 3:
        return None
    prefix, zone_count, data = body[1], body[2], body[3:]
    zones: list[SavedZone] = []
    offset = 0
    for _ in range(zone_count):
        zone = _parse_zone(data, offset)
        if zone is None:
            return None
        zones.append(zone[0])
        offset = zone[1]
    if offset != len(data):
        return None
    return ZoneList(prefix=prefix, zones=tuple(zones))


def _parse_zone(data: bytes, offset: int) -> tuple[SavedZone, int] | None:
    """Decode the zone at offset; return it with the offset after it."""
    points_at = offset + _ZONE_ID_SIZE
    if len(data) < points_at + _ZONE_POINT_HEADER_SIZE:
        return None
    point_count = int.from_bytes(data[points_at + 1 : points_at + 3], "big")
    name_at = (
        points_at
        + _ZONE_POINT_HEADER_SIZE
        + point_count * _ZONE_POINT_SIZE
        + _ZONE_SETTINGS_SIZE
    )
    end = name_at + 1 + NAME_FIELD_SIZE
    name_length = data[name_at] if name_at < len(data) else MAX_BYTE
    if end > len(data) or name_length > NAME_FIELD_SIZE:
        return None
    name = data[name_at + 1 : name_at + 1 + name_length].decode("utf-8", "replace")
    zone = SavedZone(
        zone_id=int.from_bytes(data[offset:points_at], "big"),
        name=name,
        settings=data[points_at:name_at],
    )
    return zone, end


def build_zone_list_command(zone_list: ZoneList) -> str:
    """Return the base64 DPS value that replaces the vacuum's zone list."""
    data = bytes([zone_list.prefix, len(zone_list.zones)])
    for zone in zone_list.zones:
        data += zone.zone_id.to_bytes(_ZONE_ID_SIZE, "big") + zone.settings
        data += _name_field(_fit_name(zone.name))
    return _encode(build_frame_v2(ZONE_LIST_COMMAND, data))


def rename_zone(zone_list: ZoneList, zone_id: int, name: str) -> ZoneList:
    """Return the zone list with one zone renamed.

    Raises:
        ValueError: If the zone is not in the list or the name is blank.
    """
    if all(zone.zone_id != zone_id for zone in zone_list.zones):
        raise ValueError(f"zone {zone_id} is not in the vacuum's zone list")
    fitted = _fit_name(name).decode("utf-8")
    zones = tuple(
        SavedZone(zone.zone_id, fitted, zone.settings) if zone.zone_id == zone_id else zone
        for zone in zone_list.zones
    )
    return ZoneList(prefix=zone_list.prefix, zones=zones)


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
