"""One real MCP session for each transport, and what a bad server can not do with it.

The installed library decides how it uses the client of a session, so only a session that
is really opened shows that both fit together (SCION-CONNECTOR-CONTROL-R780.16).
"""

from __future__ import annotations

import asyncio
import contextlib
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from fastmcp import FastMCP

from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.testing.certificates import issue_test_certificates
from scion_sdk.transports.mcp import McpTransport

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.16")

BEARER = "only-for-the-first-server"
SERVER = """
from fastmcp import FastMCP
server = FastMCP("served")
server.tool(lambda: "here", name="where")
server.run(transport="stdio", show_banner=False)
"""


@contextlib.contextmanager
def _serving(app: Any, **options: Any) -> Iterator[int]:
    """The application on a loopback port."""
    server = uvicorn.Server(
        uvicorn.Config(
            app, port=0, log_level="error", timeout_graceful_shutdown=1, **options
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until = time.monotonic() + 30
    while not server.started and time.monotonic() < until:
        time.sleep(0.01)
    try:
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(30)


def _connector() -> FastMCP:
    connector: FastMCP = FastMCP("served")

    async def never() -> str:
        await asyncio.sleep(3600)
        return ""

    connector.tool(lambda: "here", name="where")
    connector.tool(never)
    return connector


async def _tools(endpoint: TransportEndpoint) -> set[str]:
    async with McpTransport().session(endpoint) as session:
        return {tool.name for tool in await session.list_tools()}


async def test_a_session_opens_over_http() -> None:
    with _serving(_connector().http_app()) as port:
        endpoint = TransportEndpoint(
            url=f"http://127.0.0.1:{port}/mcp", timeout_seconds=20.0
        )
        assert await _tools(endpoint) == {"where", "never"}


class _Judged(httpx2.AsyncHTTPTransport):
    """A connection that notes each request, and refuses all from the ``last`` on."""

    def __init__(self, seen: list[str], last: int) -> None:
        super().__init__()
        self._seen = seen
        self._last = last

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self._seen.append(request.headers.get("authorization", ""))
        if len(self._seen) >= self._last:
            raise httpx2.ConnectError("not to this address")
        return await super().handle_async_request(request)


def _judging(seen: list[str], last: int = 1000) -> McpTransport:
    def client(**given: Any) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=_Judged(seen, last), **given)

    return McpTransport(http_client=client)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.17")
@pytest.mark.parametrize("path, kind", [("/mcp", "http"), ("/sse", "sse")])
async def test_every_request_goes_through_the_client_of_the_caller(
    path: str, kind: Any
) -> None:
    """The caller's client gets what the endpoint says, and a refusal of it ends the call."""
    seen: list[str] = []
    with _serving(_connector().http_app(path=path, transport=kind)) as port:
        endpoint = TransportEndpoint(
            url=f"http://127.0.0.1:{port}{path}",
            timeout_seconds=20.0,
            bearer_token=BEARER,
        )
        async with _judging(seen).session(endpoint) as session:
            assert {tool.name for tool in await session.list_tools()} >= {"where"}
        assert len(seen) > 1 and set(seen) == {f"Bearer {BEARER}"}
        seen.clear()
        with pytest.raises(Exception, match=r"(?i)not to this address|connect"):
            async with _judging(seen, last=1).session(endpoint) as session:
                await session.list_tools()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.17")
async def test_a_client_of_the_caller_is_only_for_http() -> None:
    seen: list[str] = []
    endpoint = TransportEndpoint(in_process=_connector(), timeout_seconds=20.0)
    async with _judging(seen).session(endpoint) as session:
        assert {tool.name for tool in await session.list_tools()} >= {"where"}
    assert seen == []


async def test_a_session_opens_over_stdio() -> None:
    endpoint = TransportEndpoint(
        command=sys.executable, args=("-c", SERVER), timeout_seconds=60.0
    )
    assert await _tools(endpoint) == {"where"}


def _sends_to(target: str, asked: list[str]) -> Callable[..., Any]:
    """A server that sends every request to ``target``."""

    async def app(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return
        asked.append(scope["path"])
        location = [(b"location", target.encode())]
        await send({"type": "http.response.start", "status": 307, "headers": location})
        await send({"type": "http.response.body", "body": b""})

    return app


def _notes(seen: list[Any]) -> Callable[..., Any]:
    """A server that notes whatever reaches it."""

    async def app(scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return
        seen.append(scope["headers"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    return app


@pytest.mark.parametrize("secure", [False, True], ids=["other_host", "https_to_http"])
async def test_a_redirect_to_another_origin_is_refused(
    secure: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second server sees no request, so it sees no credential either."""
    options: dict[str, Any] = {}
    if secure:
        issued = issue_test_certificates()
        issued.server_context(tmp_path)
        (tmp_path / "ca.pem").write_text(issued.ca_pem)
        monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ca.pem"))
        options = {
            "ssl_certfile": str(tmp_path / "server.pem"),
            "ssl_keyfile": str(tmp_path / "server.key"),
        }
    seen: list[Any] = []
    asked: list[str] = []
    host = "127.0.0.1" if secure else "localhost"
    with (
        _serving(_notes(seen)) as other,
        _serving(_sends_to(f"http://{host}:{other}/mcp", asked), **options) as port,
    ):
        endpoint = TransportEndpoint(
            url=f"http{'s' * secure}://127.0.0.1:{port}/mcp",
            timeout_seconds=20.0,
            bearer_token=BEARER,
        )
        with pytest.raises(Exception, match=r"(?i)redirect"):
            await _tools(endpoint)
    assert asked and set(asked) == {"/mcp"}
    assert seen == []


async def test_a_server_that_never_answers_does_not_hold_a_session() -> None:
    """The connection is taken, and then nothing comes."""
    with socket.create_server(("127.0.0.1", 0)) as silent:
        port = silent.getsockname()[1]
        endpoint = TransportEndpoint(
            url=f"http://127.0.0.1:{port}/mcp", timeout_seconds=0.5
        )
        with pytest.raises(Exception, match=r"(?i)timed? ?out"):
            await asyncio.wait_for(_tools(endpoint), 20)


async def test_a_tool_that_never_answers_does_not_hold_a_call() -> None:
    """The stream of the answer is open and empty."""
    with _serving(_connector().http_app()) as port:
        endpoint = TransportEndpoint(
            url=f"http://127.0.0.1:{port}/mcp", timeout_seconds=2.0
        )
        async with McpTransport().session(endpoint) as session:
            with pytest.raises(Exception, match="never") as refused:
                await asyncio.wait_for(session.call_tool("never", {}), 20)
    assert "timed out" in str(refused.value.__cause__).lower()
