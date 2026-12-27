"""The types of the service's contract whose values are harmless identifiers
(SCION-CONNECTOR-CONTROL-R025.7.10).

``PLAIN_TYPES`` of ``<package>.connector_contracts`` names such types of the published API
description, each with the reason. The server finds the fields itself: a field is plain
only where the answer schema of the tool refers to a stated type. So a connector that is
generated from a description states nothing by field.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from scion_sdk.mcp.declared_effects import _declared_table
from scion_sdk.plain_places import PlainPlaces
from scion_sdk.privacy_rules import field_name
from scion_sdk.upstream_wire import UPSTREAM_META_KEY

__all__ = [
    "PLAIN_FIELD_MASKED",
    "PLAIN_FIELD_TYPED",
    "PLAIN_FIELD_UNKNOWN",
    "PLAIN_TOOL_TWICE",
    "PLAIN_TYPE_MASKED",
    "PLAIN_TYPE_UNKNOWN",
    "PlainTable",
    "declared_plain_types",
    "plain_table",
]

#: A stated type that no answer refers to: the service renamed it, or it never was one.
PLAIN_TYPE_UNKNOWN: Final = "PLAIN_TYPE_UNKNOWN"
#: A stated type that can be a credential, or that is no single value.
PLAIN_TYPE_MASKED: Final = "PLAIN_TYPE_MASKED"
#: An entry of ``PLAIN_FIELDS`` whose path the answer does not have.
PLAIN_FIELD_UNKNOWN: Final = "PLAIN_FIELD_UNKNOWN"
#: One whose path has a type of its own.
PLAIN_FIELD_TYPED: Final = "PLAIN_FIELD_TYPED"
#: One whose path is no single text, or whose own text speaks of a credential.
PLAIN_FIELD_MASKED: Final = "PLAIN_FIELD_MASKED"
#: A name that two tools share: nobody knows whose answer a call gives.
PLAIN_TOOL_TWICE: Final = "PLAIN_TOOL_TWICE"


@dataclass(frozen=True)
class PlainTable:
    """The harmless identifiers in the answers of a server, by tool."""

    places: Mapping[str, PlainPlaces] = field(default_factory=dict)
    #: What is wrong with a stated type or path; its fields stay masked.
    faults: tuple[str, ...] = ()

    def of(self, tool: str) -> PlainPlaces:
        """The places in the answer of ``tool``."""
        return self.places.get(tool) or PlainPlaces()


def declared_plain_types(package: str) -> dict[str, str]:
    """The types in ``PLAIN_TYPES`` with their reasons.

    Raises:
        ValueError: an entry has no reason.
    """
    found = _declared_table(package, "PLAIN_TYPES")
    for name, reason in found.items():
        if not isinstance(reason, str) or len(reason.split()) < 3:
            raise ValueError(
                f"PLAIN_TYPES says in half a sentence why {name!r} is no secret"
            )
    return found


async def plain_table(
    tools: Iterable[Any],
    fields: Mapping[str, Collection[str]],
    types: Mapping[str, str],
) -> PlainTable:
    """The stated ``fields``, and each place that refers to one of ``types``.

    Where the answer schema of a tool names its fields, an entry of ``fields`` is a full
    path to a text without a type. In an answer without a schema it is a name.
    """
    places = {
        tool: PlainPlaces({*map(field_name, names)}) for tool, names in fields.items()
    }
    if not types and not fields:
        return PlainTable()
    tools = list(tools)
    twice = _twice(tools)
    for name in twice:
        places.pop(name, None)
    met: set[str] = set()
    plain: set[str] = set()
    faults: list[str] = []
    listed: dict[int, dict[str, Any]] = {}
    for tool in tools:
        name, by_hand = str(tool.name), fields.get(str(tool.name), ())
        # An upstream states no field of its answer as readable.
        stated = () if await _is_marked(tool, listed) else types
        if name in twice or (not stated and not by_hand):
            continue
        schema = await _with_types(tool, listed)
        if schema is None:
            if by_hand and getattr(tool, "output_schema", None):
                places[name] = PlainPlaces()
                faults.append(
                    f"{PLAIN_FIELD_MASKED} {name}: the tool behind has another answer, so "
                    "nobody knows the types; its fields stay masked"
                )
            continue
        found = PlainPlaces.in_answer(schema, stated, by_hand)
        met |= found.types() if stated else set()
        plain |= found.plain_types()
        if found.names_fields:
            places[name] = found if found.shows_any else PlainPlaces()
            faults += _path_faults(name, by_hand, found)
        else:
            faults += (
                f"{PLAIN_FIELD_UNKNOWN} {name}: {path}: the answer names no field, so "
                "write the name alone"
                for path in sorted(by_hand)
                if "." in path or "[]" in path
            )
    faults += (
        f"{PLAIN_TOOL_TWICE} {name}: two tools have this name, so nobody knows whose "
        "answer a call gives; its fields stay masked, so give each a name of its own"
        for name in sorted(twice)
    )
    return PlainTable(places, (*_faults(types, met, plain), *faults))


def _twice(tools: Iterable[Any]) -> set[str]:
    """The names that more than one of ``tools`` has."""
    counted = Counter(str(tool.name) for tool in tools)
    return {name for name, count in counted.items() if count > 1}


async def _is_marked(tool: Any, listed: dict[int, dict[str, Any]]) -> bool:
    """Whether ``tool``, or one that a call of it goes through, is of an upstream."""
    each = tool
    while each is not None:
        if UPSTREAM_META_KEY in (getattr(each, "meta", None) or {}):
            return True
        each = await _behind(each, listed)
    return False


def _path_faults(
    tool: str, by_hand: Iterable[str], found: PlainPlaces
) -> Iterable[str]:
    for path in sorted(by_hand):
        place = found.at(path)
        if place.is_by_hand:
            continue
        if not place.is_known:
            why = f"{PLAIN_FIELD_UNKNOWN} {tool}: {path}: the answer has no such path"
        elif place.types():
            why = (
                f"{PLAIN_FIELD_TYPED} {tool}: {path}: its type decides, not this entry"
            )
        else:
            why = f"{PLAIN_FIELD_MASKED} {tool}: {path}: it can hold more than an identifier"
        yield f"{why}; it stays as it was, so correct it, or take it out"


def _faults(types: Iterable[str], met: set[str], plain: set[str]) -> Iterable[str]:
    for name in sorted(types):
        if name not in met:
            yield (
                f"{PLAIN_TYPE_UNKNOWN} {name}: no answer refers to a type of this name, "
                "so its fields stay masked; correct it, or take it out"
            )
        elif name not in plain:
            yield (
                f"{PLAIN_TYPE_MASKED} {name}: its name or its text allows a credential, "
                "or it is no single value, so its fields stay masked; take it out"
            )


async def _with_types(
    tool: Any, listed: dict[int, dict[str, Any]]
) -> dict[str, Any] | None:
    """The answer schema of ``tool`` with the names of its types.

    A mounted server lists its tools with every type written out, so the names stand
    only in the tool behind. That one counts when it has exactly the served answer.
    """
    from fastmcp.utilities.json_schema import dereference_refs

    served = getattr(tool, "output_schema", None)
    if not isinstance(served, dict):
        return None
    each = tool
    schema: Any = served
    while "$defs" not in schema and (each := await _behind(each, listed)) is not None:
        schema = getattr(each, "output_schema", None)
        if not isinstance(schema, dict):
            return None
    same = schema is served or dereference_refs(schema) == dereference_refs(served)
    return schema if same else None


async def _behind(tool: Any, listed: dict[int, dict[str, Any]]) -> Any:
    """The tool that a transformed or a mounted ``tool`` calls."""
    if (before := getattr(tool, "parent_tool", None)) is not None:
        return before
    server = getattr(tool, "_server", None)
    if server is None:
        return None
    if id(server) not in listed:
        tools = await server.list_tools(run_middleware=False)
        twice = _twice(tools)
        listed[id(server)] = {
            str(each.name): each for each in tools if str(each.name) not in twice
        }
    return listed[id(server)].get(str(getattr(tool, "_original_name", "")))
