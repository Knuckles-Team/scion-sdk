"""Two connectors land one shared key node, and the emission cost is bounded (SCION-SOURCE-INGEST-R926.21)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from ingest_fakes import CONTRACT, SinkBackedEngine

from scion_sdk.ingest.service import KnowledgeIngest
from scion_sdk.ingest.source_sync import SourceSyncRunner
from scion_sdk.links import contracts as contracts_module
from scion_sdk.manifest.sources import IngestSourceSpec
from tests.links.link_support import install, source, ticket_contract
from tests.test_source_sync import _Checkpoints

RECORDED = Path(__file__).parent / "recorded"
KEY_ID = "linkkey:ticket-link:ticket:INC0012345"


def _connector(name: str, tool: str, fixture: str) -> FastMCP:
    """A connector serving one recorded fixture as the declared read tool."""
    served = json.loads((RECORDED / fixture).read_text(encoding="utf-8"))
    mcp = FastMCP(name)

    @mcp.tool(name=tool, annotations={"readOnlyHint": True})
    def read() -> dict[str, Any]:
        """Serve the recorded records."""
        return served

    return mcp


class _ClientSession:
    """An SDK source session over a real MCP client."""

    def __init__(self, client: Client) -> None:
        self._client = client

    async def tool_is_read_only(self, name: str) -> bool:
        tools = {tool.name: tool for tool in await self._client.list_tools()}
        annotations = tools[name].annotations
        return bool(annotations and annotations.read_only_hint)

    async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        result = await self._client.call_tool(name, dict(arguments))
        return result.structured_content or json.loads(result.content[0].text)


ANCHOR_SPEC = IngestSourceSpec.model_validate(
    source(
        "Ticket",
        [
            {
                "relationship": "hasLinkKey",
                "target_field": "number",
                "contract": "ticket-link",
                "role": "anchor",
            }
        ],
        tools=("read_tickets",),
        cursor_field="updated",
    )
)
REFERENCE_SPEC = IngestSourceSpec.model_validate(
    source(
        "ChatRoom",
        [
            {
                "relationship": "timelineOf",
                "target_field": "incident",
                "contract": "ticket-link",
                "role": "reference",
            }
        ],
        tools=("read_rooms",),
        cursor_field="updated",
    )
)


async def _sync(
    name: str, tool: str, fixture: str, spec: IngestSourceSpec
) -> SinkBackedEngine:
    engine = SinkBackedEngine()
    async with Client(_connector(name, tool, fixture)) as client:
        runner = SourceSyncRunner(
            connector=name,
            server=name,
            session=_ClientSession(client),
            ingest=KnowledgeIngest(engine),
            checkpoints=_Checkpoints(),
            contract=CONTRACT,
        )
        report = await runner.sync(spec, mode="full")
    assert report.state == "completed", report.reason
    return engine


def _key_records(engine: SinkBackedEngine) -> list[Any]:
    return [
        record
        for request in engine.requests
        for record in request.records
        if record.record_id == KEY_ID
    ]


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.21")
async def test_two_connectors_land_one_shared_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())
    anchor = await _sync("ticket-mcp", "read_tickets", "tickets.json", ANCHOR_SPEC)
    reference = await _sync("chat-mcp", "read_rooms", "chat_rooms.json", REFERENCE_SPEC)
    (anchor_key,) = _key_records(anchor)
    (reference_key,) = _key_records(reference)
    assert anchor_key.record_id == reference_key.record_id == KEY_ID
    assert (
        anchor_key.payload
        == reference_key.payload
        == {
            "contract": "ticket-link",
            "key": "ticket:INC0012345",
        }
    )
    # The anchor reaches the key through hasLinkKey, the reference through its own relation.
    anchor_edges = {
        (
            r.source.record_id,
            r.relation_reference.rsplit("/", 1)[-1],
            r.target.record_id,
        )
        for request in anchor.requests
        for r in request.relationships
    }
    reference_edges = {
        (
            r.source.record_id,
            r.relation_reference.rsplit("/", 1)[-1],
            r.target.record_id,
        )
        for request in reference.requests
        for r in request.relationships
    }
    assert ("t-1", "hasLinkKey", KEY_ID) in anchor_edges
    assert (
        "t-2",
        "hasLinkKey",
        "linkkey:ticket-link:ticket:INC0099999",
    ) in anchor_edges
    assert reference_edges == {("room-9", "timelineOf", KEY_ID)}
    # A record with no key declared mints no node and no edge.
    assert all(src != "t-3" for src, _, _ in anchor_edges)
    assert all(src != "room-10" for src, _, _ in reference_edges)


class _CountingNormalizer:
    """A key normalizer that counts its calls: the unit of emission cost."""

    def __init__(self) -> None:
        self.calls = 0
        self._inner = ticket_contract().normalizer

    def __call__(self, raw: str) -> str:
        self.calls += 1
        return self._inner(raw)


async def _emit(records: list[dict[str, Any]], counter: _CountingNormalizer) -> Any:
    """One full sync of ``records`` through the real runner; the change set submitted."""
    batches: list[Any] = []

    class _Ingest:
        async def submit(self, binding: Any, changes: Any) -> Any:
            batches.append(changes)
            return type("Receipt", (), {"batch_digest": f"d{len(batches)}"})()

    class _Session:
        async def tool_is_read_only(self, name: str) -> bool:
            return True

        async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
            return {"data": records}

    runner = SourceSyncRunner(
        connector="ticket-mcp",
        server="ticket-mcp",
        session=_Session(),
        ingest=_Ingest(),
        checkpoints=_Checkpoints(),
        contract=CONTRACT,
    )
    report = await runner.sync(ANCHOR_SPEC, mode="full")
    assert report.state == "completed", report.reason
    return batches


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.21")
async def test_emission_cost_is_bounded_per_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Operations, not wall-clock: each reference costs a fixed number of steps."""
    counter = _CountingNormalizer()
    install(monkeypatch, ticket_contract(normalizer=counter))
    lookups: list[str] = []
    real_get = contracts_module.get_contract

    def counting_get(name: str) -> Any:
        lookups.append(name)
        return real_get(name)

    monkeypatch.setattr("scion_sdk.ingest._sync_records.get_contract", counting_get)

    def records(count: int, distinct_keys: int) -> list[dict[str, Any]]:
        return [
            {
                "id": f"t-{i}",
                "number": f"INC{i % distinct_keys:07d}",
                "updated": f"{i:08d}",
            }
            for i in range(count)
        ]

    measured: dict[int, tuple[int, int, int, int]] = {}
    for count in (50, 100, 200):
        counter.calls = 0
        lookups.clear()
        (changes,) = await _emit(records(count, distinct_keys=10), counter)
        key_nodes = [e for e in changes.entities if e.node_type == "LinkKey"]
        links = [r for r in changes.relationships if r.relationship == "hasLinkKey"]
        measured[count] = (counter.calls, len(lookups), len(key_nodes), len(links))
    for count, (normalized, looked_up, nodes, links) in measured.items():
        assert normalized == count  # one normalizer call per reference
        assert looked_up == count  # one registry lookup per reference
        assert links == count  # one relationship per record
        assert nodes == 10  # key nodes are deduplicated by id: bounded by distinct keys
