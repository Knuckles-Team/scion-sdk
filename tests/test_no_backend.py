"""A conformance check holds the process back from every backend."""

from __future__ import annotations

import asyncio
import socket
import subprocess  # nosec B404 - the start is refused, which is what is tested
import sys
from pathlib import Path

import httpx
import pytest

from scion_sdk.config.instances import ConnectorInstances
from scion_sdk.mcp import _method_invoke
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse
from scion_sdk.testing.no_backend import (
    BackendRefused,
    clients_are_replaceable,
    no_backend,
    replaced_clients,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")


def _open(path: str) -> None:
    with socket.socket(socket.AF_UNIX) as client:
        client.connect(path)


def _send(address: tuple[str, int]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(b"x", address)


def test_every_way_out_is_refused_and_named(tmp_path: Path) -> None:
    path = str(tmp_path / "backend.sock")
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
