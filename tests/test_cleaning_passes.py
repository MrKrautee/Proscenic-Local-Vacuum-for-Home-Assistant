"""Tests for the default pass count of room jobs."""
import pytest

from cleaning_passes import (
    MATRIX_PASSES,
    PASSES_OPTIONS,
    SINGLE_PASS,
    passes_from_option,
    resolve_room_passes,
)


@pytest.mark.parametrize("matrix_mode", [False, None])
def test_defaults_to_single_pass_without_matrix_mode(matrix_mode):
    assert resolve_room_passes(None, matrix_mode) == SINGLE_PASS


def test_defaults_to_two_passes_in_matrix_mode():
    assert resolve_room_passes(None, True) == MATRIX_PASSES


@pytest.mark.parametrize("matrix_mode", [True, False, None])
@pytest.mark.parametrize("passes", [1, 2, 3])
def test_explicit_passes_always_win(passes, matrix_mode):
    assert resolve_room_passes(passes, matrix_mode) == passes


@pytest.mark.parametrize(
    ("option", "expected"),
    [
        ("auto", None),
        ("1", 1),
        ("2", 2),
        ("3", None),
        ("0", None),
        ("x", None),
        (None, None),
    ],
)
def test_passes_from_option(option, expected):
    assert passes_from_option(option) == expected


def test_passes_options_are_auto_one_and_two():
    assert PASSES_OPTIONS == ["auto", "1", "2"]
