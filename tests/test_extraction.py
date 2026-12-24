"""The mcp_tool adapter, the MCP transport, and the source adapter conformance kit."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fixture_server import CONNECTOR, ITEMS, build_reader_server
from medulla.generated.source_ingestion import SourceCheckpoint

from scion_sdk.adapters.mcp_tool import McpToolSourceAdapter
from scion_sdk.adapters.mcp_tool_paging import (
    checkpoint_after_page,
    dig_path,
    next_position,
    page_params,
    set_path,
    tool_arguments,
)
from scion_sdk.adapters.mcp_tool_records import (
    raw_records,
    raw_relationships,
    source_record,
)
from scion_sdk.contracts import CapabilityDescriptor
from scion_sdk.manifest.presets import ToolPreset
from scion_sdk.ports.errors import (
    MalformedSourceDataError,
    SourceContractError,
)
from scion_sdk.ports.session import McpSession, TransportEndpoint
from scion_sdk.ports.source_adapter import SourceAdapter
from scion_sdk.ports.transport import Transport
from scion_sdk.testing.results import (
    ConformanceFailure,
    ConformanceResult,
    SessionFactory,
    assert_conformant,
)
from scion_sdk.testing.source_adapters import (
    Sweep,
    check_capability_descriptor,
    check_checkpoint_resume,
    check_idempotent_rerun,
    check_malformed_input_rejection,
    check_pagination,
    check_provenance_completeness,
    run_source_adapter_suite,
    sweep,
)
from scion_sdk.transports.mcp import McpTransport, client_target
from scion_sdk.transports.mcp_session import (
    McpClientSession,
    McpTransportError,
    decode_tool_result,
)


async def test_mcp_tool_adapter_passes_the_conformance_kit(
    adapter: McpToolSourceAdapter,
    sessions: SessionFactory,
    malformed_sessions: SessionFactory,
) -> None:
    assert isinstance(adapter, SourceAdapter)
    results = await run_source_adapter_suite(adapter, sessions, malformed_sessions)
    assert_conformant(results)
    assert [result.check for result in results] == [
        "capability-descriptor",
        "pagination",
        "checkpoint-resume",
        "idempotent-rerun",
        "malformed-input-rejection",
        "provenance-completeness",
    ]


async def test_sweep_extracts_every_item_in_order(
    adapter: McpToolSourceAdapter, sessions: SessionFactory
) -> None:
    async with sessions() as session:
        result: Sweep = await sweep(adapter, session)
    assert [record.record_id for record in result.records] == [
        item["id"] for item in ITEMS
    ]
    assert result.pages == 3 and result.exhausted
    assert (
        result.checkpoint is not None
        and result.checkpoint.watermark == ITEMS[-1]["published"]
    )


async def test_incremental_extraction_uses_the_watermark(
    adapter: McpToolSourceAdapter, sessions: SessionFactory
) -> None:
    checkpoint = SourceCheckpoint(
        stream="demo", position={}, watermark=ITEMS[2]["published"]
    )
    async with sessions() as session:
        result = await sweep(adapter, session, checkpoint=checkpoint)
    assert [record.record_id for record in result.records] == ["item-4", "item-5"]


async def test_reconcile_diffs_known_ids(
    adapter: McpToolSourceAdapter, sessions: SessionFactory
) -> None:
    async with sessions() as session:
        await adapter.discover(session)
        report = await adapter.reconcile(session, frozenset({"item-1", "gone"}))
    assert report.missing_from_source == ("gone",)
    assert report.unknown_to_sink == ("item-2", "item-3", "item-4", "item-5")


async def test_adapter_fails_closed(
    adapter: McpToolSourceAdapter, sessions: SessionFactory
) -> None:
    async with sessions() as session:
        with pytest.raises(SourceContractError):
            await adapter.extract(session, None)
        drifted = McpToolSourceAdapter(
            adapter._preset,
            connector=CONNECTOR,
            tool_schema_sha256="0" * 64,
            mapping_reference="connector:demo-agent#mappings/Document",
        )
        with pytest.raises(SourceContractError):
            await drifted.discover(session)
        await adapter.discover(session)
        with pytest.raises(SourceContractError):
            await adapter.extract(
                session, SourceCheckpoint(stream="other", position={})
            )
    with pytest.raises(ValueError):
        McpToolSourceAdapter(
            adapter._preset,
            connector="",
            mapping_reference="connector:demo-agent#mappings/Document",
        )


def test_paging_helpers() -> None:
    target: dict[str, object] = {"a": "not-a-dict"}
    set_path(target, "a.b", 1)
    assert (
        target == {"a": {"b": 1}}
        and dig_path({"x": [{"y": 2}]}, "x.0.y") == 2
        and dig_path({}, "x.y") is None
    )
    paged = ToolPreset(
        name="p",
        server="s",
        tool="t",
        pagination="offset",
        page_param="offset",
        page_size=2,
        page_size_param="limit",
        page_kind="offset",
        params_style="args",
    )
    assert page_params(paged, {"offset": 6}, None) == {"offset": 6, "limit": 2}
    assert page_params(paged, {"offset": 6}, None, mode="full") == {
        "mode": "full",
        "offset": 6,
        "limit": 2,
    }
    assert tool_arguments(paged, {"offset": 6}) == {"offset": 6}
    assert next_position(paged, {}, result={}, raw=[{}, {}]) == {"offset": 2}
    assert next_position(paged, {}, result={}, raw=[{}]) is None
    keyset = ToolPreset(
        name="k",
        server="s",
        tool="t",
        pagination="cursor",
        cursor_param="after",
        cursor_record_field="id",
        more_path="truncated",
    )
    assert next_position(keyset, {}, result={"truncated": True}, raw=[{"id": 9}]) == {
        "cursor": 9
    }
    assert (
        next_position(keyset, {}, result={"truncated": False}, raw=[{"id": 9}]) is None
    )
    checkpoint = checkpoint_after_page(
        SourceCheckpoint(stream="k", position={}, watermark="b"), (), None
    )
    assert checkpoint.watermark == "b" and checkpoint.position == {}


def test_preset_types_the_complete_source_lifecycle_contract() -> None:
    preset = ToolPreset.from_mapping(
        "typed-metadata",
        {
            "server": "metadata-mcp",
            "tool": "metadata_snapshot",
            "params": {"mode": "delta"},
            "record_mode": "typed_entities",
            "node_type_field": "node_type",
            "records_path": "entities",
            "checkpoint_path": "checkpoint",
            "updated_since_param": "checkpoint",
            "reconcile_path": "reconcile.live_ids",
            "authoritative_path": "reconcile.authoritative",
            "relationships_path": "relationships",
            "strict_schema": True,
            "content_fields": [],
            "metadata_fields": ["id", "node_type", "updated_at"],
        },
    )
    assert preset.record_mode == "typed_entities"
    assert preset.node_type_field == "node_type"
    assert preset.content_hash_path == "content_hash"
    assert preset.metadata_fields == ("id", "node_type", "updated_at")
    assert not {
        "record_mode",
        "node_type_field",
        "checkpoint_path",
        "relationships_path",
        "reconcile_path",
        "authoritative_path",
        "strict_schema",
    }.intersection(preset.mapping_hints)


@pytest.mark.parametrize(
    ("update", "message"),
    (
        ({"node_type_field": "type"}, "only to typed_entities"),
        ({"record_mode": "typed_entities"}, "needs node_type_field"),
        ({"relationships_path": "edges"}, "requires typed_entities"),
        ({"strict_schema": True}, "needs metadata_fields"),
        ({"checkpoint_path": "checkpoint"}, "requires updated_since_param"),
    ),
)
def test_preset_rejects_partial_lifecycle_contracts(
    update: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        ToolPreset(name="metadata", server="s", tool="t", **update)


def test_record_helpers() -> None:
    mapping = ToolPreset(
        name="m", server="s", tool="t", records_path="data", records_is_mapping=True
    )
    assert raw_records(mapping, {"data": {"k1": {"id": 1}}}) == [
        {"source_key": "k1", "id": 1}
    ]
    with pytest.raises(MalformedSourceDataError):
        raw_records(mapping, {"data": {"k1": 3}})
    listing = ToolPreset(name="l", server="s", tool="t")
    with pytest.raises(MalformedSourceDataError):
        raw_records(listing, [1, 2])
    with pytest.raises(MalformedSourceDataError):
        source_record(
            listing,
            {"title": "no id"},
            connector="c",
            schema_sha256="a" * 64,
            mapping_reference="connector:c#mappings/Document",
        )
    with pytest.raises(MalformedSourceDataError):
        source_record(
            listing,
            {"id": 1, "blob": object()},
            connector="c",
            schema_sha256="a" * 64,
            mapping_reference="connector:c#mappings/Document",
        )
    strict = ToolPreset(
        name="typed",
        server="s",
        tool="t",
        record_mode="typed_entities",
        node_type_field="node_type",
        strict_schema=True,
        metadata_fields=("id", "node_type"),
    )
    with pytest.raises(MalformedSourceDataError, match="outside its strict schema"):
        source_record(
            strict,
            {"id": "1", "node_type": "Document", "secret": "drop-me"},
            connector="c",
            schema_sha256="a" * 64,
            mapping_reference="connector:c#mappings/Document",
        )
    with pytest.raises(MalformedSourceDataError, match="no usable node type"):
        source_record(
            strict,
            {"id": "1", "node_type": ""},
            connector="c",
            schema_sha256="a" * 64,
            mapping_reference="connector:c#mappings/Document",
        )


def test_relationship_helpers_preserve_and_validate_top_level_edges() -> None:
    preset = ToolPreset(
        name="typed",
        server="s",
        tool="t",
        record_mode="typed_entities",
        node_type_field="node_type",
        relationships_path="relationships",
    )
    edge = {
        "source": "item:1",
        "relationship": "belongsTo",
        "target": "collection:2",
        "confidence": 1,
    }
    assert raw_relationships(preset, {"relationships": [edge]}) == [edge]
    with pytest.raises(MalformedSourceDataError, match="no usable target"):
        raw_relationships(
            preset,
            {"relationships": [{"source": "item:1", "relationship": "belongsTo"}]},
        )
    with pytest.raises(MalformedSourceDataError, match="relationships_path"):
        raw_relationships(preset, {"relationships": {}})


async def test_transport_and_session() -> None:
    transport = McpTransport()
    assert isinstance(transport, Transport)
    assert (
        client_target(TransportEndpoint(url="https://mcp.example.invalid/mcp")).url
        == "https://mcp.example.invalid/mcp"
    )
    stdio = client_target(
        TransportEndpoint(command="demo-mcp", args=("--x",), env={"A": "1"})
    )
    assert stdio == {
        "mcpServers": {
            "connector": {"command": "demo-mcp", "args": ["--x"], "env": {"A": "1"}}
        }
    }
    for bad in ({}, {"url": "u", "command": "c"}, {"url": "u", "timeout_seconds": 0}):
        with pytest.raises(ValueError):
            TransportEndpoint(**bad)
    async with transport.session(
        TransportEndpoint(in_process=build_reader_server())
    ) as session:
        assert isinstance(session, McpClientSession) and isinstance(session, McpSession)
        positional = McpClientSession(
            session.client, feed=session.feed, tasks=session.tasks
        )
        keyword = McpClientSession(
            client=session.client, feed=session.feed, tasks=session.tasks
        )
        assert positional.client is keyword.client is session.client
        assert positional.feed is keyword.feed is session.feed
        assert positional.tasks is keyword.tasks is session.tasks
        assert positional != keyword
        assert repr(session).startswith("<")
        identity = await session.server_identity()
        assert (identity.name, identity.version) == ("demo-mcp", "1.4.0")
        assert "demo_agent" in [prompt.name for prompt in await session.list_prompts()]
        prompt = await session.get_prompt("demo_agent", {})
        assert prompt.messages[0].role == "user"
        assert prompt.messages[0].content.type == "text"
        assert (
            await session.read_resource("ontology://demo-agent/demo.ttl")
        ).startswith("@prefix")
        with pytest.raises(McpTransportError):
            await session.call_tool("missing_tool", {})
        with pytest.raises(McpTransportError, match="MCP prompts/get failed"):
            await session.get_prompt("missing_prompt", {})
    assert (
        decode_tool_result(SimpleNamespace(content=[SimpleNamespace(text="plain")]))
        == "plain"
    )
    assert decode_tool_result(
        SimpleNamespace(content=[], structured_content={"a": 1})
    ) == {"a": 1}


class _FakeAdapter:
    kind = "fake"

    def describe(self) -> CapabilityDescriptor:
        return CapabilityDescriptor(kind="other")


async def test_conformance_checks_report_failures(
    adapter: McpToolSourceAdapter, sessions: SessionFactory
) -> None:
    assert not check_capability_descriptor(_FakeAdapter()).passed
    single_page = McpToolSourceAdapter(
        adapter._preset.model_copy(update={"params": {"count": 50}}),
        connector=CONNECTOR,
        tool_schema_sha256=adapter._pinned,
        mapping_reference="connector:demo-agent#mappings/Document",
    )
    assert not (await check_pagination(single_page, sessions)).passed
    assert not (await check_checkpoint_resume(single_page, sessions)).passed
    assert (await check_idempotent_rerun(adapter, sessions)).passed
    assert not (await check_malformed_input_rejection(adapter, sessions)).passed
    assert not check_provenance_completeness([]).passed
    with pytest.raises(ConformanceFailure, match="broken"):
        assert_conformant([ConformanceResult("broken", False, "detail")])
