"""Each network setting of a connector, on a real listener (SCION-CONNECTOR-CONTROL-R025.3.1)."""

from __future__ import annotations

import contextlib
import os
import socket
import ssl
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from scion_sdk.mcp.bounded_server import BoundedServer
from scion_sdk.mcp.exposure import NetworkExposureError
from scion_sdk.mcp.network import NetworkServingConfig
from scion_sdk.mcp.server import create_mcp_server
from scion_sdk.testing.certificates import CertificateSet, issue_test_certificates

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.3.1")

#: A connector that calls ``run`` itself, as many do.
SERVER = """
import sys
from scion_sdk.mcp.server import create_mcp_server
args, mcp, _ = create_mcp_server("demo", version="1", command_args=sys.argv[1:])
mcp.run(transport=args.transport, host=args.host, port=args.port)
"""
HELLO = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
ACCEPT = {"accept": "application/json, text/event-stream"}
Start = Callable[..., "Listener"]


class Listener:
    def __init__(self, port: int, log: Path) -> None:
        self.port, self.log = port, log

    def post(self, body: Any = None, path: str = "/mcp", **headers: str) -> Any:
        named = {name.replace("_", "-"): value for name, value in headers.items()}
        return httpx.post(
            f"http://127.0.0.1:{self.port}{path}",
            json=body or HELLO,
            headers=ACCEPT | named,
            timeout=20,
        )

    def health(self, **options: Any) -> Any:
        return httpx.get(f"http://127.0.0.1:{self.port}/health", **options)


def _free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        return int(found.getsockname()[1])


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Start]:
    running: list[subprocess.Popen[bytes]] = []

    def started(*options: str, port: int | None = None, **env: str) -> Listener:
        port = port or _free_port()
        listener = Listener(port, tmp_path / f"{port}.log")
        network = ["--transport", "streamable-http", "--host", "127.0.0.1"]
        base = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR") if k in os.environ}
        with listener.log.open("wb") as log:
            process = subprocess.Popen(
                [
                    *(sys.executable, "-c", SERVER, *network, "--port", str(port)),
                    *("--auth-type", "none", *options),
                ],
                env=base | {"MCP_FLEET_REGISTRATION": "false"} | env,
                stdout=log,
                stderr=log,
            )
        running.append(process)
        until = time.monotonic() + 60
        while process.poll() is None and time.monotonic() < until:
            with contextlib.suppress(OSError):
                socket.create_connection(("127.0.0.1", port), 1).close()
                return listener
            time.sleep(0.05)
        raise RuntimeError(listener.log.read_text("utf-8"))

    yield started
    for process in running:
        process.terminate()
    for process in running:
        process.wait(30)


def test_a_connector_without_settings_answers_its_own_machine_only(
    start: Start,
) -> None:
    listener = start()
    own = f"127.0.0.1:{listener.port}"
    assert listener.post().status_code == 200
    assert listener.post(host="other.example").status_code == 400
    assert listener.post(origin="https://other.example").status_code == 403
    assert listener.post(host=own).status_code == 200


def test_a_listed_host_counts_at_each_port_and_a_listed_port_alone(
    start: Start,
) -> None:
    listener = start("--allowed-hosts", "Demo.example,other.example:8000,[fd00::1]")
    for host in (
        "demo.example",
        "DEMO.example.",
        "demo.example:8000",
        "demo.example:9",
    ):
        assert listener.post(host=host).status_code == 200, host
    for host in ("other.example:8000", "[fd00::1]", "[fd00::1]:81"):
        assert listener.post(host=host).status_code == 200, host
    for host in ("other.example", "other.example:9", "x.demo.example", "[fd00::2]"):
        assert listener.post(host=host).status_code == 400, host


def test_a_probe_by_address_learns_only_that_the_server_is_alive(start: Start) -> None:
    listener = start("--allowed-hosts", "demo.example")
    probe = listener.health(headers={"host": "10.1.2.3:8000"})
    assert (probe.status_code, probe.json()) == (200, {"status": "ok"})
    for path in ("/health/ready", "/health/", "/ready", "/mcp"):
        assert listener.post(path=path, host="10.1.2.3:8000").status_code == 400, path


