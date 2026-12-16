"""Tests for the saved zone list (0x3B report / 0x3A command)."""
import base64

import pytest

from protocol import (
    build_frame_v2,
    build_zone_list_command,
    parse_zone_list,
    rename_zone,
)

# Captured from a Q20 Plus on DPS 15 after creating a second zone in the app.
CAPTURED_REPORT = bytes.fromhex(
    "aa 01 00 00 00 6d 3b 03 02"
    " 00 00 00 01 01 00 04 ff 36 00 cd 01 af 00 cd 01 af ff eb ff 36 ff eb"
    " 01 01 00 ff ff 00 00 00 00 00"
    " 0c 46 6c 75 72 20 7a 75 6d 20 42 61 64 00 00 00 00 00 00 00"
    " 00 00 00 02 01 00 04 02 71 06 46 04 15 06 46 04 15 04 f9 02 71 04 f9"
    " 01 02 00 ff ff 00 00 00 00 00"
    " 0f 55 6e 74 65 72 20 64 65 6d 20 54 69 73 63 68 00 00 00 00"
    " 06"
)


def _encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def _decode(value: str) -> bytes:
    return base64.b64decode(value)


def test_parse_zone_list_reads_ids_and_names():
    zone_list = parse_zone_list(_encode(CAPTURED_REPORT))

    assert zone_list is not None
    assert zone_list.prefix == 0x03
    assert [(zone.zone_id, zone.name) for zone in zone_list.zones] == [
        (1, "Flur zum Bad"),
        (2, "Unter dem Tisch"),
    ]


def test_parse_zone_list_accepts_an_empty_list():
    assert parse_zone_list(_encode(build_frame_v2(0x3B, bytes([3, 0])))).zones == ()


@pytest.mark.parametrize(
    "value",
    [
        None,
        "charging",
        _encode(CAPTURED_REPORT[:-1] + b"\x00"),  # bad checksum
        _encode(build_frame_v2(0x3B, CAPTURED_REPORT[7:-10])),  # truncated zone
        _encode(build_frame_v2(0x3B, CAPTURED_REPORT[7:-1] + b"\x00")),  # extra byte
        _encode(build_frame_v2(0x4D, CAPTURED_REPORT[7:-1])),  # other report
    ],
)
def test_parse_zone_list_rejects_other_values(value):
    assert parse_zone_list(value) is None


def test_build_zone_list_command_writes_the_report_back_as_0x3a():
    zone_list = parse_zone_list(_encode(CAPTURED_REPORT))

    expected = build_frame_v2(0x3A, CAPTURED_REPORT[7:-1])
    assert _decode(build_zone_list_command(zone_list)) == expected


def test_rename_zone_matches_the_command_the_vacuum_accepted():
    # Renaming zone 2 to "Tisch" was verified on a Q20 Plus: the app showed it.
    zone_list = parse_zone_list(_encode(CAPTURED_REPORT))
    old_field = b"\x0fUnter dem Tisch" + bytes(4)
    new_field = b"\x05Tisch" + bytes(14)
    expected_data = CAPTURED_REPORT[7:-1].replace(old_field, new_field)

    renamed = rename_zone(zone_list, 2, "Tisch")

    assert _decode(build_zone_list_command(renamed)) == build_frame_v2(0x3A, expected_data)
    assert renamed.zones[0] == zone_list.zones[0]


def test_rename_zone_shortens_long_names_without_splitting_characters():
    zone_list = parse_zone_list(_encode(CAPTURED_REPORT))

    renamed = rename_zone(zone_list, 1, "Gäste" * 5)

    assert len(renamed.zones[0].name.encode()) <= 19
    assert renamed.zones[0].name.startswith("GästeGäste")


@pytest.mark.parametrize(("zone_id", "name"), [(3, "Tisch"), (1, "   ")])
def test_rename_zone_rejects_unknown_zones_and_blank_names(zone_id, name):
    zone_list = parse_zone_list(_encode(CAPTURED_REPORT))

    with pytest.raises(ValueError):
        rename_zone(zone_list, zone_id, name)
