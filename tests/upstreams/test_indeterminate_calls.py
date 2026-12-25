"""SCION-CONNECTOR-CONTROL-R914.15: a sent call without an answer may have run."""

from __future__ import annotations

import json
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from upstream_fixtures import clean_upstream_env, fixture_decl

from scion_sdk.mcp.upstreams import UpstreamDecl, attach_upstreams
from scion_sdk.mcp.upstreams.elicitation import ForwardingProxyTool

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


class _Upstream(BaseHTTPRequestHandler):
    """An MCP server over HTTP whose answer to a call depends on the tool."""

    called: ClassVar[list[str]] = []

    def log_message(self, *_: Any) -> None: ...

    def do_GET(self) -> None:
        self.send_error(405)

    do_DELETE = do_GET

    def _json(self, body: bytes, status: int = 200, length: int | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(length or len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "id" not in sent:
            self._json(b"", 202)
            return
        answer: dict[str, Any] = {"jsonrpc": "2.0", "id": sent["id"]}
        if sent["method"] == "initialize":
            answer["result"] = {
                "protocolVersion": sent["params"]["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "pays", "version": "1"},
            }
            self._json(json.dumps(answer).encode())
            return
        if sent["method"] != "tools/call":
            answer["result"] = {"tools": []}
            self._json(json.dumps(answer).encode())
            return
        form = sent["params"]["name"]
        self.called.append(form)
        if form in ("404", "500", "502"):
            self._json(b"{}", int(form))
        elif form == "broken":
            self._json(b"{not json")
        elif form == "half":
            self._json(b'{"jsonrpc": "2.0"', length=4000)
            self.close_connection = True
        elif form == "wrong":
            answer["result"] = {"content": "no list"}
            self._json(json.dumps(answer).encode())
        elif form == "unknown":
            answer["error"] = {"code": -32601, "message": "no such tool"}
            self._json(json.dumps(answer).encode())
        elif form == "refused":
            answer["error"] = {
                "code": -32603,
                "message": "no",
                "data": {"reason": "approval_required"},
            }
            self._json(json.dumps(answer).encode())
        else:
            self.connection.close()


@pytest.fixture
def paying() -> Iterator[str]:
    _Upstream.called.clear()
    served = ThreadingHTTPServer(("127.0.0.1", 0), _Upstream)
    thread = threading.Thread(target=served.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{served.server_port}/mcp"
    served.shutdown()
    served.server_close()


async def _answer_of(url: str, form: str) -> str:
    server: FastMCP[Any] = FastMCP("front")
    server.add_tool(
        ForwardingProxyTool(
            lambda: Client(url, mode="legacy", timeout=10),
            name=form,
            parameters={"type": "object", "properties": {}},
        )
    )
    async with Client(server, mode="legacy") as client:
        with pytest.raises(Exception) as refused:
            await client.call_tool(form, {})
    return str(refused.value)


@pytest.mark.parametrize(
    "form", ["404", "500", "502", "broken", "half", "wrong", "dropped"]
)
async def test_a_lost_or_broken_answer_says_that_the_call_may_have_run(
    form: str, paying: str
) -> None:
    text = await _answer_of(paying, form)
    assert _Upstream.called == [form], "the call was sent once"
    assert "INDETERMINATE" in text


async def test_a_refusal_that_the_upstream_states_stays_a_refusal(paying: str) -> None:
    for form in ("refused", "unknown"):
        assert "INDETERMINATE" not in await _answer_of(paying, form)


async def test_a_failed_connection_is_no_sent_call() -> None:
    text = await _answer_of("http://127.0.0.1:9/mcp", "500")
    assert "INDETERMINATE" not in text