def test_a_listed_origin_is_admitted(start: Start) -> None:
    listener = start("--allowed-origins", "https://console.example")
    assert listener.post(origin="https://console.example").status_code == 200
    assert listener.post(origin="https://other.example").status_code == 403


def test_an_exposed_listener_without_a_list_of_origins_warns(start: Start) -> None:
    exposed = ("--host", "0.0.0.0", "--allowed-hosts", "demo.example")
    page = {"host": "demo.example", "origin": "https://other.example"}
    listener = start(*exposed)
    assert listener.post(**page).status_code == 200
    assert "MCP_ALLOWED_ORIGINS is not set" in listener.log.read_text("utf-8")
    strict = start(*exposed, "--allowed-origins", "https://console.example")
    assert strict.post(**page).status_code == 403
    with pytest.raises(RuntimeError, match="requires exact allowed hosts"):
        start("--host", "0.0.0.0")


def test_a_proxy_outside_its_networks_is_refused(start: Start) -> None:
    behind = ("--tls-terminated", "--trusted-proxy-cidrs")
    assert start(*behind, "127.0.0.0/8").post().status_code == 200
    refused = start(*behind, "10.0.0.0/8")
    assert refused.post().status_code == 403
    assert refused.health().status_code == 200


def _written(folder: Path, issued: CertificateSet) -> tuple[str, ...]:
    files = {
        "--tls-certfile": issued.server_cert_pem,
        "--tls-keyfile": issued.server_key_pem,
    }
    options: list[str] = []
    for option, pem in files.items():
        file = folder / f"{option[2:]}.pem"
        file.write_text(pem, "utf-8")
        options += [option, str(file)]
    return tuple(options)


def test_a_certificate_is_served_and_clear_text_is_not(
    start: Start, tmp_path: Path
) -> None:
    issued = issue_test_certificates()
    listener = start(*_written(tmp_path, issued))
    trust = ssl.create_default_context(cadata=issued.ca_pem)
    url = f"https://127.0.0.1:{listener.port}/health"
    assert httpx.get(url, verify=trust).json() == {"status": "ok"}
    with pytest.raises(httpx.TransportError):
        listener.health()


def test_a_certificate_that_cannot_be_served_refuses_the_start(
    start: Start, tmp_path: Path
) -> None:
    options = _written(tmp_path, issue_test_certificates())
    Path(options[3]).write_text(issue_test_certificates().server_key_pem, "utf-8")
    with pytest.raises(RuntimeError, match="TLS_CERTIFICATE_UNUSABLE"):
        start(*options)
    Path(options[3]).unlink()
    with pytest.raises(RuntimeError, match="unavailable"):
        start(*options)


@pytest.mark.parametrize("limit", [2_048, 6 * 1024 * 1024])
def test_the_size_of_a_request_ends_at_the_setting(start: Start, limit: int) -> None:
    """A larger limit than the one of the MCP library counts, too."""
    listener = start("--max-request-bytes", str(limit))
    params = {**HELLO["params"], "_meta": {"fill": "x" * (limit - 1_024)}}  # type: ignore[dict-item]
    assert listener.post(HELLO | {"params": params}).status_code == 200
    params["_meta"] = {"fill": "x" * limit}
    assert listener.post(HELLO | {"params": params}).status_code == 413


def test_a_body_that_does_not_come_ends_at_the_setting(start: Start) -> None:
    listener = start("--request-body-timeout-seconds", "1")
    with socket.create_connection(("127.0.0.1", listener.port), 20) as slow:
        slow.sendall(
            f"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:{listener.port}\r\n"
            "Content-Length: 10\r\n\r\n".encode()
        )
        assert b" 408 " in slow.recv(200)


# -- every field ----------------------------------------------------------------------

