"""The types of the service's contract whose values are harmless identifiers
(SCION-CONNECTOR-CONTROL-R025.7.10).

``PLAIN_TYPES`` of ``<package>.connector_contracts`` names such types of the published API
description, each with the reason. The server finds the fields itself: a field is plain
only where the answer schema of the tool refers to a stated type. So a connector that is
generated from a description states nothing by field.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from scion_sdk.mcp.declared_effects import _declared_table
from scion_sdk.own_tools import is_upstream_tool
from scion_sdk.plain_places import PlainPlaces

__all__ = [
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


@dataclass(frozen=True)
class PlainTable:
    """The harmless identifiers in the answers of a server, by tool."""

    places: Mapping[str, PlainPlaces] = field(default_factory=dict)
    #: What is wrong with a stated type; its fields stay masked.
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
    """The stated ``fields``, and each place that refers to one of ``types``."""
    places = {tool: PlainPlaces(names) for tool, names in fields.items()}
    if not types:
        return PlainTable(places)
    met: set[str] = set()
    plain: set[str] = set()
    listed: dict[int, dict[str, Any]] = {}
    for tool in tools:
        if is_upstream_tool(tool):
            continue  # An upstream states no field of its answer as readable.
        schema = await _with_types(tool, listed)
        if schema is None:
            continue
        name = str(tool.name)
        found = PlainPlaces.in_answer(schema, types, fields.get(name, ()))
        met |= found.types()
        if found.shows_any:
            places[name] = found
            plain |= found.plain_types()
    return PlainTable(places, tuple(_faults(types, met, plain)))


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
    while each is not None:
        schema = getattr(each, "output_schema", None)
        if not isinstance(schema, dict):
            return None
        if "$defs" in schema:
            same = schema is served or dereference_refs(schema) == dereference_refs(
                served
            )
            return schema if same else None
        each = await _behind(each, listed)
    return None


async def _behind(tool: Any, listed: dict[int, dict[str, Any]]) -> Any:
    """The tool that a transformed or a mounted ``tool`` calls."""
    if (before := getattr(tool, "parent_tool", None)) is not None:
        return before
    server = getattr(tool, "_server", None)
    if server is None:
        return None
    if id(server) not in listed:
        tools = await server.list_tools(run_middleware=False)
        listed[id(server)] = {str(each.name): each for each in tools}
    return listed[id(server)].get(str(getattr(tool, "_original_name", "")))
