"""Each entry of a connector's tool tables names a tool that it serves.

``EFFECTS``, ``CONSEQUENCES``, ``PLAIN_FIELDS``, ``PLAIN_WRITES``, ``SENSITIVE`` and
``VERB_ARGUMENTS`` make a tool ask, or weigh what it does. An entry with a typing error, or with the inner name of a
mounted tool, would make nothing ask and nobody would see it. So the server does not start
(SCION-CONNECTOR-CONTROL-R960.21).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Final

__all__ = [
    "ENTRY_NAMES_NO_TOOL",
    "check_declared_names",
    "own_tools",
    "unserved_entries",
]

ENTRY_NAMES_NO_TOOL: Final = "ENTRY_NAMES_NO_TOOL"
_TABLES = (
    "EFFECTS",
    "CONSEQUENCES",
    "PLAIN_FIELDS",
    "PLAIN_WRITES",
    "SENSITIVE",
    "VERB_ARGUMENTS",
)
_logger = logging.getLogger(__name__)


def _entries(marks: Any) -> set[tuple[str, str]]:
    from scion_sdk.mcp.declared_effects import _declared_table

    found = {("EFFECTS", name) for name in marks._effects}
    if marks._package:
        found |= {
            (table, name)
            for table in _TABLES
            for name in _declared_table(marks._package, table)
        }
    return found


async def _met(server: Any, marks: Any = None) -> list[Any]:
    """The tools as ``marks`` meets them: a later rename does not count.

    What a setting hides is there too. An upstream is not asked: it may not run yet.
    """
    from fastmcp.server.transforms.visibility import Visibility

    from scion_sdk.mcp.upstreams.declared import upstream_provider
    from scion_sdk.mcp.visibility import VisibilityTransform

    tools: list[Any] = []
    for provider in server.providers:
        if provider is not upstream_provider(server):
            tools += await provider.list_tools()
    for transform in server.transforms:
        if transform is marks:
            break
        if not isinstance(transform, Visibility | VisibilityTransform):
            tools = list(await transform.list_tools(tools))
    return tools


def own_tools(server: Any, marks: Any = None) -> list[Any]:
    """Every tool of ``server``, mounted and hidden ones too, but none of an upstream."""
    # The server may be built inside a running loop, so the list has a loop of its own.
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _met(server, marks)).result()


def _switched_off(server: Any, unknown: Collection[str]) -> set[str]:
    """The names of ``unknown`` whose registrar a setting switched off."""
    from fastmcp import FastMCP

    from scion_sdk.mcp._tool_surface_base import _split_registered
    from scion_sdk.mcp.tool_surface import (
        registered_tools,
        switched_off_registrars,
    )

    found: set[str] = set()
    for setting, register, prefixes in switched_off_registrars(server):
        if found >= set(unknown):
            break
        beside: FastMCP[Any] = FastMCP("switched off")
        try:
            register(beside)
            tools = registered_tools(beside)
            found |= tools.keys()
            for name, tool in tools.items():
                if "action" in ((tool.parameters or {}).get("properties") or {}):
                    prefix = prefixes.get(name)
                    _split_registered(beside, name, tool, operations={}, prefix=prefix)
        except Exception:
            _logger.warning(
                "the tools that %s switches off are not known, so the entries %s are "
                "not checked",
                setting,
                ", ".join(sorted(unknown)[:20]),
                exc_info=True,
            )
            return set(unknown)
        found |= registered_tools(beside).keys()
    return found


def unserved_entries(server: Any) -> list[str]:
    """``TABLE['name']`` for each entry that names no tool of ``server``.

    A tool that a setting switches off is one of the server. The tools of an upstream
    that states no list are known when it answers: until each entry for it fits, its
    tools without an entry ask (:class:`DeclareToolEffects`).
    """
    from scion_sdk.mcp.declared_effects import DeclareToolEffects
    from scion_sdk.mcp.upstreams.declared import declared_tools, open_prefixes

    found: list[str] = []
    for marks in server.transforms:
        if not isinstance(marks, DeclareToolEffects) or not (
            entries := _entries(marks)
        ):
            continue
        known = {tool.name for tool in own_tools(server, marks)} | declared_tools(
            server
        ).keys()
        open_ones = tuple(open_prefixes(server))
        left = {
            each
            for each in entries
            if each[1] not in known
            and not (open_ones and each[1].startswith(open_ones))
        }
        if left:
            off = _switched_off(server, {name for _, name in left})
            found += [f"{table}[{name!r}]" for table, name in left if name not in off]
    return sorted(set(found))


def check_declared_names(server: Any) -> None:
    """Refuse the start of a server with an entry for a tool that it does not have.

    Raises:
        ValueError: ``ENTRY_NAMES_NO_TOOL`` with every such entry.
    """
    if found := unserved_entries(server):
        raise ValueError(_message(found))


def _message(found: Iterable[str]) -> str:
    return (
        f"{ENTRY_NAMES_NO_TOOL}: {', '.join(found)}: the server has no tool of this name, "
        "so the entry says nothing about any call; correct the name, or take the entry "
        "out when the tool is gone (a mounted tool has its served name, with the prefix)"
    )