BASE: Any = {
    "transport": "streamable-http",
    "host": "127.0.0.1",
    "port": 8000,
    "auth_type": "none",
    "allowed_hosts": ("demo.example",),
}
#: Another value for each field that the listener uses.
OTHER: dict[str, Any] = {
    "transport": "sse",
    "host": "localhost",
    "port": 8001,
    "allowed_hosts": ("other.example",),
    "allowed_origins": ("https://console.example",),
    "tls_terminated": True,
    "trusted_proxy_cidrs": ("10.0.0.0/8",),
    "max_request_bytes": 2_048,
    "request_body_timeout_seconds": 2.0,
    "limit_concurrency": 5,
    "backlog": 6,
    "timeout_keep_alive": 7,
    "timeout_graceful_shutdown": 8,
}
#: They decide whether the server is built at all; the sign-in reads the first one.
AT_THE_BUILD = {"auth_type", "auth_explicit"}
FILES = {"tls_certfile", "tls_keyfile"}


async def _listening(
    config: NetworkServingConfig, monkeypatch: pytest.MonkeyPatch
) -> tuple[Any, ...]:
    """What reaches the server process: its checks from the outside in, and its options."""
    served: list[uvicorn.Config] = []

    async def noted(server: uvicorn.Server) -> None:
        served.append(server.config)

    monkeypatch.setattr(uvicorn.Server, "serve", noted)
    _, mcp, _ = create_mcp_server("demo", version="1", command_args=[])
    mcp._boundary = config  # type: ignore[attr-defined]
    sizes: list[Any] = []
    app = mcp.http_app

    def noted_app(**options: Any) -> Any:
        sizes.append((options["transport"], options["max_request_body_size"]))
        return app(**options)

    monkeypatch.setattr(
        mcp,
        "http_app",
        noted_app,
    )
    await mcp.run_http_async(host=config.host, port=config.port)
    (used,) = served
    options = (
        *(used.host, used.port, used.ssl_certfile, used.ssl_keyfile, used.backlog),
        *(used.limit_concurrency, used.timeout_keep_alive),
        used.timeout_graceful_shutdown,
    )
    checks = [
        (m.cls.__name__, sorted(m.kwargs.items()))
        for m in config.fastmcp_run_kwargs()["middleware"]
    ]
    chain: list[str] = []
    app_now: Any = used.app
    for _ in checks:
        chain.append(type(app_now).__name__)
        app_now = app_now.app
    assert chain == [name for name, _ in checks]
    return sizes[0], options, checks


@pytest.mark.parametrize("name", [field.name for field in fields(NetworkServingConfig)])
async def test_no_field_of_the_boundary_is_without_effect(
    name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A new field needs an entry above, and the listener has to use it."""
    if name in AT_THE_BUILD:
        with pytest.raises(NetworkExposureError):
            NetworkServingConfig(**BASE | {"host": "0.0.0.0", "auth_explicit": False})
        return
    if name in FILES:
        options = _written(tmp_path, issue_test_certificates())
        base = NetworkServingConfig(**BASE)
        other = replace(base, tls_certfile=options[1], tls_keyfile=options[3])
    else:
        proxied: dict[str, Any] = {"trusted_proxy_cidrs": ("127.0.0.0/8",)}
        if name == "trusted_proxy_cidrs":
            proxied["tls_terminated"] = True
        base = NetworkServingConfig(**BASE | proxied)
        other = replace(base, **{name: OTHER[name]})
    before = await _listening(base, monkeypatch)
    assert before != await _listening(other, monkeypatch)


async def test_another_listener_than_the_checked_one_is_refused() -> None:
    command = [
        "--transport",
        "streamable-http",
        "--port",
        "8000",
        "--auth-type",
        "none",
    ]
    _, mcp, _ = create_mcp_server("demo", version="1", command_args=command)
    assert isinstance(mcp, BoundedServer)
    with pytest.raises(NetworkExposureError, match="checked for host"):
        await mcp.run_http_async(host="0.0.0.0", port=8000)
    with pytest.raises(NetworkExposureError, match="allowed_hosts"):
        await mcp.run_http_async(allowed_hosts=["*"])


async def test_a_server_built_for_stdio_warns_when_it_listens(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def ended(_server: uvicorn.Server) -> None:
        return None

    monkeypatch.setattr(uvicorn.Server, "serve", ended)
    _, mcp, _ = create_mcp_server("demo", version="1", command_args=[])
    await mcp.run_http_async(host="127.0.0.1", port=0)
    assert "without the checked network settings" in capsys.readouterr().err
