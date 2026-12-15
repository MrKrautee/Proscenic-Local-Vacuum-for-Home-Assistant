"""Default number of cleaning passes for room jobs.

With matrix mode on, the vacuum cleans the second pass of a room job across
the first one; a single pass gets no criss-cross pattern at all. Room jobs
without an explicit pass count therefore default to two passes in matrix mode.
"""
from __future__ import annotations

SINGLE_PASS = 1
MATRIX_PASSES = 2


def resolve_room_passes(passes: int | None, matrix_mode: bool | None) -> int:
    """Return the pass count to send for a room job.

    An explicit pass count always wins. Without one, matrix mode needs two
    passes to have any effect, otherwise one pass is used.
    """
    if passes is not None:
        return passes
    return MATRIX_PASSES if matrix_mode else SINGLE_PASS
