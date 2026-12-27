"""One bound for what a tool hands to a model (SCION-CONNECTOR-CONTROL-R984.3).

A system can send thousands of records, and a model reads only so much. The answer is cut
between two records and never inside one, and it says so in the field ``answer_part``: how
many records it holds, how many there are, and how to read on. Of an answer that holds no
list of records nothing is cut: the caller gets its size and how to ask for less.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastmcp.server.transforms import Transform

from scion_sdk.config import setting
from scion_sdk.exceptions import RefusalError
from scion_sdk.mcp._method_introspect import OPERATION_TAG
from scion_sdk.mcp._own_tools import is_sdk_function
from scion_sdk.mcp.listing_memo import ListingMemo
from scion_sdk.tool_labels import stated_effect

__all__ = [
    "ANSWER_CHARACTERS",
    "ANSWER_PART",
    "OfferAnswerParts",
    "Wish",
    "answer_characters",
    "chooses_a_part",
    "own_page",
    "part_of",
    "text_part",
    "wish_of",
]

#: The longest answer that a tool hands on, in characters: about 25,000 tokens.
ANSWER_CHARACTERS = 100_000
#: The field that says that the answer is a part of the whole.
ANSWER_PART = "answer_part"
_FROM = "answer_from"
_FIELDS = "answer_fields"
#: Space for the field itself.
_NOTE = 900
_TOTALS = frozenset(
    {"count", "total", "totalcount", "totalrecordcount", "totalresults", "totalsize"}
)
#: How deep below the root the list of records may stand.
_DEPTH = 3
_ARGUMENTS: Mapping[str, Mapping[str, Any]] = {
    _FROM: {
        "type": "integer",
        "minimum": 1,
        "description": "First record of a long answer to show, counted from 1.",
    },
    _FIELDS: {
        "type": "array",
        "items": {"type": "string"},
        "description": "Only these fields of each record.",
    },
}
_PART_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "description": "Present when the answer is only a part of the whole.",
}


def answer_characters() -> int:
    """The bound in use: ``CONNECTOR_ANSWER_CHARACTERS``, 10,000 to 3,000,000."""
    value: int = setting("CONNECTOR_ANSWER_CHARACTERS", 100_000, cast=int)
    if not 10_000 <= value <= 3_000_000:
        raise ValueError("CONNECTOR_ANSWER_CHARACTERS is 10000 to 3000000")
    return value


@dataclass(frozen=True)
class Wish:
    """What the caller of a read asked of its answer."""

    first: int = 1
    fields: tuple[str, ...] = ()

    @property
    def stated(self) -> bool:
        """Whether the caller asked for anything."""
        return self.first > 1 or bool(self.fields)


_NO_WISH = Wish()


def own_page(tool: Any) -> bool:
    """A page of the SDK itself: a program reads it, and it has a bound of its own."""
    function = getattr(tool, "fn", None)
    return is_sdk_function(function) and OPERATION_TAG not in (tool.tags or ())


def _offered(tool: Any) -> list[str]:
    """The arguments that this tool takes for its answer."""
    if stated_effect(tool) != "read":
        return []
    schema = tool.output_schema
    offered = [_FROM] if _closed(schema, schema, 0) else [_FROM, _FIELDS]
    named = (tool.parameters or {}).get("properties") or {}
    return [name for name in offered if name not in named]


def _forms(schema: Any, root: Any) -> list[Any]:
    if not isinstance(schema, Mapping):
        return []
    if reference := schema.get("$ref"):
        name = str(reference).rpartition("/")[2]
        held = {**(root.get("$defs") or {}), **(root.get("definitions") or {})}
        return [held[name]] if name in held else []
    below = [
        form for key in ("anyOf", "oneOf", "allOf") for form in schema.get(key) or ()
    ]
    return [each for form in below for each in _forms(form, root)] or [schema]


def _may_be_long(schema: Any, root: Any, depth: int) -> bool:
    """Whether an answer of ``schema`` can hold a list, or nobody says what it holds."""
    if schema is None:
        return depth == 0
    for form in _forms(schema, root):
        if form.get("type") == "array" or (
            form.get("type") in (None, "object") and not form.get("properties")
        ):
            return True
        if depth < _DEPTH and any(
            _may_be_long(field, root, depth + 1)
            for field in (form.get("properties") or {}).values()
        ):
            return True
    return False


def _closed(schema: Any, root: Any, depth: int) -> bool:
    """Whether a record of ``schema`` has fields that no caller may leave out."""
    for form in _forms(schema, root):
        if form.get("type") == "array":
            return any(each.get("required") for each in _forms(form.get("items"), root))
        if depth < _DEPTH and any(
            _closed(field, root, depth + 1)
            for field in (form.get("properties") or {}).values()
        ):
            return True
    return False


class OfferAnswerParts(Transform):
    """Adds to each read with a list the arguments that choose a part of its answer."""

    def __init__(self) -> None:
        self._made = ListingMemo(self._offer)

    def _offer(self, tool: Any) -> Any:
        output = tool.output_schema
        if own_page(tool) or not _may_be_long(output, output, 0):
            return tool
        names = _offered(tool)
        parameters = {**(tool.parameters or {"type": "object"})}
        parameters["properties"] = {
            **(parameters.get("properties") or {}),
            **{name: dict(_ARGUMENTS[name]) for name in names},
        }
        update: dict[str, Any] = {"parameters": parameters} if names else {}
        if output is not None and output.get("additionalProperties") is False:
            fields = {
                **(output.get("properties") or {}),
                ANSWER_PART: dict(_PART_SCHEMA),
            }
            update["output_schema"] = {**output, "properties": fields}
        return tool.model_copy(update=update)

    async def list_tools(self, tools: Sequence[Any]) -> Sequence[Any]:
        """The tools with the added arguments."""
        return [self._made(tool) for tool in tools]

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        """The tool with the same arguments as in the list."""
        tool = await call_next(name, version=version)
        return None if tool is None else self._made(tool)


def chooses_a_part(name: str, schema: Any) -> bool:
    """Whether this argument is one that :class:`OfferAnswerParts` added."""
    return name in _ARGUMENTS and schema == _ARGUMENTS[name]


def wish_of(tool: Any, arguments: Mapping[str, Any]) -> tuple[Wish, dict[str, Any]]:
    """What the caller asks of the answer, and the arguments that the tool itself takes.

    Raises:
        RefusalError: ``answer_from`` is no positive number, or ``answer_fields`` no list
            of names.
    """
    named = (getattr(tool, "parameters", None) or {}).get("properties") or {}
    given = {
        name: value
        for name, value in arguments.items()
        # An argument of the tool itself with this name is not ours.
        if chooses_a_part(name, named.get(name))
    }
    first, fields = given.get(_FROM), given.get(_FIELDS)
    if first is not None and (type(first) is not int or first < 1):
        raise RefusalError("INVALID_ARGUMENT", f"{_FROM} is a number from 1")
    if fields is not None and not (
        isinstance(fields, list) and all(isinstance(each, str) for each in fields)
    ):
        raise RefusalError("INVALID_ARGUMENT", f"{_FIELDS} is a list of field names")
    rest = {name: value for name, value in arguments.items() if name not in given}
    return Wish(first or 1, tuple(fields or ())), rest


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, default=str))


def _lists(
    value: Any, at: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], list[Any]]]:
    if isinstance(value, list):
        return [(at, value)]
    if not isinstance(value, Mapping) or len(at) >= _DEPTH:
        return []
    return [each for name, held in value.items() for each in _lists(held, (*at, name))]


def _put(value: Any, at: tuple[str, ...], records: list[Any]) -> Any:
    if not at:
        return records
    return {**value, at[0]: _put(value[at[0]], at[1:], records)}


def _stated_total(value: Any, at: tuple[str, ...], received: int) -> int | None:
    """A total that the system states beside the records, when it fits them."""
    holder = value
    found = []
    for name in (*at, None):
        if not isinstance(holder, Mapping):
            break
        near = [
            holder,
            *(held for held in holder.values() if isinstance(held, Mapping)),
        ]
        found += [
            number
            for each in near
            for key, number in each.items()
            if str(key).replace("_", "").casefold() in _TOTALS
            and type(number) is int
            and number >= received
        ]
        holder = holder[name] if name is not None else None
    return max(found, default=None)


def _chosen(record: Any, fields: tuple[str, ...]) -> Any:
    if not fields or not isinstance(record, Mapping):
        return record
    return {name: record[name] for name in fields if name in record}


def _described(
    first: int, shown: int, received: int, total: int | None, unit: str
) -> dict[str, Any]:
    last = first + shown - 1
    note: dict[str, Any] = {
        "shown": f"{unit} {first} to {last}" if shown else "none",
        "received_from_the_system": received,
        "total": total if total is not None else "more may exist, number unknown",
    }
    left = received - last
    if first > 1 or left > 0:
        text = f"This is a part: {shown} of {received} {unit}; the rest is not in it."
        if left > 0:
            text += f" Call again with {_FROM}={last + 1} for the next ones."
    else:
        text = (
            f"All {received} {unit} that the system sent are here, with fewer fields."
        )
    if total is not None and total > received:
        text += f" The system has {total} and sent {received} in this answer."
    note["note"] = text
    return note


def part_of(value: Any, limit: int, wish: Wish = _NO_WISH) -> Any:
    """``value`` within ``limit`` characters, or ``None`` when no cut makes it fit.

    The result is ``value`` itself when it fits and nothing else was asked for. A list
    at the root comes back as ``{"result": [...], "answer_part": {...}}``.
    """
    whole = _size(value)
    if whole <= limit and not wish.stated:
        return value
    lists = [each for each in _lists(value) if each[1]]
    if not lists:
        return value if whole <= limit else None
    at, records = max(lists, key=lambda each: _size(each[1]))
    kept = [_chosen(each, wish.fields) for each in records[wish.first - 1 :]]
    room = limit - _NOTE - _size(_put(value, at, []))
    shown: list[Any] = []
    for each in kept:
        room -= _size(each) + 2
        if room < 0:
            break
        shown.append(each)
    if kept and not shown:
        return None
    total = _stated_total(value, at, len(records))
    cut = _put(value, at, shown)
    root = cut if isinstance(cut, Mapping) else {"result": cut}
    part = _described(wish.first, len(shown), len(records), total, "records")
    return {**root, ANSWER_PART: part}


def text_part(text: str, limit: int, wish: Wish = _NO_WISH) -> str | None:
    """Plain ``text`` cut between two lines; ``None`` when one line alone is too long."""
    if len(text) <= limit and wish.first == 1:
        return text
    lines = text.splitlines()
    room, shown = limit - _NOTE, []
    for line in lines[wish.first - 1 :]:
        room -= len(line) + 1
        if room < 0:
            break
        shown.append(line)
    if not shown:
        return None
    part = _described(wish.first, len(shown), len(lines), len(lines), "lines")
    return f"{json.dumps({ANSWER_PART: part})}\n" + "\n".join(shown)
