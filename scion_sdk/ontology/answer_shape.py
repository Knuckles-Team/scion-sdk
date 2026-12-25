"""The shape of recorded answers: field names, types and nesting, and never a value.

SCION-CONNECTOR-CONTROL-R021.1. A system without a published description of its answers can
prove a type with real ones. This module reads several answers of one operation and keeps
only their shape, as a JSON schema with the origin ``recorded``. A field that was always
empty is listed under ``x-not-seen``: its type is unknown, and the field is not absent.

The name of a field can be a value as well, for example an account name as the key of a
map. The keys of an object are withheld when one of them is no plain name (an address, a
number, a date, a long text), when every member is an object, or when the members are of
one type and differ from record to record. Each such place stands under ``look_at``, and
only a person puts a name back, so a forgotten look leaks nothing. An object whose members
are all of one type, all empty, or not there in every record keeps its keys and stands
under ``look_at`` too.

Usage: ``python -m scion_sdk.ontology.answer_shape --system NAME --version V --date D
--operation TOOL < answers.jsonl``
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable
from typing import Any

__all__ = ["answer_shape", "contradictions", "main"]

_NAME = re.compile(
    r"(?:[@$][A-Za-z_.]+|[A-Za-z_][A-Za-z_\-]*(?:[0-9]{1,2}[A-Za-z_]*)*)"
)
_LONGEST_NAME = 64
_WITHHELD = "<one key, name withheld>"
_SCALARS = {bool: "boolean", int: "integer", float: "number", str: "string"}


class _Shape:
    """What was seen at one place of the answers."""

    def __init__(self) -> None:
        self.types: set[str] = set()
        self.objects = 0
        self.members: dict[str, _Shape] = {}
        self.present: dict[str, int] = {}
        self.items: _Shape | None = None
        self.is_map = False

    def see(self, value: Any) -> None:
        if value is None:
            return
        if isinstance(value, dict):
            self.types.add("object")
            self._see_object(value)
        elif isinstance(value, list):
            self.types.add("array")
            for item in value:
                self.items = self.items or _Shape()
                self.items.see(item)
        elif value != "":
            self.types.add(_SCALARS[type(value)])

    def _see_object(self, value: dict[str, Any]) -> None:
        self.objects += 1
        self.is_map = self.is_map or any(not _plain_name(key) for key in value)
        for key, member in value.items():
            self.present[key] = self.present.get(key, 0) + 1
            self.members.setdefault(key, _Shape()).see(member)

    def _one_type(self) -> set[str]:
        """The one type that all members have, or nothing."""
        kinds = [member.types for member in self.members.values() if member.types]
        same = all(kind == kinds[0] for kind in kinds)
        return kinds[0] if kinds and same else set()

    def _keyed(self) -> bool:
        """Whether the keys can be values: then no name of them is written."""
        if self.is_map:
            return True
        varies = any(self.present[key] < self.objects for key in self.members)
        kind = self._one_type()
        return "object" in kind or (len(self.members) > 1 and bool(kind) and varies)

    def _may_be_keyed(self) -> bool:
        """Whether a person looks at the names, which are written.

        The members say nothing against a map of values: they have one type, none of
        them was ever filled, or their types differ from record to record.
        """
        if not self.members:
            return False
        filled = [member.types for member in self.members.values() if member.types]
        varies = any(self.present[key] < self.objects for key in self.members)
        return not filled or varies or bool(self._one_type())

    def schema(self, doubts: list[str], place: str) -> dict[str, Any]:
        if not self.types:
            return {}
        # An integer in one record and a fraction in the next is one number.
        kinds = self.types - ({"integer"} if "number" in self.types else set())
        found: dict[str, Any] = {
            "type": sorted(kinds) if len(kinds) > 1 else next(iter(kinds))
        }
        if self.items is not None:
            found["items"] = self.items.schema(doubts, f"{place}[]")
        if "object" in self.types:
            found |= self._object(doubts, place)
        return found

    def _object(self, doubts: list[str], place: str) -> dict[str, Any]:
        if self._keyed():
            doubts.append(place or ".")
            merged = [m.schema(doubts, f"{place}{{}}") for m in self.members.values()]
            if len(merged) == 1:
                return {"properties": {_WITHHELD: merged[0]}}
            seen = [shape for shape in merged if shape]
            same = seen and all(shape == seen[0] for shape in seen)
            return {"additionalProperties": seen[0] if same else True}
        if self._may_be_keyed():
            doubts.append(place or ".")
        shapes = {
            key: member.schema(doubts, f"{place}.{key}")
            for key, member in sorted(self.members.items())
        }
        always = [key for key in shapes if self.present[key] == self.objects]
        unseen = [key for key, shape in shapes.items() if not shape]
        return {
            "properties": {key: shape for key, shape in shapes.items() if shape},
            "x-in-every-record": [key for key in always if key not in unseen],
            "x-not-seen": unseen,
        }


def _plain_name(key: str) -> bool:
    return len(key) <= _LONGEST_NAME and _NAME.fullmatch(key) is not None


def answer_shape(
    answers: Iterable[Any], *, system: str, version: str, date: str, operation: str
) -> dict[str, Any]:
    """The schema of the ``answers`` of one operation, with where it was seen.

    Raises:
        ValueError: fewer than two answers or records were read.
    """
    shape, count = _Shape(), 0
    for answer in answers:
        shape.see(answer)
        count += len(answer) if isinstance(answer, list) else 1
    if count < 2:
        raise ValueError("ANSWER_SHAPE_UNPROVEN: read several records, not one")
    doubts: list[str] = []
    schema = shape.schema(doubts, "")
    return {
        "origin": "recorded",
        "system": system,
        "version": version,
        "date": date,
        "operation": operation,
        "records": count,
        "look_at": sorted(set(doubts)),
        "schema": schema,
    }


def contradictions(proven: Any, later: Any, place: str = "") -> list[str]:
    """The places where a later shape has another type than the proven one.

    A new field and a field that was not seen contradict nothing.
    """
    if not isinstance(proven, dict) or not isinstance(later, dict):
        return []
    was, now = proven.get("type"), later.get("type")
    if was and now and was != now and {str(was), str(now)} != {"integer", "number"}:
        return [place or "."]
    found = contradictions(proven.get("items"), later.get("items"), f"{place}[]")
    fields, others = proven.get("properties", {}), later.get("properties", {})
    for key in sorted(fields.keys() & others.keys()):
        found += contradictions(fields[key], others[key], f"{place}.{key}")
    return found


def main(argv: list[str] | None = None) -> int:
    """Read one answer for each line and print the shape; no value is printed."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    for name in ("system", "version", "date", "operation"):
        parser.add_argument(f"--{name}", required=True)
    given = vars(parser.parse_args(argv))
    try:
        answers = [json.loads(line) for line in sys.stdin if line.strip()]
    except ValueError:
        # The text of the error holds a part of the answer.
        print("ANSWER_UNREADABLE: one JSON document for each line", file=sys.stderr)
        return 1
    print(json.dumps(answer_shape(answers, **given), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
