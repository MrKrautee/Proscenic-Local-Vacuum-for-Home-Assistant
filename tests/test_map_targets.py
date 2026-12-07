"""Tests for parsing the configured rooms and zones."""
import pytest

from map_targets import (
    MapTarget,
    MapTargetParseError,
    format_targets,
    parse_targets,
    targets_from_options,
    targets_to_options,
)

MAX_ROOM_ID = 0xFF


def test_parse_targets_accepts_equals_and_colon_and_skips_blank_lines():
    text = "2 = Küche\n\n  4:Living room  \n"
    assert parse_targets(text, MAX_ROOM_ID) == [
        MapTarget(2, "Küche"),
        MapTarget(4, "Living room"),
    ]


def test_parse_targets_of_empty_text_is_empty():
    assert parse_targets("  \n", MAX_ROOM_ID) == []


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
def test_parse_targets_rejects_invalid_lines(text):
    with pytest.raises(MapTargetParseError):
        parse_targets(text, MAX_ROOM_ID)


def test_parse_targets_respects_max_id():
    assert parse_targets("1000 = Hallway", 0xFFFFFFFF) == [MapTarget(1000, "Hallway")]


def test_parse_targets_reports_line_number():
    with pytest.raises(MapTargetParseError, match="line 2"):
        parse_targets("2 = Kitchen\nBath", MAX_ROOM_ID)


def test_format_targets_round_trips():
    targets = [MapTarget(2, "Küche"), MapTarget(4, "Living room")]
    assert parse_targets(format_targets(targets), MAX_ROOM_ID) == targets


def test_options_round_trip():
    targets = [MapTarget(2, "Küche"), MapTarget(4, "Living room")]
    assert targets_from_options(targets_to_options(targets)) == targets


def test_targets_from_missing_options_is_empty():
    assert targets_from_options(None) == []
