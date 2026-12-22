"""Ingest from the public entry point to a stored record, on the real engine."""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from typing import Any

import msgpack
import pytest
from live_engine import (  # noqa: F401
    _LIVE,
    _SECRET,
    _SIGNER_KEY,
    GRAPH,
    PRINCIPAL,
    TENANT,
    _context,
    live_ingest,
    scoped_client,
)
from medulla import MedullaClient
from medulla.client import SyncMedullaClient
from medulla.connector_pack import (
    ConnectorPackArchiveBuilder,
    ConnectorPackClient,
    ConnectorPackEntryContent,
    PackEntryKind,
    connector_pack_import_key,
)
from medulla.generated.connector_pack import McpCatalogSnapshotBinding, PackProducer

from scion_sdk.artifacts.pack import _entry_content
from scion_sdk.artifacts.tools import _tool_entry
from scion_sdk.contracts import ServerIdentity
from scion_sdk.ingest import ChangeSet, ContractSource, Entity
from scion_sdk.ingest.errors import ContractNotAcceptedError
from scion_sdk.ingest.transport import MedullaIngestTransport

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R978")

CONNECTOR = "live-mcp"
ADMIN = "service:pack-admin"
MAPPINGS = {"Ticket": {"ontology_class": "Ticket", "fields": {"title": "title"}}}


def _archive(version: str, extra: tuple[Any, ...] = ()) -> Any:
    server = ConnectorPackEntryContent(
        kind=PackEntryKind.MCP_SERVER,
        uri=f"mcp-server://{CONNECTOR}",
        name=CONNECTOR,
        media_type="application/json",
        body=json.dumps({"name": CONNECTOR, "version": version}).encode(),
    )
    resources = ConnectorPackEntryContent(
        kind=PackEntryKind.RESOURCE,
        uri="connector://resources",
        name="resources",
        media_type="application/json",
        body=json.dumps({"connector": CONNECTOR, "schema_mappings": MAPPINGS}).encode(),
        output_schema=b'{"type":"object"}',
    )
    return ConnectorPackArchiveBuilder.build(server, (resources, *extra))


def _shell(key: str) -> dict[str, Any]:
    zero = "sha256:" + "00" * 32
    return {
        "request_id": 1,
        "principal": "x",
        "caller_principal": "x",
        "attempt_nonce": "00" * 32,
        "tenant_id": TENANT,
        "actor_scope": "x",
        "purpose_id": "x",
        "policy_revision": "x",
        "policy_digest": zero,
        "policy_decision_id": "x",
        "idempotency_key": key,
        "created_at_ms": 1,
    }


def _provision() -> None:
    system = SyncMedullaClient.connect(
        socket_path=str(_LIVE["socket"]),
        auth_secret=_SECRET,
        verified_context=_context(["test"], ["*"]),
    )
    try:
        system.rbac.add_role("pack-import")
        system.rbac.add_grant("pack-import", "All", "Admin", "Allow")
        system.consensus.register_identity(
            ADMIN,
            "Agent",
            [],
            ["pack-admin", "pack-import"],
            signer_id=PRINCIPAL,
            signer_key=_SIGNER_KEY,
        )
    finally:
        system.close()


async def _accept_pack(version: str, extra: tuple[Any, ...] = ()) -> None:
    """Bind the connector and import its pack, as an operator does."""
    context = _context(["test"], ["*"]) | {"principal": ADMIN, "agent_id": ADMIN}
    importer = await MedullaClient.connect(
        socket_path=str(_LIVE["socket"]),
        auth_secret=_SECRET,
        graph_name=GRAPH,
        verified_context=context,
    )
    try:
        key = f"live:{CONNECTOR}:bind"
        bind = {"context": _shell(key), "connector": CONNECTOR, "importer": ADMIN}
        await importer._send(
            "ConnectorPack",
            {"op": {"op": "bind", "request": bind}},
            None,
            idempotency_key=key,
        )
        archive = _archive(version, extra)
        blob = await ConnectorPackClient(importer).upload_archive(
            archive, operation_key=f"live:{uuid.uuid4().hex}"
        )
        index = archive.index(
            connector=CONNECTOR,
            blob_digest=blob,
            server_package_version=version,
            producer=PackProducer(name="live", version="1"),
            catalog=McpCatalogSnapshotBinding(
                configuration_revision=1,
                catalog_generation=1,
                snapshot_digest=(b"\x01" * 32).hex(),
                child_connection_generation=1,
                authorization_scope_digest=(b"\x02" * 32).hex(),
            ),
        )
        key = connector_pack_import_key(CONNECTOR, index.pack_digest, None)
        request = importer._build_send_request(
            "ConnectorPack",
            {
                "op": {
                    "op": "import",
                    "request": {
                        "context": _shell(key),
                        "index": index.model_dump(mode="json"),
                        "expected_head": None,
                        "allow_mass_withdrawal": False,
                    },
                }
            },
            req_id=importer._next_id(),
            target_graph=GRAPH,
            idempotency_key=key,
        )
        reply = await importer._roundtrip(
            msgpack.packb(request, use_bin_type=True),
            req_id=request["id"],
            method="ConnectorPack",
        )
        assert not reply.get("error"), reply["error"]
        print("ENGINE import", str(reply)[:1500])
        print(
            "ENGINE head",
            await ConnectorPackClient(importer).status(
                tenant_id=TENANT, connector=CONNECTOR
            ),
        )
    finally:
        await importer.close()


