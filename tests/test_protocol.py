"""Tests for the sweeper frame builder."""
import base64

import pytest

from protocol import build_room_clean_command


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
