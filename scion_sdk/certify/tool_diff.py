"""SCION-CONNECTOR-CONTROL-R941.4: a successor release reports its tool-name diff.

The condensed cutover changes tool names wholesale, so predecessor parity
is a report, not a refusal: ``tool_name_diff`` compares the two
``tools/list`` name sets and reports the kept, added and removed names.
The release check prints the report and the connector's surface contracts
list the served tools. It replaces ``scion_sdk.certify.successor_parity``
with no compatibility alias.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

__all__ = ["ToolNameDiff", "tool_name_diff"]


@dataclass(frozen=True)
class ToolNameDiff:
    """The kept, added and removed tool names of two releases."""

    kept: tuple[str, ...]
    added: tuple[str, ...]
    removed: tuple[str, ...]

    def document(self) -> dict[str, list[str]]:
        """A JSON-ready rendering of the diff for the release check."""
        return {
            "kept": list(self.kept),
            "added": list(self.added),
            "removed": list(self.removed),
        }


def tool_name_diff(
    predecessor: Iterable[str], successor: Iterable[str]
) -> ToolNameDiff:
    """The name diff of a predecessor release and its successor.

    Renaming is a report, never a refusal (R941.4). Both lists keep the
    order they were listed in; a duplicate name in either release refuses.
    """
    old = list(predecessor)
    new = list(successor)
    if len(set(old)) != len(old) or len(set(new)) != len(new):
        raise ValueError("tool lists must not contain duplicate names")
    old_names = set(old)
    served = set(new)
    return ToolNameDiff(
        kept=tuple(name for name in old if name in served),
        added=tuple(name for name in new if name not in old_names),
        removed=tuple(name for name in old if name not in served),
    )
