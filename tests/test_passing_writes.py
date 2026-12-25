"""A tool writes to the graph only when that is the job it states."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from connector_dist import build

from scion_sdk.testing.passing_writes import (
    INGEST_IN_PASSING,
    INGEST_SAYS_READ,
    graph_writes,
    passing_writes,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R978.1")

_CLIENT = '''\
from scion_sdk.config import setting
from scion_sdk.ingest import (
    ChangeSet, IngestBinding, KnowledgeIngest, current_ingest, ingest_changes
)
from scion_sdk.ingest import SourceStream

OWN = IngestBinding(contract_iri="contract:demo", connector="demo", stream="items")
STREAM = SourceStream(OWN)


def _store(rows, ingest: KnowledgeIngest | None = None):
    service = ingest or current_ingest()
    return service.submit_blocking(OWN, ChangeSet())


def _maybe_store(rows):
    if setting("DEMO_AUTO_INGEST", False):
        _store(rows)
    return rows


class Api:
    """The demo client."""

    def list_items(self) -> dict:
        """GET /items: List the items."""
        return {"items": []}

    def search(self, words: str) -> dict:
        """GET /search: Search."""
        return self._kept({"items": []})

    def _kept(self, rows):
        return _maybe_store(rows)


def by_function(client):
    ingest_changes(OWN, ChangeSet())


async def by_stream(client):
    return await STREAM.records("item", client.list_items())


async def by_late_import(client):
    from democonn.api_client import _store as keep

    keep([])


async def in_a_thread(client, run):
    return await run(_store, [])


def by_client(client):
    return client.search("x")


def receipt_only(client):
    receipt = client.list_items()
    return receipt.submit("x")


def get_client():
    return Api()
'''
_INIT = '''\
"""Demo."""
from scion_sdk.connector import Connector

from .api_client import OWN, Api, _store, get_client


def register(context):
    @context.server.tool(annotations={"readOnlyHint": False}, tags={"ingest"})
    def demo_ingest_items() -> dict:
        """Store the items in the graph."""
        _store([])
        return {}

    @context.server.tool(annotations={"readOnlyHint": True}, tags={"ingest"})
    def demo_ingest_quietly() -> dict:
        """Store the items in the graph."""
        _store([])
        return {}

    @context.server.tool(annotations={"readOnlyHint": True})
    def demo_status() -> dict:
        """Return the state."""
        _store([])
        return {}


connector = Connector(api=Api, get_client=get_client, extra_registrations=(register,))
'''


@pytest.fixture
def demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    build(tmp_path, extra_files={"api_client.py": _CLIENT, "__init__.py": _INIT})
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    yield importlib.import_module("democonn.api_client")
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


def test_each_way_to_the_graph_is_found_and_data_is_not(demo: ModuleType) -> None:
    def found(name: str) -> str:
        return graph_writes(getattr(demo, name), "democonn", (demo.Api,))

    for name in ("by_function", "by_stream", "by_late_import", "in_a_thread"):
        assert found(name), name
    assert found("by_client") == "service.submit_blocking"
    assert found("receipt_only") == ""


def test_a_read_that_stores_when_a_setting_is_on_is_named(demo: ModuleType) -> None:
    from scion_sdk.connector import resolve_connector

    assert passing_writes(resolve_connector("democonn")) == [
        f"{INGEST_IN_PASSING} Api.search: service.submit_blocking",
        f"{INGEST_IN_PASSING} demo_status: service.submit_blocking",
        f"{INGEST_SAYS_READ} demo_ingest_quietly",
    ]
