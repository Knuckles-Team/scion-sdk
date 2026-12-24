"""Build a connector's pack, import it into the real engine and wait for it."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import live_engine
from medulla import MedullaClient
from medulla.client import SyncMedullaClient
from medulla.connector_pack import ConnectorPackClient
from medulla.generated.connector_pack import McpCatalogSnapshotBinding
from medulla.generated.models import AgentLibraryMutationContext

from scion_sdk.artifacts.pack import build_connector_content_pack
from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.sinks.medulla import MedullaSink

IMPORTER = "service:pack-admin"


def _context(principal: str) -> dict[str, object]:
    return live_engine._context(["test"], ["*"]) | {
        "principal": principal,
        "agent_id": principal,
    }


def _mutation(key: str) -> dict[str, Any]:
    return {
        "request_id": 1,
        "principal": "x",
        "caller_principal": "x",
        "attempt_nonce": "00" * 32,
        "tenant_id": live_engine.TENANT,
        "actor_scope": "x",
        "purpose_id": "x",
        "policy_revision": "x",
        "policy_digest": "sha256:" + "00" * 32,
        "policy_decision_id": "x",
        "idempotency_key": key,
        "created_at_ms": 1,
    }


def enroll() -> None:
    system = SyncMedullaClient.connect(
        socket_path=str(live_engine._LIVE["socket"]),
        auth_secret=live_engine._SECRET,
        verified_context=live_engine._context(["test"], ["*"]),
    )
    try:
        system.rbac.add_role("pack-import")
        for action in ("Read", "Write", "Admin"):
            system.rbac.add_grant("pack-import", "All", action, "Allow")
        system.consensus.register_identity(
            IMPORTER,
            "Agent",
            [],
            ["pack-admin", "pack-import"],
            signer_id=live_engine.PRINCIPAL,
            signer_key=live_engine._SIGNER_KEY,
        )
    finally:
        system.close()


async def importer_client() -> MedullaClient:
    return await MedullaClient.connect(
        socket_path=str(live_engine._LIVE["socket"]),
        auth_secret=live_engine._SECRET,
        graph_name=live_engine.GRAPH,
        verified_context=_context(IMPORTER),
    )


async def import_pack(
    client: MedullaClient,
    content: ConnectorContent,
    declaration: Any = None,
) -> None:
    """Build the connector's pack, import it and wait until it is applied."""
    await import_captured(
        client, await build_connector_content_pack(content, declaration)
    )


async def import_captured(
    client: MedullaClient, pack: CapturedConnectorPack, projection: str = "applied"
) -> None:
    """Import a pack that is already built and wait for the state of its ontology."""
    connector = pack.connector
    key = f"live:{uuid.uuid4().hex}"
    bind = {"context": _mutation(key), "connector": connector, "importer": IMPORTER}
    await client._send(
        "ConnectorPack",
        {"op": {"op": "bind", "request": bind}},
        None,
        idempotency_key=key,
    )

    async def authority(_: str) -> tuple[Any, Any]:
        catalog = McpCatalogSnapshotBinding(
            configuration_revision=1,
            catalog_generation=1,
            snapshot_digest="01" * 32,
            child_connection_generation=1,
            authorization_scope_digest="02" * 32,
        )
        return catalog, AgentLibraryMutationContext(**_mutation(key + ":import"))

    result = await MedullaSink(client, authority).import_pack(pack)
    packs = ConnectorPackClient(client)
    for _ in range(100):
        status = await packs.status(tenant_id=live_engine.TENANT, connector=connector)
        if status.projection.projection != "pending":
            break
        await asyncio.sleep(0.2)
    assert status.projection.projection == projection, (result, status)
