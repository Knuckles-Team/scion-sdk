"""A call that waits has an end, and a read returns when its time is over."""

from __future__ import annotations

import asyncio
import time
from typing import Annotated, Any

import pytest
from fastmcp import Client, FastMCP
from mcp.shared.exceptions import MCPError
from pydantic import Field

from scion_sdk.connector_hooks import MAX_WAIT_SECONDS
from scion_sdk.mcp.call_context import ToolContextMiddleware
from scion_sdk.mcp.concurrency import run_blocking
from scion_sdk.testing.open_waits import WAIT_WITHOUT_LIMIT, open_waits

READ = {"readOnlyHint": True, "destructiveHint": False}
WRITE = {"readOnlyHint": False, "destructiveHint": False}
Bounded = Annotated[int, Field(ge=1, le=MAX_WAIT_SECONDS)]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984.2")
async def test_each_wait_without_an_end_is_named() -> None:
    mcp: FastMCP[Any] = FastMCP("waits")

    @mcp.tool(annotations=READ)
    def demo_wait_open(timeout: int = 30) -> str:
        return ""

    @mcp.tool(annotations=READ)
    def demo_wait_closed(timeout: Bounded = 30, name: str = "") -> str:
        return ""

    @mcp.tool(annotations=READ)
    def demo_watch_things(kind: str) -> str:
        return ""

    @mcp.tool(annotations=READ)
    def demo_get_watch_data(kind: str) -> str:
        return ""

    @mcp.tool(annotations=WRITE, meta={"effect": "write"})
    def demo_build(
        timeout_seconds: Annotated[int | None, Field(le=3600)] = None,
        max_wait: float | None = None,
        name_timeout_policy: int = 1,
    ) -> str:
        return ""

    assert open_waits(await mcp.list_tools()) == [
        f"{WAIT_WITHOUT_LIMIT} demo_build.max_wait",
        f"{WAIT_WITHOUT_LIMIT} demo_wait_open.timeout",
        f"{WAIT_WITHOUT_LIMIT} demo_watch_things",
    ]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984.2")
async def test_a_read_ends_with_its_time_and_a_write_is_never_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCION_TOOL_DEADLINE_SECONDS", "1")
    mcp: FastMCP[Any] = FastMCP("waits", middleware=[ToolContextMiddleware("waits")])

    @mcp.tool(annotations=READ)
    async def demo_look() -> str:
        await run_blocking(time.sleep, 3)
        return "late"

    @mcp.tool(annotations=WRITE, meta={"effect": "write"})
    async def demo_change() -> str:
        await asyncio.sleep(1.5)
        return "done"

    async with Client(mcp) as client:
        began = time.monotonic()
        with pytest.raises(MCPError, match="deadline_exceeded"):
            await client.call_tool("demo_look")
        assert time.monotonic() - began < 2.5
        assert (await client.call_tool("demo_change")).data == "done"
