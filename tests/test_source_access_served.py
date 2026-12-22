"""The access list of a source, applied by the real engine to what readers see."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from live_engine import (
    _LIVE,
    _SECRET,
    _SIGNER_KEY,
    GRAPH,
    PRINCIPAL,
    TENANT,
    _context,
    live_ingest,  # noqa: F401 - pytest fixture
)
from medulla import MedullaClient
from medulla.client import SyncMedullaClient
from test_ingest_accepted_pack_live import CONNECTOR, _accept_pack, _provision

from scion_sdk.adapters.document_sources import (
    FilesystemDocumentSource,
    ingest_documents,
)
from scion_sdk.contracts import ExternalAccess
from scion_sdk.ingest import ContractSource
from scion_sdk.ingest.engine import INGEST_SCOPES
from scion_sdk.ingest.model import ChangeSet, Entity
from scion_sdk.ingest.readers import READERS_SETTING
from scion_sdk.ingest.service import KnowledgeIngest
from scion_sdk.ingest.transport import MedullaIngestTransport

WRITER = "usr:source-writer"
MEMBER = "usr:source-member"
OUTSIDER = "usr:source-outsider"
#: File name per access setting, the closed one first: it opens an empty graph.
SOURCES: dict[str, ExternalAccess] = {
    "closed-note.md": ExternalAccess.quarantined(),
    "listed-note.md": ExternalAccess(read_roles=["source-member"]),
}


def _register() -> None:
    """Three ordinary agents, each with one role that may read and write the graph."""
    system = SyncMedullaClient.connect(
        socket_path=str(_LIVE["socket"]),
        auth_secret=_SECRET,
        verified_context=_context(["test"], ["*"]),
    )
    try:
        for agent in (WRITER, MEMBER, OUTSIDER):
            role = agent.removeprefix("usr:")
            system.rbac.add_role(role)
            for action in ("Read", "Write"):
                system.rbac.add_grant(role, {"Graph": GRAPH}, action)
            system.consensus.register_identity(
                agent,
                "Agent",
                [],
                [role],
                signer_id=PRINCIPAL,
                signer_key=_SIGNER_KEY,
            )
    finally:
        system.close()


async def _as(agent: str, scopes: list[str]) -> Any:
    role = agent.removeprefix("usr:")
    context = _context([role], scopes) | {"principal": agent, "agent_id": agent}
    return await MedullaClient.connect(
        socket_path=str(_LIVE["socket"]),
        auth_secret=_SECRET,
        graph_name=GRAPH,
        verified_context=context,
    )


async def _seen_by(agent: str) -> set[str]:
    rows = await _rows(agent)
    return {name for name in SOURCES if name in rows}


async def _rows(agent: str) -> str:
    client = await _as(agent, ["kg:read"])
    try:
        rows = str(await client.query.cypher_read("MATCH (n) RETURN n LIMIT 1000"))
    finally:
        await client.close()
    return rows


async def _send_each(root: Path) -> None:
    client = await _as(WRITER, [*INGEST_SCOPES, "agent:pack-read", "kg:read"])
    try:
        service = KnowledgeIngest(MedullaIngestTransport(client, tenant_id=TENANT))
        for name, access in SOURCES.items():
            folder = root / name.partition("-")[0]
            folder.mkdir()
            (folder / name).write_text(f"content of {name}\n")
            binding = ContractSource().bind(
                CONNECTOR,
                folder.name,
                connector_version="2",
                document_type="Ticket",
            )
            source = FilesystemDocumentSource(folder, access=access)
            report = await ingest_documents(service, binding, source)
            assert (report.documents, report.documents_failed) == (1, 0)
    finally:
        await client.close()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.15")
def test_the_engine_shows_a_record_only_to_the_listed_readers(
    live_ingest: KnowledgeIngest,  # noqa: F811 - pytest fixture
    tmp_path: Path,
) -> None:
    async def exercise() -> tuple[set[str], set[str]]:
        await _accept_pack("2")
        await _send_each(tmp_path)
        return await _seen_by(MEMBER), await _seen_by(OUTSIDER)

    _provision()
    _register()
    member, outsider = asyncio.run(exercise())

    assert member == {"listed-note.md"}
    assert outsider == set()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
def test_a_person_named_as_reader_sees_a_record_and_another_does_not(
    live_ingest: KnowledgeIngest,  # noqa: F811 - pytest fixture
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(READERS_SETTING, MEMBER)

    async def exercise() -> tuple[bool, bool]:
        await _accept_pack("2")
        client = await _as(WRITER, [*INGEST_SCOPES, "agent:pack-read", "kg:read"])
        try:
            service = KnowledgeIngest(MedullaIngestTransport(client, tenant_id=TENANT))
            binding = ContractSource().bind(CONNECTOR, "plain", connector_version="2")
            record = Entity("live:plain", "Ticket", {"title": "plain-ticket"})
            await service.submit(binding, ChangeSet(entities=(record,)))
        finally:
            await client.close()
        return (
            "plain-ticket" in await _rows(MEMBER),
            "plain-ticket" in await _rows(OUTSIDER),
        )

    _provision()
    _register()
    assert asyncio.run(exercise()) == (True, False)
