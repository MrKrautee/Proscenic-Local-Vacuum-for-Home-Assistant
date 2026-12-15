"""Tests for the room name command (0x24)."""
import base64

import pytest

from protocol import ROOM_NAME_FIELD_SIZE, build_room_name_command

# Frame the vacuum confirmed when room 2 was named "Bad vorne (2)" (0x25 report);
# the command differs only in the command byte and the checksum.
CAPTURED_NAME_REPORT = "qgEAAAAXJQECDUJhZCB2b3JuZSAoMikAAAAAAAAp"


def _decode(value: str) -> bytes:
    return base64.b64decode(value)


def test_matches_captured_frame_except_command_and_checksum():
    command = _decode(build_room_name_command(2, "Bad vorne (2)"))
    report = _decode(CAPTURED_NAME_REPORT)
    assert command[6] == 0x24
    assert command[7:-1] == report[7:-1]
    assert command[-1] == (report[-1] - 1) % 256


def test_frame_layout_for_a_short_name():
    frame = _decode(build_room_name_command(20, "Room 20"))
    assert frame[:6] == bytes([0xAA, 0x01, 0, 0, 0, 4 + ROOM_NAME_FIELD_SIZE])
    assert frame[6:10] == bytes([0x24, 1, 20, 7])
    assert frame[10:-1] == b"Room 20".ljust(ROOM_NAME_FIELD_SIZE, b"\0")
    assert frame[-1] == sum(frame[6:-1]) % 256


def test_name_is_stripped():
    assert build_room_name_command(1, "  Kitchen ") == build_room_name_command(
        1, "Kitchen"
    )


def test_long_name_is_cut_to_the_field():
    frame = _decode(build_room_name_command(1, "A" * 30))
    assert frame[9] == ROOM_NAME_FIELD_SIZE
    assert frame[10:-1] == b"A" * ROOM_NAME_FIELD_SIZE


def test_long_name_is_not_cut_inside_a_utf8_character():
    name = "A" * 18 + "ü"  # "ü" takes two bytes and would end at byte 20
    frame = _decode(build_room_name_command(1, name))
    assert frame[9] == 18
    assert frame[10:28] == b"A" * 18


def test_umlauts_are_utf8():
    frame = _decode(build_room_name_command(3, "Küche"))
    assert frame[9] == len("Küche".encode())
    assert frame[10:16] == "Küche".encode()


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_is_rejected(name):
    with pytest.raises(ValueError):
        build_room_name_command(1, name)


@pytest.mark.parametrize("room_id", [-1, 256])
def test_room_id_out_of_range_is_rejected(room_id):
    with pytest.raises(ValueError):
        build_room_name_command(room_id, "Kitchen")
