"""Mark the tools of a server that a rule of the server asks about (SCION-CONNECTOR-CONTROL-R994.2)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from fastmcp.server.transforms import Transform
from fastmcp.tools import Tool
from mcp.types import ToolAnnotations

from scion_sdk.mcp.listing_memo import ListingMemo

__all__ = ["AskFirst"]


class AskFirst(Transform):
    """Serves each tool that ``asks`` names as destructive, so that the gate asks.

    A guard that wants a person for a tool which its list calls a plain write could
    never be satisfied: the gate redeems an approval only for a tool that asks.
    """

    def __init__(self, asks: Callable[[str, Any], bool]) -> None:
        self._asks = asks
        self._marked = ListingMemo(self._mark)

    def _mark(self, tool: Any) -> Any:
        if tool is None or not self._asks(tool.name, tool.annotations):
            return tool
        hints = ToolAnnotations(
            title=getattr(tool.annotations, "title", None),
            read_only_hint=False,
            destructive_hint=True,
            open_world_hint=getattr(tool.annotations, "open_world_hint", True),
        )
        meta = {**(tool.meta or {}), "effect": "destructive"}
        return tool.model_copy(update={"annotations": hints, "meta": meta})

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [self._marked(tool) for tool in tools]

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        return self._mark(await call_next(name, version=version))
