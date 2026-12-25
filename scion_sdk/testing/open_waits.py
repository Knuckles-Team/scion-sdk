"""Tools that wait for as long as their caller likes.

A call that waits holds a place in the server and an agent that cannot go on. Every argument
that says how long a tool waits therefore states a maximum, and for a read it is at most
:data:`~scion_sdk.connector_hooks.MAX_WAIT_SECONDS`, which ends before the call does. A tool
that watches takes such an argument (SCION-CONNECTOR-CONTROL-R984.2).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from scion_sdk.connector_hooks import MAX_WAIT_SECONDS
from scion_sdk.tool_labels import stated_effect

__all__ = ["WAIT_WITHOUT_LIMIT", "open_waits"]

WAIT_WITHOUT_LIMIT = "WAIT_WITHOUT_LIMIT"
_WAITS = re.compile(r"(max_|wait_)?(wait|timeout|duration)(_s|_sec|_secs|_seconds)?")
_WATCHES = frozenset({"wait", "watch"})
#: ``get_watch_data`` reads what somebody watched.
_LOOKS = frozenset({"get", "list", "find", "search"})


def _maximum(schema: Mapping[str, Any]) -> float | None:
    """The highest value the argument takes; ``None`` without one."""
    for part in (schema, *(schema.get("anyOf") or ())):
        for key in ("maximum", "exclusiveMaximum"):
            if isinstance(part.get(key), int | float):
                return float(part[key])
    return None


def _is_number(schema: Mapping[str, Any]) -> bool:
    parts = (schema, *(schema.get("anyOf") or ()))
    return any(part.get("type") in ("integer", "number") for part in parts)


def open_waits(tools: Iterable[Any]) -> list[str]:
    """``WAIT_WITHOUT_LIMIT tool.argument`` for each wait that has no end of its own."""
    found = set()
    for tool in tools:
        reads = stated_effect(tool) == "read"
        bounded = False
        for name, schema in ((tool.parameters or {}).get("properties") or {}).items():
            if not _WAITS.fullmatch(name) or not _is_number(schema):
                continue
            limit = _maximum(schema)
            if limit is None or (reads and limit > MAX_WAIT_SECONDS):
                found.add(f"{WAIT_WITHOUT_LIMIT} {tool.name}.{name}")
            bounded = True
        words = set(re.split(r"[_\-.]+", tool.name.casefold()))
        if reads and not bounded and words & _WATCHES and not words & _LOOKS:
            found.add(f"{WAIT_WITHOUT_LIMIT} {tool.name}")
    return sorted(found)
