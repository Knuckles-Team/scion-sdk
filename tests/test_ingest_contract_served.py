"""Ingest runs only under an accepted contract, end to end on the fake engine (R017)."""

from __future__ import annotations

import pytest
from ingest_fakes import SinkBackedEngine

from scion_sdk.ingest import (
    AcceptedContract,
    ChangeSet,
    ContractNotAcceptedError,
    Entity,
    IngestBinding,
    KnowledgeIngest,
    NestedMapping,
)


class _Engine(SinkBackedEngine):
    async def store_blob(self, data: bytes) -> str:
        return "0" * 64


def _binding(version: str) -> IngestBinding:
    return IngestBinding(
        connector="demo-mcp",
        stream="demo",
        contract_iri="contract:demo-mcp",
        contract_revision="3",
        connector_version=version,
        cursor_policy_iri="policy:demo-cursor",
        nested={"Item.owner": NestedMapping("Person", "ownedBy")},
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R017")
@pytest.mark.spec("SCION-SOURCE-INGEST-R017.6")
async def test_ingest_requires_accepted_contract() -> None:
    engine = _Engine(
        AcceptedContract("2", "3"), ("source:ingest", "blob:write", "agent:pack-read")
    )
    changes = ChangeSet(
        entities=(Entity("i:1", "Item", {"name": "x", "owner": {"name": "ann"}}),)
    )
    await KnowledgeIngest(engine).submit(_binding("2"), changes)
    (request,) = engine.requests
    assert {r.record_id for r in request.records} == {"i:1", "i:1/owner"}
    assert [r.relation_reference for r in request.relationships] == [
        "connector:demo-mcp#relations/Item/ownedBy"
    ]
    status = await engine.source_status("demo-mcp", "demo")
    held = status.accepted_checkpoint
    # A connector version the engine has no pack of is refused; the checkpoint holds.
    with pytest.raises(ContractNotAcceptedError, match="contract_not_accepted"):
        await KnowledgeIngest(engine).submit(_binding("3"), changes)
    assert len(engine.requests) == 1
    assert (await engine.source_status("demo-mcp", "demo")).accepted_checkpoint == held
