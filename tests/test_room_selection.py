"""Tests for the room selection query and the 0x15 report parser."""
import base64

import pytest

from protocol import (
    ROOM_SELECTION_REPORT,
    RoomSelection,
    build_frame,
    build_room_selection_query,
    parse_room_selection,
)


def test_build_room_selection_query_matches_verified_frame():
    # Verified on a Q20 Plus: the vacuum answers with its last room selection.
    assert build_room_selection_query() == "qgABFRU="


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        # v1 report, captured after starting room 2 from the app
        ("qgAEFQEBAhk=", RoomSelection(passes=1, room_ids=(2,))),
        # v1 report with two passes
        ("qgAEFQIBAho=", RoomSelection(passes=2, room_ids=(2,))),
        # v2 report, answer to the v2 query
        ("qgEAAAAEFQIBAho=", RoomSelection(passes=2, room_ids=(2,))),
    ],
)
def test_parse_room_selection_decodes_captured_reports(value, expected):
    assert parse_room_selection(value) == expected


def test_parse_room_selection_keeps_room_order():
    report = base64.b64encode(
        build_frame(ROOM_SELECTION_REPORT, bytes([1, 2, 3, 2]))
    ).decode()
    assert parse_room_selection(report) == RoomSelection(passes=1, room_ids=(3, 2))


@pytest.mark.parametrize(
    "value",
    [
        None,
        42,
        "",
        "charging",  # plain status text, not base64 of a frame
        "qgAEFAEBAhg=",  # 0x14 room clean command, not a report
        "qgEAAAABT08=",  # empty 0x4F zone frame
        "qgAEFQEBAho=",  # wrong checksum
        "qgADFQEAFg==",  # zero rooms
        "qgABFRU=",  # the query itself carries no selection
    ],
)
def test_parse_room_selection_rejects_other_values(value):
    assert parse_room_selection(value) is None
