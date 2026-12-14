"""Serve the recorded pair of one shipped link contract through the real sync path (SCION-SOURCE-INGEST-R926.5 to .20)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from ingest_fakes import CONTRACT, SinkBackedEngine

from scion_sdk.ingest.service import KnowledgeIngest
from scion_sdk.ingest.source_sync import SourceSyncRunner
from scion_sdk.links import LinkContractError, get_contract, normalize_key
from scion_sdk.manifest.sources import IngestSourceSpec
from tests.links.link_support import source
from tests.test_source_sync import _Checkpoints

FIXTURES = Path(__file__).parent / "fixtures"
#: The tenant key reference the identity contract needs, served from the environment.
KEY_ENV = "LINK_PAIR_TEST_KEY"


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


def _spec(side: Mapping[str, Any], contract: str) -> IngestSourceSpec:
    return IngestSourceSpec.model_validate(
        source(
            side["record_type"],
            [
                {
                    "relationship": side["relationship"],
                    "target_field": side["field"],
                    "contract": contract,
                    "role": side["role"],
                    **(
                        {"key_namespace": side["key_namespace"]}
                        if "key_namespace" in side
                        else {}
                    ),
                }
            ],
            tools=(side["tool"],),
            cursor_field="updated",
        )
    )


async def _sync(side: Mapping[str, Any], contract: str) -> SinkBackedEngine:
    served = {"data": side["records"]}
    mcp = FastMCP(side["connector"])

    @mcp.tool(name=side["tool"], annotations={"readOnlyHint": True})
    def read() -> dict[str, Any]:
        """Serve the recorded records."""
        return served

    engine = SinkBackedEngine()
    async with Client(mcp) as client:
        runner = SourceSyncRunner(
            connector=side["connector"],
            server=side["connector"],
            session=_ClientSession(client),
            ingest=KnowledgeIngest(engine),
            checkpoints=_Checkpoints(),
            contract=CONTRACT,
        )
        report = await runner.sync(_spec(side, contract), mode="full")
    assert report.state == "completed", report.reason
    return engine


def _key_nodes(engine: SinkBackedEngine) -> dict[str, dict[str, Any]]:
    return {
        record.record_id: dict(record.payload)
        for request in engine.requests
        for record in request.records
        if record.record_id.startswith("linkkey:")
    }


async def assert_pair_mints_one_key(stem: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both recorded sides reach the same ``linkkey:`` node; a malformed key refuses."""
    recorded = json.loads((FIXTURES / f"{stem}.json").read_text(encoding="utf-8"))
    name = recorded["contract"]
    monkeypatch.setenv("LINK_FORGE_HOSTS", "github.com")
    monkeypatch.setenv(KEY_ENV, "pair-test-tenant-key-0123456789abcdef")
    monkeypatch.setenv("PERSISTENCE_IDENTITY_HMAC_KEY_REF", f"env://{KEY_ENV}")
    from scion_sdk import privacy_reference

    privacy_reference._reference_key.cache_clear()
    try:
        reached = [_key_nodes(await _sync(s, name)) for s in recorded["sides"]]
    finally:
        privacy_reference._reference_key.cache_clear()
    first, second = reached
    assert len(first) == 1 and set(first) == set(second)
    (node_id,) = first
    assert first == second
    key = first[node_id]["key"]
    assert node_id == f"linkkey:{name}:{key}"
    assert fnmatchcase(key, recorded["key"]), (key, recorded["key"])
    with pytest.raises(LinkContractError) as refusal:
        normalize_key(get_contract(name), recorded["malformed"])
    assert refusal.value.code == "LINK_KEY_INVALID"
