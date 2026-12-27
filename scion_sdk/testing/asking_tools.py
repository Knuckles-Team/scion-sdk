"""Which tools of a connector ask before each call, and why (SCION-CONNECTOR-CONTROL-R960.16).

A question that nobody needed trains people to say yes. So the report of a connector counts
its asking tools by the reason, and names each one that asks only because nobody stated what
it does.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from scion_sdk.tool_labels import needs_approval, stated_effect

__all__ = ["asking_tools", "tool_classes"]

_CONSEQUENCES = "scion/consequences"


def asking_tools(tools: Iterable[Any]) -> dict[str, list[str]]:
    """The names of the asking tools for each reason, the most frequent first.

    The reasons are ``unstated``, each consequence that a tool names, and ``destructive``
    for a tool that states it without a consequence. A tool with two consequences counts
    for each of them.
    """
    found: dict[str, list[str]] = {}
    for tool in tools:
        if not needs_approval(tool):
            continue
        if stated_effect(tool) is None:
            reasons = ["unstated"]
        else:
            named = (tool.meta or {}).get(_CONSEQUENCES)
            reasons = sorted(map(str, named)) if isinstance(named, list) else []
        for reason in reasons or ["destructive"]:
            found.setdefault(reason, []).append(str(tool.name))
    ordered = sorted(found.items(), key=lambda each: (-len(each[1]), each[0]))
    return {reason: sorted(names) for reason, names in ordered}


def tool_classes(tools: Iterable[Any]) -> dict[str, int]:
    """How many tools a host puts into each class (SCION-CONNECTOR-CONTROL-R960.27).

    ``change`` is a write whose list of consequences is there and empty: a host may ask
    for many of them at once. ``other write`` has no such list, and ``single`` asks for
    each call.
    """
    found = {"read": 0, "change": 0, "other write": 0, "single": 0}
    for tool in tools:
        if needs_approval(tool):
            found["single"] += 1
        elif stated_effect(tool) != "write":
            found["read"] += 1
        else:
            named = (tool.meta or {}).get(_CONSEQUENCES)
            found["change" if named == [] else "other write"] += 1
    return found
