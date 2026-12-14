"""The path form of an edge's ``target_field`` (SCION-SOURCE-INGEST-R926.3).

A path is dotted field names into a record. A segment may select one entry of a
list of mappings by a field of the entry: ``field[key=value]`` keeps the entries
of ``field`` whose ``key`` equals ``value`` (string comparison, exact), and the
next segment reads into them. A value with a dot, a bracket or a space is
written in double quotes: ``field[key="a.b"]``.

Example: ``Env[name=CLIENT_ID].value`` reads the ``value`` of the ``Env`` entry
whose ``name`` is ``CLIENT_ID``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = ["PathSegment", "check_path", "parse_path_segment", "split_path"]

_SEGMENT = re.compile(r'^([^\[\]=".]+)(?:\[([^\[\]=".]+)=("[^"]*"|[^\[\]".]*)\])?$')


@dataclass(frozen=True)
class PathSegment:
    """One step of a path: a field, and optionally the entry match to apply to it."""

    field: str
    match_key: str | None = None
    match_value: str = ""


def split_path(path: str) -> list[str]:
    """The segments of ``path``: split at dots outside brackets and quotes; empty segments dropped."""
    parts: list[str] = []
    current: list[str] = []
    depth, quoted = 0, False
    for char in path:
        if char == '"' and depth:
            quoted = not quoted
        elif not quoted and char == "[":
            depth += 1
        elif not quoted and char == "]":
            depth -= 1
        if char == "." and not depth and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return [p for p in parts if p]


def parse_path_segment(segment: str) -> PathSegment:
    """The field and entry match of one segment; a malformed selector raises ``ValueError``.

    A segment with no ``[`` or ``]`` is a plain field, which may hold any other
    character a record key can (so the existing dotted paths read unchanged).
    """
    if "[" not in segment and "]" not in segment:
        return PathSegment(segment)
    matched = _SEGMENT.fullmatch(segment)
    if matched is None or matched.group(2) is None:
        raise ValueError(f"{segment!r} is not field[key=value]")
    value = matched.group(3)
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return PathSegment(matched.group(1), matched.group(2), value)


def check_path(path: str) -> None:
    """Raise ``ValueError`` when any segment of ``path`` is a malformed selector."""
    for segment in split_path(path):
        parse_path_segment(segment)
