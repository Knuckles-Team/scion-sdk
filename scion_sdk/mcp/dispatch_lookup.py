"""The tool a ``tools/call`` will run, found the way FastMCP's dispatch finds it.

A gate that looks a call up by name alone judges another tool than the one that
runs when the request pins a version or addresses a tool by its hashed backend
name, and FastMCP answers ``None`` for a provider whose lookup failed. So every
call gate resolves through :func:`dispatched_tool`, and refuses to dispatch a
call whose tool it did not find (SCION-CONNECTOR-CONTROL-R944.2).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Mapping
from typing import Any

from fastmcp.exceptions import NotFoundError
from fastmcp.server.middleware.authorization import _requested_version
from fastmcp.server.providers.addressing import parse_hashed_backend_name

__all__ = ["dispatched_tool", "unknown_tool"]


async def dispatched_tool(server: Any, message: Any) -> Any:
    """The tool the call in ``message`` names, or ``None`` when there is none.

    Any other failure of the lookup is raised: the caller must not read it as
    "not found".
    """
    name = message.name
    version = _requested_version(getattr(message, "meta", None))
    try:
        tool = await server.get_tool(name, version=version)
        if tool is None and (hashed := parse_hashed_backend_name(name)):
            tool = await server.get_tool_by_hash(*hashed, version=version)
    except NotFoundError:
        return None
    return tool


def unknown_tool(name: str) -> NotFoundError:
    """The answer FastMCP's dispatch gives for a name it holds no tool for."""
    return NotFoundError(f"Unknown tool: {name!r}")


_TYPED_NAMES = "__scion_typed_names__"


def _carry_typed_names(served: Callable[..., Any], names: Collection[str]) -> None:
    """Record the arguments of a served function that ``params_json`` may not repeat."""
    setattr(served, _TYPED_NAMES, frozenset(names))


def repeated_typed_arguments(
    fn: Any, arguments: Mapping[str, Any] | None
) -> tuple[str, ...]:
    """The keys of ``params_json`` that name a typed argument of ``fn``.

    Empty for a function the SDK did not build, and for a ``params_json`` that is
    not a JSON object, which the tool itself refuses.
    """
    names = getattr(fn, _TYPED_NAMES, None)
    if not names:
        return ()
    try:
        extra = json.loads((arguments or {}).get("params_json") or "{}")
    except (TypeError, ValueError, RecursionError):
        return ()
    return tuple(sorted(names & extra.keys())) if isinstance(extra, dict) else ()
