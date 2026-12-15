"""Tests for parsing the configured rooms and zones."""
import pytest

from map_targets import (
    MapTarget,
    MapTargetParseError,
    add_discovered_rooms,
    format_targets,
    parse_targets,
    rename_target,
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


def test_add_discovered_rooms_names_new_rooms_like_the_app():
    assert add_discovered_rooms([], (3, 2)) == [
        MapTarget(target_id=2, name="Room 2"),
        MapTarget(target_id=3, name="Room 3"),
    ]


def test_add_discovered_rooms_keeps_existing_names_and_order():
    rooms = [MapTarget(4, "Kitchen"), MapTarget(2, "Bathroom")]
    assert add_discovered_rooms(rooms, (2, 5)) == [
        MapTarget(4, "Kitchen"),
        MapTarget(2, "Bathroom"),
        MapTarget(5, "Room 5"),
    ]


def test_add_discovered_rooms_returns_equal_list_when_nothing_is_new():
    rooms = [MapTarget(2, "Bathroom")]
    assert add_discovered_rooms(rooms, (2,)) == rooms


def test_rename_target_changes_only_the_matching_entry():
    rooms = [MapTarget(1, "Room 1"), MapTarget(2, "Room 2")]
    assert rename_target(rooms, 2, "Bad") == [MapTarget(1, "Room 1"), MapTarget(2, "Bad")]


def test_rename_target_ignores_unknown_ids():
    rooms = [MapTarget(1, "Room 1")]
    assert rename_target(rooms, 9, "Bad") == rooms
