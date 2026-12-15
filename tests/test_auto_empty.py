"""Tests for the auto-empty setting of the dock."""
import pytest

from auto_empty import (
    AUTO_EMPTY_OPTIONS,
    option_from_runs,
    runs_from_option,
)


@pytest.mark.parametrize(
    ("option", "runs"),
    [("off", 0), ("lite", 3), ("daily", 2), ("deep", 1)],
)
def test_options_match_the_values_the_app_sends(option, runs):
    assert runs_from_option(option) == runs
    assert option_from_runs(runs) == option


def test_options_are_ordered_from_off_to_most_frequent():
    assert AUTO_EMPTY_OPTIONS == ["off", "lite", "daily", "deep"]


@pytest.mark.parametrize("runs", [None, 4, -1, "2", True])
def test_unknown_device_values_have_no_option(runs):
    assert option_from_runs(runs) is None


def test_unknown_option_is_rejected():
    with pytest.raises(ValueError):
        runs_from_option("weekly")
