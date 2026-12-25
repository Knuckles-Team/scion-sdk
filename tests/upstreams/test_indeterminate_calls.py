"""SCION-CONNECTOR-CONTROL-R914.15: a sent call without an answer may have run."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from upstream_fixtures import clean_upstream_env, fixture_decl

from scion_sdk.mcp.upstreams import UpstreamDecl, attach_upstreams

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R914.15")

_UPSTREAM = """
import os, sys, time
from fastmcp import FastMCP
mcp = FastMCP("slow")

@mcp.tool
def slow() -> str:
    open(sys.argv[1] + "/slow", "w").close()
    time.sleep(20)
    return "late"

@mcp.tool
def ends() -> str:
    open(sys.argv[1] + "/ends", "w").close()
    os._exit(1)

mcp.run(transport="stdio", show_banner=False)
"""


def _decl(tmp_path: Path, command: str = sys.executable) -> UpstreamDecl:
    data, out = tmp_path / "data", tmp_path / "out"
    data.mkdir(exist_ok=True)
    out.mkdir(exist_ok=True)
    decl = fixture_decl("alpha", data=data, out=out, activation="active")
    return decl.model_copy(
        update={"command": command, "args": ("-c", _UPSTREAM, str(out))}
    )


async def _refused(decl: UpstreamDecl, tool: str) -> str:
    server: FastMCP[Any] = FastMCP("calls")
    attach_upstreams(server, (decl,))
    async with Client(server) as client:
        with pytest.raises(ToolError) as refused:
            await client.call_tool(tool, {})
    return str(refused.value)


@pytest.mark.parametrize("tool", ["slow", "ends"])
async def test_a_call_without_an_answer_says_that_it_may_have_run(
    tool: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_upstream_env(monkeypatch)
    monkeypatch.setenv("SCION_UPSTREAMS_CALL_TIMEOUT_S", "6")
    text = await _refused(_decl(tmp_path), f"alpha_{tool}")
    assert "INDETERMINATE" in text
    assert "may have run" in text
    assert (tmp_path / "out" / tool).exists(), "the call has acted"


async def test_a_call_that_was_never_sent_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clean_upstream_env(monkeypatch)
    declared = _decl(tmp_path, str(tmp_path / "not-there")).model_copy(
        update={
            "declared_tools": await _slow_tool(_decl(tmp_path)),
        }
    )
    text = await _refused(declared, "alpha_slow")
    assert "UPSTREAM_SPAWN_FAILED" in text
    assert "not sent" in text


async def _slow_tool(decl: UpstreamDecl) -> tuple[Any, ...]:
    from mcp_types import Tool

    server: FastMCP[Any] = FastMCP("record")
    attach_upstreams(server, (decl,))
    async with Client(server) as client:
        (slow,) = (t for t in await client.list_tools() if t.name == "alpha_slow")
    return (Tool(name="slow", input_schema=slow.input_schema),)
