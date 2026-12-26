"""Tools whose caller could answer the question that belongs to a person.

The caller of a tool may be an agent, so nothing it writes into the call is an approval
(SCION-CONNECTOR-CONTROL-R994). The check reads the served tools of a connector and names
each argument that looks like one: a yes or no that confirms the call itself, and the name
of the person who is said to have agreed.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from scion_sdk.tool_labels import CALLER_ANSWERS, stated_effect

__all__ = [
    "APPROVER_NAMED_BY_CALLER",
    "SELF_CONFIRMED",
    "check_self_approvals",
    "self_approvals",
]

SELF_CONFIRMED = "SELF_CONFIRMED"
APPROVER_NAMED_BY_CALLER = "APPROVER_NAMED_BY_CALLER"
_NAMES = frozenset({"confirmed_by", "approved_by", "approver"})


def _properties(schema: Any) -> Iterator[tuple[str, Any]]:
    """Every named property of ``schema``, also in the models it refers to."""
    if isinstance(schema, Mapping):
        named = schema.get("properties")
        if isinstance(named, Mapping):
            yield from named.items()
        for value in schema.values():
            yield from _properties(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from _properties(value)


def self_approvals(tools: Iterable[Any]) -> list[str]:
    """``CODE tool.argument`` for each argument that stands in for a person's answer."""
    found: set[str] = set()
    for tool in tools:
        top = (tool.parameters or {}).get("properties", {})
        found |= {
            f"{SELF_CONFIRMED} {tool.name}.{name}" for name in CALLER_ANSWERS & set(top)
        }
        if stated_effect(tool) == "read":
            continue
        found |= {
            f"{SELF_CONFIRMED} {tool.name}.{name}"
            for name, _ in _properties(tool.parameters)
            if name in CALLER_ANSWERS
        }
        found |= {
            f"{APPROVER_NAMED_BY_CALLER} {tool.name}.{name}"
            for name, _ in _properties(tool.parameters)
            if name in _NAMES
        }
    return sorted(found)


def check_self_approvals(server: Any) -> None:
    """Refuse the start of a server with a tool that takes its approval as an argument.

    Raises:
        ValueError: every such argument, with its code.
    """
    from scion_sdk.mcp.declared_names import own_tools

    if found := self_approvals(own_tools(server)):
        raise ValueError(
            f"{', '.join(found)}: the caller can write this argument itself; the gate "
            "asks for the approval, so take it out of the tool"
        )
