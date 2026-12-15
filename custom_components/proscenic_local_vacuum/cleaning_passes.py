"""Default number of cleaning passes for room jobs.

With matrix mode on, the vacuum cleans the second pass of a room job across
the first one; a single pass gets no criss-cross pattern at all. Room jobs
without an explicit pass count therefore default to two passes in matrix mode.
The Proscenic app offers one or two passes, so that is the allowed range.
"""
from __future__ import annotations

SINGLE_PASS = 1
MATRIX_PASSES = 2
MAX_PASSES = 2

PASSES_AUTO = "auto"
PASSES_OPTIONS = [PASSES_AUTO, *(str(passes) for passes in range(1, MAX_PASSES + 1))]


def passes_from_option(option: str | None) -> int | None:
    """Return the pass count chosen in the passes select; None means automatic.

    Unknown options, for example a restored state from an older version, count
    as automatic.
    """
    if option is None or option == PASSES_AUTO or not option.isdigit():
        return None
    passes = int(option)
    return passes if SINGLE_PASS <= passes <= MAX_PASSES else None


def resolve_room_passes(passes: int | None, matrix_mode: bool | None) -> int:
    """Return the pass count to send for a room job.

    An explicit pass count always wins. Without one, matrix mode needs two
    passes to have any effect, otherwise one pass is used.
    """
    if passes is not None:
        return passes
    return MATRIX_PASSES if matrix_mode else SINGLE_PASS
