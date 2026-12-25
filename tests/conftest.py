"""Shared fixtures: the in-process fixture connector and session factories."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Iterator
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from live_engine import live_ingest

# The SDK and fixture server are imported inside the fixtures that use them:
# importing them here costs several seconds of pydantic model building for every
# pytest process that loads this file, including the nested runs the gate tests
# start, which have no use for them.
if TYPE_CHECKING:
    from scion_sdk.adapters.mcp_tool import McpToolSourceAdapter
    from scion_sdk.ports.session import McpSession
    from scion_sdk.testing.results import SessionFactory


def _factory(build: Callable[[], object]) -> SessionFactory:
    from scion_sdk.ports.session import TransportEndpoint
    from scion_sdk.transports.mcp import McpTransport

    def open_session() -> AbstractAsyncContextManager[McpSession]:
        return McpTransport().session(TransportEndpoint(in_process=build()))

    return open_session


@pytest.fixture
def sessions() -> SessionFactory:
    """Fresh sessions to the well-formed fixture connector."""
    from fixture_server import build_reader_server

    return _factory(build_reader_server)


@pytest.fixture
def malformed_sessions() -> SessionFactory:
    """Fresh sessions to a connector whose records are malformed."""
    from fixture_server import build_malformed_server

    return _factory(build_malformed_server)


@pytest.fixture
def package_root() -> Path:
    """The fixture connector package directory."""
    from fixture_server import PACKAGE_ROOT

    return PACKAGE_ROOT


DEMO_PRESET: dict[str, object] = {
    "action": "stream_contents",
    "cursor_param": "continuation",
    "cursor_path": "continuation",
    "doc_type": "demo_item",
    "id_field": "id",
    "pagination": "cursor",
    "params": {"count": 2},
    "params_style": "json",
    "records_path": "items",
    "server": "demo-mcp",
    "text_field": "text",
    "title_field": "title",
    "tool": "demo_reader",
    "type_field": "kind",
    "updated_field": "published",
    "updated_since_param": "newer_than",
}


@pytest.fixture
def adapter() -> McpToolSourceAdapter:
    """The ``mcp_tool`` adapter for the fixture connector's declared source."""
    from fixture_server import CONNECTOR

    from scion_sdk.adapters.mcp_tool import McpToolSourceAdapter
    from scion_sdk.manifest.model import ResourceSpec, SchemaMapping, SyncSpec

    spec = SyncSpec(
        preset="demo", server="demo-mcp", tool="demo_reader", raw=DEMO_PRESET
    )
    return McpToolSourceAdapter.from_sync_spec(
        spec,
        connector=CONNECTOR,
        mapping_reference=f"connector:{CONNECTOR}",
        schema_mappings={"DemoItem": SchemaMapping(ontology_class="Document")},
        resources=[
            ResourceSpec(name="DemoItem", label="Demo Item", id_prefix="demoitem")
        ],
    )


@pytest.fixture(autouse=True)
def isolated_git_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep temporary repositories independent of the invoking Git hook.

    Autouse: a pre-push hook exports GIT_DIR and friends, and any test that
    shells out to git would otherwise write the real checkout's config
    (a fixture identity leaked into the shared scion-sdk config this way).
    """
    for name in tuple(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)


# Source-connector fixtures live here, not in tests/source_connectors/conftest.py:
# pytest drops a directory conftest for a file that is revisited after an
# unrelated file in an explicit file list (as the fast-tests hook builds), which
# left the activation gate closed for the connector tests.
@pytest.fixture(autouse=True)
def _no_demo_connector_left_behind() -> Iterator[None]:
    """Each test writes its own ``democonn``; a loaded one would stand for the next."""
    yield
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        del sys.modules[name]


@pytest.fixture(autouse=True)
def _open_gate() -> Iterator[None]:
    """Certify every connector so a test can build it."""
    from scion_sdk.source_connectors.registry import set_activation_gate

    set_activation_gate(lambda _source: True)
    yield
    set_activation_gate(None)


@pytest.fixture
def engine_without(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Take one method away from the installed engine client, as an older one lacks it."""
    from scion_sdk.engine_capability import ENGINE_CAPABILITIES

    def remove(method: str) -> None:
        module, attribute = ENGINE_CAPABILITIES[method]
        monkeypatch.delattr(f"{module}.{attribute}")

    return remove


@pytest.fixture
def sqlite_dsn(tmp_path) -> str:
    """A sqlite database with two tables joined by a foreign key."""
    import sqlite3

    path = tmp_path / "app.db"
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE books (
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, author_id INTEGER,
                FOREIGN KEY (author_id) REFERENCES authors(id)
            );
            INSERT INTO authors(id, name) VALUES (1, 'Ada'), (2, 'Grace');
            INSERT INTO books(id, title, author_id) VALUES (1, 'Notes', 1);
            """
        )
    return f"sqlite:///{path}"


#: Fixtures of a helper module that every test may ask for by name.
__all__ = ["live_ingest"]
