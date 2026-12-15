"""How often the dock empties the dust bin, kept free of Home Assistant imports.

The vacuum stores the setting as the number of cleaning runs after which the
dock empties the bin; 0 turns auto-emptying off.
"""
from __future__ import annotations

from typing import Final

AUTO_EMPTY_OFF: Final = "off"
AUTO_EMPTY_LITE: Final = "lite"
AUTO_EMPTY_DAILY: Final = "daily"
AUTO_EMPTY_DEEP: Final = "deep"

_RUNS_BY_OPTION: Final = {
    AUTO_EMPTY_OFF: 0,
    AUTO_EMPTY_LITE: 3,
    AUTO_EMPTY_DAILY: 2,
    AUTO_EMPTY_DEEP: 1,
}
_OPTION_BY_RUNS: Final = {runs: option for option, runs in _RUNS_BY_OPTION.items()}

AUTO_EMPTY_OPTIONS: Final = list(_RUNS_BY_OPTION)


def runs_from_option(option: str) -> int:
    """Return the device value for a select option.

    Raises:
        ValueError: If the option is unknown.
    """
    try:
        return _RUNS_BY_OPTION[option]
    except KeyError:
        raise ValueError(f"Unknown auto-empty option: {option}") from None


def option_from_runs(runs: object) -> str | None:
    """Return the select option for a device value, or None if it is unknown."""
    if isinstance(runs, bool) or not isinstance(runs, int):
        return None
    return _OPTION_BY_RUNS.get(runs)
