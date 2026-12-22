"""A real, ephemeral medulla server for live-path tests.

Starts the ``medulla-server`` binary from the ``medulla[server]``
extra on a private Unix socket with test-only credentials, enrolls the test
signer, creates one graph, and returns a connected
:class:`~scion_sdk.ingest.service.KnowledgeIngest`. Tests skip when
the server package is not installed.
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404 - fixed server argv, test-only
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from scion_sdk.ingest.engine import EngineSettings, connect_ingest
from scion_sdk.ingest.service import KnowledgeIngest

AUDIENCE = "medulla"
TENANT = "tenant:sdk-test"
POLICY = "policy:current"
PRINCIPAL = "service:connector"
GRAPH = "sdk-live"
_SECRET = "sdk-live-engine-" + "test-secret-0123456789abcdef"  # nosec B105  # sanitizer:ignore - synthetic engine test fixture
_SIGNER_KEY = "sdk-live-engine-" + "signer-key-0123456789abcdef"  # nosec B105  # sanitizer:ignore - synthetic engine test fixture
_DATA_KEY = "sdk-live-engine-" + "encryption-key-0123456789abcdef"  # nosec B105
_SECRET_ENV = "SDK_LIVE_ENGINE_SECRET"  # sanitizer:ignore - environment variable name, not a secret value


def _context(roles: list[str], scopes: list[str]) -> dict[str, object]:
    return {
        "principal": PRINCIPAL,
        "tenant": TENANT,
        "audience": AUDIENCE,
        "agent_id": PRINCIPAL,
        "roles": roles,
        "scopes": scopes,
        "policy_version": POLICY,
        "delegation": [],
    }


#: The socket of the engine the current ``live_ingest`` fixture started.
_LIVE: dict[str, Path] = {}


async def scoped_client(scopes: list[str]) -> Any:
    """Another client on the live engine's graph with ``scopes``."""
    from medulla import MedullaClient

    return await MedullaClient.connect(
        socket_path=str(_LIVE["socket"]),
        auth_secret=_SECRET,
        graph_name=GRAPH,
        verified_context=_context(["connector"], scopes),
    )


# Named bounds: every wait on the engine process states why it waits and for how long.
STARTUP_SOCKET_WAIT_S = 90  # a loaded shared runner starts the engine slowly
SHUTDOWN_TERMINATE_WAIT_S = 20  # grace after SIGTERM before the engine is killed
SHUTDOWN_KILL_WAIT_S = 10  # reaping after SIGKILL


def _log_tail(log_path: Path) -> str:
    try:
        return log_path.read_text(errors="replace")[-2000:]
    except OSError:
        return "<engine log unreadable>"


def _wait_for(socket_path: Path, proc: subprocess.Popen[bytes], log_path: Path) -> None:
    deadline = time.monotonic() + STARTUP_SOCKET_WAIT_S
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(
                f"medulla-server exited during startup: {_log_tail(log_path)}"
            )
        if socket_path.exists():
            return
        time.sleep(0.05)
    raise RuntimeError(
        f"medulla-server did not open its socket within {STARTUP_SOCKET_WAIT_S}s "
        f"(startup wait): {_log_tail(log_path)}"
    )


def _stop(proc: subprocess.Popen[bytes]) -> None:
    """Terminate the engine, killing it when it ignores SIGTERM, so no wait is unbounded."""
    proc.terminate()
    try:
        proc.wait(timeout=SHUTDOWN_TERMINATE_WAIT_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=SHUTDOWN_KILL_WAIT_S)


def _bootstrap(socket_path: Path) -> None:
    from medulla.client import SyncMedullaClient

    client = SyncMedullaClient.connect(
        socket_path=str(socket_path),
        auth_secret=_SECRET,
        verified_context=_context([], ["security:bootstrap"]),
    )
    try:
        client.consensus.bootstrap_system_identity(
            agent_id=PRINCIPAL, signer_id=PRINCIPAL, signer_key=_SIGNER_KEY
        )
    finally:
        client.close()
    client = SyncMedullaClient.connect(
        socket_path=str(socket_path),
        auth_secret=_SECRET,
        verified_context=_context(["test"], ["*"]),
    )
    try:
        client.tenants.create(GRAPH)
    finally:
        client.close()


@pytest.fixture
def live_ingest(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[KnowledgeIngest]:
    """A knowledge-ingest service connected to a fresh real engine."""
    from medulla.server_binary import (
        ServerBinaryNotFoundError,
        resolve_server_binary,
    )

    try:
        binary = resolve_server_binary()
    except ServerBinaryNotFoundError:
        pytest.skip("medulla[server] is not installed")
    root = Path(tmp_path_factory.mktemp("eg"))
    socket_path = root / "eg.sock"
    (root / "security").mkdir()
    env = {
        **os.environ,
        "GRAPH_SERVICE_AUTH_SECRET": _SECRET,
        "MEDULLA_AUDIENCE": AUDIENCE,
        "MEDULLA_TENANT": TENANT,
        "MEDULLA_POLICY_VERSION": POLICY,
        "MEDULLA_REQUIRE_OIDC": "false",
        "MEDULLA_SECURITY_STATE_DIR": str(root / "security"),
        "MEDULLA_SIGNER_KEYS_JSON": json.dumps(
            {
                PRINCIPAL: {
                    "key": _SIGNER_KEY,
                    "allowed_roles": [
                        "pack-admin",
                        "pack-import",
                        "source-writer",
                        "source-member",
                        "source-outsider",
                    ],
                    "may_grant_system": True,
                }
            }
        ),
        "MEDULLA_ENCRYPTION_KEY": _DATA_KEY,
    }
    with (root / "engine.log").open("wb") as log:
        proc = subprocess.Popen(  # nosec B603 - fixed argv
            [
                binary,
                "--socket-path",
                str(socket_path),
                "--auth-secret",
                _SECRET,
                "--persist-dir",
                str(root / "data"),
            ],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_for(socket_path, proc, root / "engine.log")
            _bootstrap(socket_path)
            _LIVE["socket"] = socket_path
            monkeypatch.setenv(_SECRET_ENV, _SECRET)
            yield connect_ingest(
                EngineSettings(
                    endpoint=f"unix://{socket_path}",
                    auth_secret_ref=f"env://{_SECRET_ENV}",
                    tenant=TENANT,
                    graph=GRAPH,
                    principal=PRINCIPAL,
                    policy_version=POLICY,
                )
            )
        finally:
            _stop(proc)
