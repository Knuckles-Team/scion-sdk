"""A system that never answers stops one call and not the connector (R984.4)."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import socket
import threading
import time
import urllib.request
from collections.abc import Iterator
from typing import Any

import anyio
import httpx
import pytest
import requests
from fastmcp import Client, FastMCP
from fastmcp.dependencies import Depends
from fastmcp.exceptions import ToolError

from scion_sdk import client_building
from scion_sdk.client_building import (
    CLIENT_BUILD_SECONDS,
    build_client,
    build_dependencies_beside_the_loop,
)
from scion_sdk.exceptions import RefusalError
from scion_sdk.http.options import CONNECT_TIMEOUT_SECONDS, connect_limited
from scion_sdk.http.requests import create_requests_session
from scion_sdk.ingest.stream import open_client
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.mcp.secret_redaction import install

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984.4")


@pytest.fixture
def silent() -> Iterator[str]:
    """A system that takes the connection and never answers."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"


class Api:
    """A client that asks its system for something while it is built."""

    address = ""

    def __init__(self) -> None:
        with urllib.request.urlopen(self.address, timeout=4) as answer:
            answer.read()

    def get_items(self) -> list[str]:
        """GET /items"""
        return ["one"]


def _by_operation(server: FastMCP[Any]) -> None:
    register_method_tools(server, Api, Api, prefix="t")


def _by_dependency(server: FastMCP[Any]) -> None:
    def factory() -> Api:
        return Api()

    built = Depends(factory)

    @server.tool(annotations={"readOnlyHint": True})
    async def t_get_items(client: Api = built) -> list[str]:
        return client.get_items()

    tool = server.local_provider._components["tool:t_get_items@"]
    build_dependencies_beside_the_loop([tool], __name__.partition(".")[0])


@pytest.mark.parametrize("register", [_by_operation, _by_dependency])
async def test_another_caller_gets_the_list_while_the_system_is_silent(
    silent: str, monkeypatch: pytest.MonkeyPatch, register: Any
) -> None:
    monkeypatch.setattr(Api, "address", silent)
    monkeypatch.setattr(client_building, "CLIENT_BUILD_SECONDS", 1.5)
    server: FastMCP[Any] = FastMCP("t")
    register(server)
    install(server)
    async with Client(server) as first, Client(server) as second:
        call = asyncio.create_task(first.call_tool("t_get_items", {}))
        await asyncio.sleep(0.3)
        started = time.monotonic()
        assert [tool.name for tool in await second.list_tools()] == ["t_get_items"]
        assert time.monotonic() - started < 1, "the loop was not held"
        assert not call.done()
        with pytest.raises(ToolError, match="the system is not reachable: no answer"):
            await call
        started = time.monotonic()
        with pytest.raises(ToolError, match="an earlier attempt still waits"):
            await second.call_tool("t_get_items", {})
        assert time.monotonic() - started < 1


async def test_one_client_is_built_at_a_time_and_a_later_one_is_welcome() -> None:
    built: list[int] = []
    inside = threading.Semaphore(1)

    def factory() -> int:
        assert inside.acquire(blocking=False), "two builds at once"
        time.sleep(0.02)
        built.append(len(built))
        inside.release()
        return len(built)

    async with anyio.create_task_group() as group:
        for _ in range(5):
            group.start_soon(build_client, factory)
    assert built == [0, 1, 2, 3, 4]


async def test_a_lost_build_ends_and_the_next_one_runs(monkeypatch: Any) -> None:
    monkeypatch.setattr(client_building, "CLIENT_BUILD_SECONDS", 0.1)
    slow = threading.Event()

    def factory() -> str:
        slow.wait(5)
        return "client"

    with pytest.raises(RefusalError) as refused:
        await build_client(factory)
    assert refused.value.reason == "UPSTREAM_UNAVAILABLE"
    slow.set()
    await asyncio.sleep(0.2)
    assert await build_client(factory) == "client"


async def test_each_kind_of_factory_gives_its_client() -> None:
    async def later() -> str:
        return "async"

    def loops() -> str:
        asyncio.get_running_loop()
        return "on the loop"

    assert await build_client(later) == "async"
    assert await build_client(lambda: later()) == "async"
    assert await build_client(loops) == "on the loop"
    key = ("instance", "a")
    assert await build_client(functools.partial(str, 5), key=key) == "5"

    def broken() -> str:
        raise requests.ConnectionError("https://user:secret@host refused")

    with pytest.raises(RefusalError, match="not reachable: ConnectionError") as refused:
        await build_client(broken)
    assert "secret" not in str(refused.value)

    def wrong() -> str:
        raise ValueError("no token is set")

    with pytest.raises(ValueError, match="no token is set"):
        await build_client(wrong)


async def test_a_dependency_closes_what_it_opened() -> None:
    ended: list[str] = []

    @contextlib.contextmanager
    def held() -> Iterator[str]:
        yield "client"
        ended.append("closed")

    def factory() -> Any:
        return held()

    server: FastMCP[Any] = FastMCP("t")

    opened = Depends(factory)

    @server.tool(annotations={"readOnlyHint": True})
    async def look(client: str = opened) -> str:
        return client

    tool = server.local_provider._components["tool:look@"]
    build_dependencies_beside_the_loop([tool], __name__.partition(".")[0])
    async with Client(server) as client:
        assert (await client.call_tool("look", {})).data == "client"
    assert ended == ["closed"]


async def test_an_ingest_builds_its_client_beside_the_loop_too() -> None:
    loop_thread = threading.get_ident()
    async with open_client(threading.get_ident) as built_on:
        assert built_on != loop_thread


def test_the_connection_has_a_limit_of_its_own(monkeypatch: Any) -> None:
    limited = connect_limited(120.0)
    assert (limited.connect, limited.read) == (CONNECT_TIMEOUT_SECONDS, 120.0)
    assert connect_limited(2.0).connect == 2.0
    own = httpx.Timeout(60.0)
    assert connect_limited(own) is own
    seen: list[Any] = []

    def send(self: Any, request: Any, **kwargs: Any) -> Any:
        seen.append(kwargs["timeout"])
        raise requests.ConnectionError

    monkeypatch.setattr(requests.Session, "send", send)
    session = create_requests_session()
    for timeout in (90, (1, 2)):
        with pytest.raises(requests.ConnectionError):
            session.get("https://a.example/", timeout=timeout)
    assert seen == [(CONNECT_TIMEOUT_SECONDS, 90), (1, 2)]


def test_a_build_ends_before_the_time_of_a_call() -> None:
    assert 0 < CONNECT_TIMEOUT_SECONDS < CLIENT_BUILD_SECONDS < 60
