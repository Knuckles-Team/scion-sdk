"""Write tool effects and their reviews into a connector's ``connector_contracts.py``.

``EFFECTS`` states what a tool does where its source does not say it.
``REVIEWED_READS`` holds, for each tool that reads although the rule cannot tell
(SCION-CONNECTOR-CONTROL-R960.12), one word of why and the digest of the code and
the calls that were read: ``{"crm_find": ("search", "0123456789ab")}``. When the
code or a call changes, the digest does not fit and the check asks for a new review.
"""

from __future__ import annotations

import ast
import importlib
from collections.abc import Mapping
from typing import Any

__all__ = ["REVIEWS", "WHY", "reviewed_reads", "set_entries"]

REVIEWS = "REVIEWED_READS"
#: Why a tool reads although it is sent by POST, runs no request or names an action.
#: ``write`` is for a stated write whose requests only a person could read in the code.
WHY = frozenset(
    [
        "catalog",
        "compute",
        "count",
        "download",
        "metadata",
        "parse",
        "query",
        "search",
        "status",
        "validate",
        "write",
    ]
)


def reviewed_reads(package: str) -> dict[str, tuple[str, str]]:
    """The reviews a connector holds; empty without the table."""
    module = importlib.import_module(f"{package}.connector_contracts")
    table = getattr(module, REVIEWS, {})
    wrong = sorted(
        tool
        for tool, entry in table.items()
        if not (isinstance(entry, tuple) and len(entry) == 2 and entry[0] in WHY)
    )
    if wrong:
        raise ValueError(f"{REVIEWS} takes (one of {sorted(WHY)}, digest): {wrong}")
    return dict(table)


def set_entries(text: str, table: str, entries: Mapping[str, Any]) -> str:
    """``text`` with ``entries`` in the module's literal ``table``; other entries stay."""
    if not entries:
        return text
    found = _table(text, table)
    if found is None:
        rows = "".join(f"    {key!r}: {value!r},\n" for key, value in entries.items())
        return f"{text.rstrip()}\n\n{table} = {{\n{rows}}}\n"
    lines = text.encode().splitlines(keepends=True)
    present = {
        key.value: value
        for key, value in zip(found.keys, found.values, strict=True)
        if isinstance(key, ast.Constant)
    }
    # From the end, so that the places before stay right.
    row, column = (found.end_lineno or 0) - 1, (found.end_col_offset or 0) - 1
    added = "".join(
        f"\n    {key!r}: {value!r},"
        for key, value in entries.items()
        if key not in present
    )
    if added:
        before = lines[row][:column].rstrip()
        joined = b"".join(lines[:row]) + before
        comma = b"" if joined.rstrip().endswith((b",", b"{")) else b","
        lines[row] = before + comma + added.encode() + b"\n" + lines[row][column:]
    replaced = {key: present[key] for key in entries if key in present}
    for key, node in sorted(
        replaced.items(), key=lambda item: (-item[1].lineno, -item[1].col_offset)
    ):
        first, last = node.lineno - 1, (node.end_lineno or node.lineno) - 1
        head = lines[first][: node.col_offset]
        tail = lines[last][node.end_col_offset or 0 :]
        lines[first : last + 1] = [head + repr(entries[key]).encode() + tail]
    return b"".join(lines).decode()


def add_fields(
    text: str, table: str, new: Mapping[str, Mapping[str, str]]
) -> tuple[str, set[str]]:
    """``text`` with more fields in entries of ``table``, and the entries it holds.

    Only the new lines are written: an entry can hold hundreds of fields.
    """
    found = _table(text, table)
    entries: dict[str, ast.Dict] = {
        str(key.value): value
        for key, value in zip(
            found.keys if found else (), found.values if found else (), strict=True
        )
        if isinstance(key, ast.Constant)
        and key.value in new
        and isinstance(value, ast.Dict)
    }
    lines = text.encode().splitlines(keepends=True)
    for name, entry in sorted(entries.items(), key=lambda item: -item[1].lineno):
        fields = next(
            (
                value
                for key, value in zip(entry.keys, entry.values, strict=True)
                if isinstance(key, ast.Constant) and key.value == "fields"
            ),
            None,
        )
        rows = "".join(f"\n{key!r}: {value!r}," for key, value in new[name].items())
        added = rows if fields else f"\n'fields': {{{rows}\n}},"
        node = fields or entry
        row, column = node.lineno - 1, node.col_offset + 1
        lines[row] = lines[row][:column] + added.encode() + lines[row][column:]
    return b"".join(lines).decode(), set(entries)


def _table(text: str, table: str) -> ast.Dict | None:
    for node in ast.parse(text).body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        if any(isinstance(each, ast.Name) and each.id == table for each in targets):
            value = getattr(node, "value", None)
            literal = isinstance(value, ast.Dict) and None not in value.keys
            if not literal:
                raise ValueError(f"{table} is not a plain literal; edit it by hand")
            return value
    return None
