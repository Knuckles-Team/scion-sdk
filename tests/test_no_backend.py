"""A conformance check holds the process back from every backend."""

from __future__ import annotations

import asyncio
import importlib.util
import multiprocessing
import socket
import subprocess  # nosec B404 - the start is refused, which is what is tested
import sys
from pathlib import Path
from types import ModuleType

import httpx
import pytest

from scion_sdk.config.instances import ConnectorInstances
from scion_sdk.mcp import _method_invoke
from scion_sdk.mcp.client_stand_in import replaced_clients
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse
from scion_sdk.testing.no_backend import (
    BackendRefused,
    clients_are_replaceable,
    no_backend,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")


def _open(path: str) -> None:
    with socket.socket(socket.AF_UNIX) as client:
        client.connect(path)


def _send(address: tuple[str, int]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(b"x", address)


def test_every_way_out_is_refused_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A name without its folder: a system limits the length of the whole path.
    monkeypatch.chdir(tmp_path)
    path = "backend.sock"
    with (
        ScriptedHttpServer(ScriptedResponse()) as other,
        socket.socket(socket.AF_UNIX) as listening,
    ):
        # Both were there before the check, as a backend on this machine is.
        listening.bind(path)
        listening.listen()
        with no_backend() as refused:
            with pytest.raises(httpx.ConnectError):
                httpx.get(other.base_url)
            with pytest.raises(BackendRefused):
                _open(path)
            with pytest.raises(BackendRefused):
                _send(("127.0.0.1", 9))
            with pytest.raises(BackendRefused):
                subprocess.run([sys.executable, "-c", ""], check=True)  # nosec B603
        assert other.requests == []
        assert len(refused) == 4 and "a new process" in refused[-1]
        # Afterwards nothing is refused any more.
        assert httpx.get(other.base_url).status_code == 200


def test_an_asynchronous_client_is_refused_too() -> None:
    async def leave() -> None:
        async with httpx.AsyncClient() as client:
            await client.get("http://192.0.2.1/")

    with no_backend() as refused, pytest.raises(httpx.ConnectError):
        asyncio.run(leave())
    assert refused == ["a connection to ('192.0.2.1', 80)"]


def test_a_server_that_the_check_itself_starts_is_reached() -> None:
    with (
        no_backend() as refused,
        ScriptedHttpServer(ScriptedResponse(status=204)) as own,
    ):
        assert httpx.get(own.base_url).status_code == 204
    assert refused == []


def test_a_lookup_and_a_new_interpreter_are_refused() -> None:
    with no_backend() as refused:
        with pytest.raises(BackendRefused):
            socket.getaddrinfo("backend.example", 443)
        with pytest.raises(BackendRefused):
            socket.gethostbyname("backend.example")
        assert socket.getaddrinfo("127.0.0.1", 80)
        assert socket.getnameinfo(("127.0.0.1", 80), socket.NI_NUMERICSERV)
        with pytest.raises(BackendRefused):
            socket.gethostbyaddr("192.0.2.1")
        with pytest.raises(BackendRefused):
            socket.getnameinfo(("192.0.2.1", 80), 0)
        if sys.version_info >= (3, 14):
            from concurrent import interpreters

            with pytest.raises(BackendRefused):
                interpreters.create()
            assert "interpreter" in refused[-1]
    assert "backend.example" in refused[0]


def test_a_process_of_multiprocessing_is_refused() -> None:
    with no_backend() as refused:
        with pytest.raises(BackendRefused):
            multiprocessing.get_context("spawn").Process(target=print).start()
        with pytest.raises(BackendRefused):
            multiprocessing.get_context("fork").Process(target=print).start()
    assert len(refused) >= 2


def test_a_guard_inside_a_guard_ends_alone() -> None:
    with ScriptedHttpServer(ScriptedResponse()) as other:
        with no_backend() as outer:
            with no_backend():
                pass
            with pytest.raises(httpx.ConnectError):
                httpx.get(other.base_url)
            assert len(outer) == 1
        assert httpx.get(other.base_url).status_code == 200


def test_an_own_socket_of_another_kind_opens_no_port() -> None:
    with socket.socket() as backend:
        backend.bind(("127.0.0.1", 0))
        backend.listen()
        address = backend.getsockname()
        with no_backend(), socket.socket(type=socket.SOCK_DGRAM) as own:
            own.bind(address)
            with socket.socket() as client, pytest.raises(BackendRefused):
                client.connect(address)


def test_the_client_of_a_named_instance_is_replaced_too() -> None:
    stand_in = object()
    with replaced_clients(lambda: stand_in):
        found = asyncio.run(_method_invoke._resolve_client(lambda: "real"))
        named = ConnectorInstances.client_for(None, "second")  # type: ignore[arg-type]
    assert found is named is stand_in
    assert asyncio.run(_method_invoke._resolve_client(lambda: "real")) == "real"


def test_only_a_function_of_the_sdk_has_a_client_that_can_be_replaced() -> None:
    def own() -> None:
        """Code of a connector."""

    assert clients_are_replaceable(_method_invoke.jsonable_result)
    assert not clients_are_replaceable(own)
    assert not clients_are_replaceable(print)


@pytest.fixture(params=["installed", "stand-in"])
def native_loop(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> ModuleType:
    """The real uvloop where it is installed, and a stand-in of the same shape."""
    if request.param == "installed" and importlib.util.find_spec("uvloop"):
        return importlib.import_module("uvloop")
    module = ModuleType("uvloop")
    exec(  # nosec B102 - the text stands here
        "import asyncio\n"
        "class Loop(asyncio.SelectorEventLoop): pass\n"
        "def new_event_loop(): return Loop()\n"
        "def run(main, *, loop_factory=new_event_loop):\n"
        "    return asyncio.run(main, loop_factory=loop_factory)\n",
        module.__dict__,
    )
    monkeypatch.setitem(sys.modules, "uvloop", module)
    return module


def test_an_event_loop_in_native_code_cannot_be_created(
    native_loop: ModuleType,
) -> None:
    async def nothing() -> int:
        return 1

    with no_backend() as refused:
        for make in (native_loop.Loop, native_loop.new_event_loop):
            with pytest.raises(BackendRefused):
                make()
        coroutine = nothing()
        with pytest.raises(BackendRefused):
            native_loop.run(coroutine)
        coroutine.close()
    assert len(refused) == 3 and "uvloop" in refused[0]
    assert native_loop.run(nothing()) == 1


@pytest.mark.usefixtures("native_loop")
def test_the_server_of_the_check_runs_where_a_connection_is_heard() -> None:
    from fastmcp import Client, FastMCP

    from scion_sdk.testing.approval_path import _served

    server = FastMCP("demo")

    @server.tool
    async def leave() -> str:
        try:
            async with httpx.AsyncClient() as client:
                await client.get("http://192.0.2.1/")
        except httpx.ConnectError:
            return type(asyncio.get_running_loop()).__module__
        return "it got out"

    async def ask(url: str) -> str:
        async with Client(url) as client:
            return (await client.call_tool("leave", {})).data

    with no_backend() as refused, _served(server) as url:
        assert asyncio.run(ask(url)).startswith("asyncio.")
    assert refused == ["a connection to ('192.0.2.1', 80)"]
