"""Named rooms and zones configured in the options flow.

Users enter one entry per line as ``<id> = <name>`` (``:`` works too), e.g.::

    2 = Kitchen
    4 = Living room

The entries are stored in the config entry options as a list of dicts.
This module has no Home Assistant dependencies so it can be unit tested on its own.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

_LINE_PATTERN = re.compile(r"^\s*(\d+)\s*[=:]\s*(.+?)\s*$")


@dataclass(frozen=True)
class MapTarget:
    """A room or saved zone on the vacuum's map."""

    target_id: int
    name: str


class MapTargetParseError(ValueError):
    """Raised when the options text cannot be parsed."""


def parse_targets(text: str, max_id: int) -> list[MapTarget]:
    """Parse the options text, ignoring blank lines.

    Raises:
        MapTargetParseError: For malformed lines, out-of-range or duplicate ids.
    """
    targets: list[MapTarget] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        match = _LINE_PATTERN.match(line)
        if match is None:
            raise MapTargetParseError(f"line {line_number}: expected 'ID = Name'")
        target_id = int(match.group(1))
        if target_id > max_id:
            raise MapTargetParseError(f"line {line_number}: id must be 0-{max_id}")
        if any(target.target_id == target_id for target in targets):
            raise MapTargetParseError(f"line {line_number}: id {target_id} is used twice")
        targets.append(MapTarget(target_id=target_id, name=match.group(2)))
    return targets


def add_discovered_rooms(
    rooms: list[MapTarget], room_ids: tuple[int, ...] | list[int]
) -> list[MapTarget]:
    """Append rooms the vacuum reported that are not listed yet.

    New rooms are named ``Room <id>`` like in the Proscenic app; existing
    entries and their names are kept unchanged.
    """
    known_ids = {room.target_id for room in rooms}
    new_ids = sorted(set(room_ids) - known_ids)
    return rooms + [
        MapTarget(target_id=room_id, name=f"Room {room_id}") for room_id in new_ids
    ]


def rename_target(
    targets: list[MapTarget], target_id: int, name: str
) -> list[MapTarget]:
    """Return the targets with one entry renamed; unknown IDs change nothing."""
    return [
        MapTarget(target.target_id, name) if target.target_id == target_id else target
        for target in targets
    ]


def format_targets(targets: list[MapTarget]) -> str:
    """Render targets back into the options text format."""
    return "\n".join(f"{target.target_id} = {target.name}" for target in targets)


def targets_to_options(targets: list[MapTarget]) -> list[dict[str, Any]]:
    """Convert targets into a JSON-serializable form for the config entry."""
    return [{"id": target.target_id, "name": target.name} for target in targets]


def targets_from_options(raw: list[dict[str, Any]] | None) -> list[MapTarget]:
    """Read targets stored by targets_to_options; missing options mean none."""
    return [
        MapTarget(target_id=int(item["id"]), name=str(item["name"])) for item in raw or []
    ]
