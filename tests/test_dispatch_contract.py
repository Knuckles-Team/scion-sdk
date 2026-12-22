"""The gate and FastMCP's dispatch read a call the same way (SCION-CONNECTOR-CONTROL-R944.2).

``scion_sdk.mcp.dispatch_lookup`` relies on two FastMCP rules that have no public
contract: how a request's metadata names a tool version, and how a hashed backend
name addresses a tool. ``pyproject.toml`` allows ``fastmcp>=4.2.9,<5``. These
tests run real calls and compare the tool that dispatch ran with the tool the
lookup found, so an upgrade inside that range cannot separate the two unnoticed.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.middleware import Middleware
from fastmcp.server.providers.addressing import hash_tool, hashed_backend_name

from scion_sdk.mcp.dispatch_lookup import dispatched_tool

_CHANGED = (
    "FastMCP changed {what}: the approval gate may judge another tool than dispatch "
    "runs. Update scion_sdk/mcp/dispatch_lookup.py before this upgrade."
)


class _Looks(Middleware):
    """Record what the lookup finds for each call."""

    def __init__(self) -> None:
        self.found: list[str | None] = []

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        tool = await dispatched_tool(context.fastmcp_context.fastmcp, context.message)
        self.found.append(None if tool is None else tool.description)
        return await call_next(context)


def _returns(label: str) -> Any:
    async def run() -> str:
        return label

    return run


@pytest.mark.parametrize(
    "pinned",
    [None, "1", "2", {"eq": "1"}, {"lt": "2"}, {"gte": "1", "lt": "3"}],
)
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_the_lookup_finds_the_version_that_dispatch_runs(pinned: Any) -> None:
    server: FastMCP[Any] = FastMCP("versions")
    looks = _Looks()
    server.add_middleware(looks)
    for version in ("1", "2", "3"):
        server.tool(_returns(version), name="t", version=version, description=version)
    meta = None if pinned is None else {"fastmcp": {"version": pinned}}
    async with Client(server) as client:
        ran = (await client.call_tool("t", {}, meta=meta)).data
    assert looks.found == [ran], _CHANGED.format(what="how a call names a tool version")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_the_lookup_finds_the_tool_a_hashed_name_runs() -> None:
    server: FastMCP[Any] = FastMCP("hashed")
    looks = _Looks()
    server.add_middleware(looks)
    server.tool(
        _returns("erased"),
        name="erase",
        description="erased",
        meta={
            "ui": {"visibility": ["app"]},
            "fastmcp": {"tool_hash": hash_tool("ops", "erase")},
        },
    )
    async with Client(server) as client:
        ran = (await client.call_tool(hashed_backend_name("ops", "erase"), {})).data
    assert looks.found == [ran], _CHANGED.format(what="the hashed backend name rule")