async def _stored(service: Any) -> str:
    client = await MedullaClient.connect(
        socket_path=str(_LIVE["socket"]),
        auth_secret=_SECRET,
        graph_name=GRAPH,
        verified_context=_context(["test"], ["*"]),
    )
    try:
        return str(await client.query.cypher_read("MATCH (n) RETURN n LIMIT 1000"))
    finally:
        await client.close()


def _change(number: str, node_type: str = "Ticket", **properties: str) -> ChangeSet:
    record = Entity(id=f"live:{number}", node_type=node_type, properties=properties)
    return ChangeSet(entities=(record,))


async def _checked_by(scopes: list[str]) -> Any:
    client = await scoped_client(scopes)
    try:
        transport = MedullaIngestTransport(client, tenant_id=TENANT)
        return await transport.accepted_contract(CONNECTOR)
    finally:
        await client.close()


def test_a_record_is_stored_under_the_accepted_pack_and_no_other(live_ingest):  # noqa: F811
    _provision()
    binding = ContractSource().bind(CONNECTOR, "tickets", connector_version="2")
    strict = ContractSource().bind(
        CONNECTOR, "tickets", connector_version="2", strict_schema=True
    )

    async def refused(bound: Any, change: ChangeSet, message: str) -> None:
        with pytest.raises(ContractNotAcceptedError, match=message):
            await live_ingest.submit(bound, change)

    async def exercise() -> None:
        await refused(
            binding,
            _change("0", title="lost-early"),
            r"the engine has none \(UNKNOWN_MAPPING_REFERENCE\)",
        )
        await _accept_pack("2")
        await refused(
            binding,
            _change("3", "Comment", title="lost-two"),
            r"no mapping for a record type .*\(UNKNOWN_MAPPING_REFERENCE\)",
        )
        await refused(
            strict,
            _change("2", title="lost-strict", colour="lost-red"),
            r"does not map the field colour \(SOURCE_SCHEMA_FIELD_UNKNOWN\)",
        )
        # Without strict_schema the engine stores the record and leaves the field out.
        receipt = await live_ingest.submit(
            binding, _change("4", title="kept-four", colour="lost-red")
        )
        assert receipt.mappings
        stored = await _stored(live_ingest)
        assert "kept-four" in stored and "lost-" not in stored
        plain = await _checked_by(["source:ingest", "blob:write"])
        assert "agent:pack-read" in plain.not_checked
        assert (await _checked_by(["agent:pack-read"])).version == "2"

    asyncio.run_coroutine_threadsafe(exercise(), live_ingest._loop).result(90)


#: A tool as the SDK derives it, with the two facts the door reads from the pack.
_DISPATCH_TOOL = SimpleNamespace(
    name="run",
    description="Run a command.",
    inputSchema={"type": "object", "properties": {"command": {"type": "string"}}},
    outputSchema=None,
    annotations=None,
    meta={"scion/consequences": ["money"], "scion/effect_by_call": True},
)


async def _stored_body(name: str) -> dict[str, Any]:
    client = await scoped_client(["agent:component-read"])
    try:
        content = await ConnectorPackClient(client).content(
            tenant_id=TENANT, component_id=f"mcp:{CONNECTOR}/tool/{name}"
        )
    finally:
        await client.close()
    body = content.body
    return json.loads(body if isinstance(body, str | bytes) else bytes(body))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
def test_the_engine_returns_the_two_dispatch_facts_of_a_tool(live_ingest):  # noqa: F811
    server = ServerIdentity(name=CONNECTOR, version="1.0.0")
    entry = _entry_content(_tool_entry(_DISPATCH_TOOL, server))
    _provision()
    asyncio.run(_accept_pack("1.0.0", (entry,)))
    body = asyncio.run(_stored_body("run"))
    print("ENGINE tool body", body)
    assert body["effect_by_call"] is True and body["consequences"] == ["money"]
