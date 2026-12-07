"""Tests for the sweeper frame builder."""
import base64

import pytest

from protocol import build_frame_v2, build_room_clean_command, build_zone_clean_command


@pytest.mark.parametrize(
    ("room_ids", "expected"),
    [
        ([2], "qgAEFAEBAhg="),  # verified on a Q20 Plus: starts cleaning room 2
        ([3], "qgAEFAEBAxk="),
        ([3, 2], "qgAFFAECAwIc"),
    ],
)
def test_build_room_clean_command_matches_known_frames(room_ids, expected):
    assert build_room_clean_command(room_ids) == expected


def test_build_room_clean_command_encodes_passes():
    raw = base64.b64decode(build_room_clean_command([2], passes=2))
    assert raw.hex(" ") == "aa 00 04 14 02 01 02 19"


@pytest.mark.parametrize("room_ids", [[], [2, 2], [-1], [256]])
def test_build_room_clean_command_rejects_invalid_rooms(room_ids):
    with pytest.raises(ValueError):
        build_room_clean_command(room_ids)


@pytest.mark.parametrize("passes", [0, 256])
def test_build_room_clean_command_rejects_invalid_passes(passes):
    with pytest.raises(ValueError):
        build_room_clean_command([2], passes=passes)


@pytest.mark.parametrize(
    ("body_hex", "frame_hex"),
    [
        # Reports captured from a Q20 Plus.
        ("49 01 00", "aa 01 00 00 00 03 49 01 00 4a"),
        ("4f", "aa 01 00 00 00 01 4f 4f"),
    ],
)
def test_build_frame_v2_matches_captured_frames(body_hex, frame_hex):
    body = bytes.fromhex(body_hex)
    assert build_frame_v2(body[0], body[1:]).hex(" ") == frame_hex


def test_build_zone_clean_command_matches_verified_frame():
    # Verified on a Q20 Plus: starts cleaning saved zone 1.
    assert build_zone_clean_command(1) == "qgEAAAAMTAABAAAAAQAAAAAATg=="


def test_build_zone_clean_command_encodes_four_byte_zone_id():
    raw = base64.b64decode(build_zone_clean_command(0x01020304))
    # header (6) | command | 00 | zone count | zone id (4) | ...
    assert raw[9:13].hex(" ") == "01 02 03 04"


@pytest.mark.parametrize("zone_id", [-1, 0x1_0000_0000])
def test_build_zone_clean_command_rejects_invalid_zone(zone_id):
    with pytest.raises(ValueError):
        build_zone_clean_command(zone_id)
