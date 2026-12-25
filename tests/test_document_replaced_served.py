"""A record that a connector sends again replaces the stored one, and the tool says so."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
import test_ingest_accepted_pack_live as live
from fastmcp import FastMCP
from live_engine import live_ingest, scoped_client  # noqa: F401

from scion_sdk.ingest import ChangeSet, ContractSource, Document, KnowledgeIngest
from scion_sdk.ingest.stream import SourceStream
from scion_sdk.ingest.tools import REPLACES_NOTE, IngestTool, ingest_registration

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R978.2")

FIRST = "The first version speaks of copper pipes in the cellar."
SECOND = "The second version speaks of wooden beams under the roof."


def test_the_engine_holds_one_document_with_the_last_text(
    live_ingest: KnowledgeIngest,  # noqa: F811 - pytest fixture
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fields = {"title": "title", "text": "body"}
    mapping = {"ontology_class": "Document", "fields": fields}
    monkeypatch.setitem(live.MAPPINGS, "Document", mapping)
    live._provision()
    binding = ContractSource().bind(live.CONNECTOR, "docs", connector_version="2")

    async def send_twice() -> list[Any]:
        await live._accept_pack("2")
        for text in (FIRST, SECOND):
            change = ChangeSet(documents=(Document("doc:1", text, title="Report"),))
            await live_ingest.submit(binding, change)
        client = await scoped_client(["*"])
        try:
            rows = await client.query.cypher_read("MATCH (n) RETURN n LIMIT 1000")
        finally:
            await client.close()
        return [row["n"]["body"] for row in rows if row["n"].get("body")]

    held = asyncio.run_coroutine_threadsafe(send_twice(), live_ingest._loop).result(90)
    assert held == [SECOND]


async def test_every_ingest_tool_says_that_it_replaces() -> None:
    def pages(client: Any, space: str) -> list[dict[str, str]]:
        """Store the pages of a space in the graph."""
        return []

    stream = SourceStream(ContractSource().bind("demo-mcp", "pages"))
    tools = [IngestTool("demo_ingest_pages", "Store pages", pages, kind="page")]
    mcp: FastMCP[Any] = FastMCP("demo")
    ingest_registration(stream, tools, object)(SimpleNamespace(server=mcp))  # type: ignore[arg-type]
    (served,) = await mcp.list_tools()
    assert served.description == (
        f"Store the pages of a space in the graph.\n\n{REPLACES_NOTE}"
    )
