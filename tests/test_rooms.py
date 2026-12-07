"""Tests for parsing the configured room list."""
import pytest

from rooms import (
    Room,
    RoomParseError,
    format_rooms,
    parse_rooms,
    rooms_from_options,
    rooms_to_options,
)


def test_parse_rooms_accepts_equals_and_colon_and_skips_blank_lines():
    text = "2 = Küche\n\n  4:Living room  \n"
    assert parse_rooms(text) == [Room(2, "Küche"), Room(4, "Living room")]


def test_parse_rooms_of_empty_text_is_empty():
    assert parse_rooms("  \n") == []


@pytest.mark.parametrize(
    "text",
    [
        "Kitchen",  # no id
        "2 =",  # no name
        "x = Kitchen",  # id not a number
        "256 = Kitchen",  # id out of range
        "2 = Kitchen\n2 = Bath",  # duplicate id
    ],
)
def test_parse_rooms_rejects_invalid_lines(text):
    with pytest.raises(RoomParseError):
        parse_rooms(text)


def test_parse_rooms_reports_line_number():
    with pytest.raises(RoomParseError, match="line 2"):
        parse_rooms("2 = Kitchen\nBath")


def test_format_rooms_round_trips():
    rooms = [Room(2, "Küche"), Room(4, "Living room")]
    assert parse_rooms(format_rooms(rooms)) == rooms


def test_options_round_trip():
    rooms = [Room(2, "Küche"), Room(4, "Living room")]
    assert rooms_from_options(rooms_to_options(rooms)) == rooms


def test_rooms_from_missing_options_is_empty():
    assert rooms_from_options(None) == []
