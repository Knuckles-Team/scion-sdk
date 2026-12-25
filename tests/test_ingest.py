"""The knowledge-ingest facade: change sets become exact generated SourceIngest requests."""

from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from ingest_fakes import SinkBackedEngine, bind
from medulla.client import EngineResponseError
from medulla.generated.source_ingestion import (
    SourceCheckpoint,
    SourceIngestionMode,
    SourceIngestionRequest,
    SourceIngestStatus,
)

from scion_sdk.ingest import (
    AcceptedContract,
    ChangeSet,
    Document,
    Entity,
    EntityRef,
    IngestConflictError,
    IngestError,
    IngestUnavailableError,
    KnowledgeIngest,
    MediaAsset,
    Relationship,
    Withdrawal,
    aingest_changes,
    current_ingest,
    ingest_changes,
    install_ingest,
)
from scion_sdk.ingest.channel import SourceIngestChannel
from scion_sdk.ingest.engine import (
    INGEST_SCOPES,
    EngineSettings,
    connect_ingest,
)
from scion_sdk.ingest.errors import ContractNotAcceptedError
from scion_sdk.ingest.records import document_entity, media_entity
from scion_sdk.ingest.request import build_request
from scion_sdk.ingest.service import DEFAULT_ATTEMPTS, DEFAULT_SYNC_TIMEOUT_S
from scion_sdk.ingest.transport import (
    IngestTransport,
    MedullaIngestTransport,
)
from scion_sdk.testing.sinks import InMemorySink

BINDING = bind("demo-mcp", "demo")


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.33")
async def test_empty_source_page_is_checkpointed_before_next_fetch() -> None:
    from scion_sdk.ingest import RecordMap, SourceStream

    transport = _Transport()
    service = KnowledgeIngest(transport)
    stream = SourceStream(BINDING, {"item": RecordMap("Item", "demo:item:{_id}")})
    visited: list[str | None] = []

    async def fetch(cursor: str | None) -> tuple[list[dict[str, str]], str | None]:
        visited.append(cursor)
        if cursor is None:
            return [], "window-2"
        raise RuntimeError("source interrupted")

    with pytest.raises(RuntimeError, match="source interrupted"):
        await stream.sync("item", fetch, ingest=service)
    assert visited == [None, "window-2"]
    assert await KnowledgeIngest(transport).accepted_cursor(BINDING) == "window-2"
    assert len(transport.requests) == 1
    assert not transport.requests[0].records

    async def resumed(cursor: str | None) -> tuple[list[dict[str, str]], str | None]:
        assert cursor == "window-2"
        return [], None

    assert await stream.sync("item", resumed, ingest=KnowledgeIngest(transport)) == {
        "nodes": 0,
        "edges": 0,
    }
    assert await service.accepted_cursor(BINDING) == "window-2"


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.33")
async def test_nonempty_page_with_empty_mapping_does_not_advance() -> None:
    from scion_sdk.ingest import Mapped, SourceStream

    transport = _Transport()
    stream = SourceStream(BINDING, {"item": lambda records: Mapped()})

    async def fetch(cursor: str | None) -> tuple[list[dict[str, str]], str | None]:
        return [{"id": "unmapped"}], "next"

    with pytest.raises(IngestError, match="mapping produced no records"):
        await stream.sync("item", fetch, ingest=KnowledgeIngest(transport))
    assert transport.requests == []


class _Transport(SinkBackedEngine):
    """An in-memory medulla: CAS checkpoints, receipts and Blob CAS."""

    def __init__(self, *, conflicts: int = 0) -> None:
        super().__init__()
        self.blobs: dict[str, bytes] = {}
        self.conflicts = conflicts

    def _gate(self) -> None:
        if self.conflicts:
            self.conflicts -= 1
            raise IngestConflictError("fixture race")

    async def store_blob(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        self.blobs[digest] = data
        return digest


def _changes() -> ChangeSet:
    return ChangeSet(
        entities=(Entity("demo:q:1", "Query", {"text": "q", "skip": None}),),
        documents=(Document("demo:r:1", "body", title="T", source_uri="https://x/1"),),
        relationships=(Relationship("demo:r:1", "demo:q:1", "resultOf"),),
    )


@pytest.fixture
def uninstalled() -> Iterator[None]:
    install_ingest(None)
    yield
    install_ingest(None)


# spec: SCION-CONNECTOR-CONTROL-R075.6
def test_change_set_maps_to_exact_declared_references() -> None:
    request = build_request(BINDING, _changes(), previous=None)
    assert [r.mapping_reference for r in request.records] == [
        "connector:demo-mcp#mappings/Query",
        "connector:demo-mcp#mappings/Document",
    ]
    assert request.records[0].payload == {"text": "q"}
    document = request.records[1].payload
    assert document["content_hash"] == hashlib.sha256(b"body").hexdigest()
    (edge,) = request.relationships
    assert edge.relation_reference == ("connector:demo-mcp#relations/Document/resultOf")
    assert request.mode is SourceIngestionMode.DELTA
    assert request.expected_previous_checkpoint is None
    assert request.provider_checkpoint.position["sequence"] == 1
    provenance = request.records[0].provenance
    assert provenance.adapter_kind == BINDING.adapter_kind == "connector_push"
    assert provenance.server == BINDING.server_name == "demo-mcp"
    assert provenance.tool_schema_sha256 == BINDING.identity_digest()


def test_properties_are_sanitized_but_identities_are_not() -> None:
    changes = ChangeSet(
        entities=(
            Entity(
                "dns:record:10.0.0.9",
                "Record",
                {"rdata": "10.0.0.9", "owner_name": "Alice", "id": "10.0.0.9"},
            ),
        ),
        relationships=(
            Relationship("dns:record:10.0.0.9", "x", "in", {"note": "a@b.example"}),
        ),
    )
    request = build_request(BINDING, changes, previous=None)
    (record,) = request.records
    assert record.record_id == "dns:record:10.0.0.9"
    assert record.payload == {
        "rdata": "[REDACTED_IPV4]",
        "owner_name": "[REDACTED_PERSON]",
        "id": "10.0.0.9",
    }
    assert request.relationships[0].properties == {"note": "[REDACTED_EMAIL]"}
    raw = bind("demo-mcp", "demo", sanitize=False)
    assert build_request(raw, changes, previous=None).records[0].payload["rdata"] == (
        "10.0.0.9"
    )


def test_relationship_source_type_is_never_guessed() -> None:
    orphan = ChangeSet(relationships=(Relationship("demo:x", "demo:y", "rel"),))
    with pytest.raises(IngestError, match="no node_type"):
        build_request(BINDING, orphan, previous=None)
    typed = ChangeSet(
        relationships=(
            Relationship(EntityRef("demo:x", "Item", stream="other"), "demo:y", "rel"),
        )
    )
    (edge,) = build_request(BINDING, typed, previous=None).relationships
    assert edge.source.stream == "other"
    assert edge.relation_reference.endswith("relations/Item/rel")


def test_malformed_change_sets_fail_before_io() -> None:
    raw = bind("demo-mcp", "demo", sanitize=False)
    with pytest.raises(IngestError, match="JSON"):
        build_request(
            raw,
            ChangeSet(entities=(Entity("a", "T", {"x": object()}),)),
            previous=None,
        )
    with pytest.raises(IngestError, match="id and a node_type"):
        build_request(BINDING, ChangeSet(entities=(Entity("", "T"),)), previous=None)
    with pytest.raises(IngestError, match="no text"):
        document_entity(BINDING, Document("d", ""))
    with pytest.raises(ValueError, match="live_ids"):
        ChangeSet(mode=SourceIngestionMode.RECONCILE)
    with pytest.raises(ValueError, match="stream"):
        bind("demo-mcp", " ")


@pytest.mark.spec("SCION-SOURCE-INGEST-R004")
def test_reconcile_and_withdrawals_are_explicit() -> None:
    reconcile = ChangeSet(
        entities=(Entity("a", "T"),),
        mode=SourceIngestionMode.RECONCILE,
        live_ids=("a",),
    )
    request = build_request(BINDING, reconcile, previous=None)
    assert [ref.record_id for ref in request.authoritative_live_ids or []] == ["a"]
    delta = ChangeSet(withdrawals=(Withdrawal("gone", "deleted upstream"),))
    (withdrawal,) = build_request(BINDING, delta, previous=None).withdrawals
    assert (withdrawal.entity.record_id, withdrawal.reason) == (
        "gone",
        "deleted upstream",
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R004")
async def test_submissions_chain_the_durable_checkpoint() -> None:
    transport = _Transport()
    service = KnowledgeIngest(transport)
    first = await service.submit(BINDING, _changes())
    second = await service.submit(BINDING, ChangeSet(entities=(Entity("b", "T"),)))
    assert first.affected_count == 2 and second.affected_count == 1
    earlier, later = transport.requests
    assert later.expected_previous_checkpoint == earlier.provider_checkpoint
    assert later.provider_checkpoint.position["sequence"] == 2


async def test_media_bytes_go_to_blob_storage_first() -> None:
    transport = _Transport()
    asset = MediaAsset(b"\x89PNG", "image/png", name="cover")
    await KnowledgeIngest(transport).submit(BINDING, ChangeSet(media=(asset,)))
    digest = hashlib.sha256(b"\x89PNG").hexdigest()
    assert transport.blobs == {digest: b"\x89PNG"}
    (record,) = transport.requests[0].records
    assert record.record_id == f"blob:{digest}"
    assert record.mapping_reference.endswith("#mappings/MediaAsset")
    assert record.payload == dict(media_entity(BINDING, asset, digest).properties)
    with pytest.raises(IngestError, match="no bytes"):
        await KnowledgeIngest(transport).submit(
            BINDING, ChangeSet(media=(MediaAsset(b"", "image/png"),))
        )


@pytest.mark.spec("SCION-SOURCE-INGEST-R004")
async def test_checkpoint_races_retry_then_give_up() -> None:
    transport = _Transport(conflicts=DEFAULT_ATTEMPTS - 1)
    receipt = await KnowledgeIngest(transport).submit(BINDING, _changes())
    assert receipt.affected_count == 2
    with pytest.raises(IngestConflictError):
        await KnowledgeIngest(_Transport(conflicts=9), attempts=2).submit(
            BINDING, _changes()
        )
    with pytest.raises(ValueError, match="attempts"):
        KnowledgeIngest(transport, attempts=0)


async def test_engine_rejections_surface_as_ingest_errors() -> None:
    class _Refusing(_Transport):
        async def submit(self, request: SourceIngestionRequest) -> Any:
            raise RuntimeError("CONNECTOR_SCHEMA_MAPPING_INVALID: ontology_class\nx")

    with pytest.raises(IngestError, match="CONNECTOR_SCHEMA_MAPPING_INVALID") as info:
        await KnowledgeIngest(_Refusing()).submit(BINDING, _changes())
    assert "\n" not in str(info.value)


def _engine_loop() -> asyncio.AbstractEventLoop:
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    return loop


def test_blocking_submission_runs_on_the_engine_loop(uninstalled: None) -> None:
    loop = _engine_loop()
    try:
        service = KnowledgeIngest(
            _Transport(), loop=loop, sync_timeout_s=DEFAULT_SYNC_TIMEOUT_S
        )
        install_ingest(service)
        assert current_ingest() is service
        assert ingest_changes(BINDING, _changes()).affected_count == 2
        with pytest.raises(IngestUnavailableError):
            KnowledgeIngest(_Transport()).submit_blocking(BINDING, _changes())
    finally:
        loop.call_soon_threadsafe(loop.stop)


async def test_async_callers_on_another_loop_are_bridged(uninstalled: None) -> None:
    loop = _engine_loop()
    try:
        install_ingest(KnowledgeIngest(_Transport(), loop=loop))
        receipt = await aingest_changes(BINDING, _changes())
        assert receipt.affected_count == 2
    finally:
        loop.call_soon_threadsafe(loop.stop)


async def test_blocking_submission_refuses_the_engine_thread() -> None:
    service = KnowledgeIngest(_Transport(), loop=asyncio.get_running_loop())
    with pytest.raises(IngestUnavailableError, match="own thread"):
        service.submit_blocking(BINDING, _changes())


def test_unconfigured_process_has_no_ingest(
    uninstalled: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("MEDULLA_ENDPOINT", raising=False)
    assert EngineSettings.from_settings() is None
    with pytest.raises(IngestUnavailableError, match="MEDULLA_ENDPOINT"):
        ingest_changes(BINDING, _changes())


def test_engine_settings_are_fail_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEDULLA_ENDPOINT", "tcp://graph.example:9100")
    with pytest.raises(IngestUnavailableError, match="TENANT"):
        EngineSettings.from_settings()
    for key, value in {
        "MEDULLA_AUTH_SECRET_REF": "env://EG_SECRET",
        "MEDULLA_TENANT": "tenant-a",
        "MEDULLA_GRAPH": "kg",
    }.items():
        monkeypatch.setenv(key, value)
    settings = EngineSettings.from_settings()
    assert settings is not None
    with pytest.raises(IngestUnavailableError, match="loopback-only"):
        settings.address()
    assert settings.verified_context()["scopes"] == list(INGEST_SCOPES)
    local = EngineSettings("tcp://127.0.0.1:9100", "env://S", "t", "g")
    assert local.address() == {"tcp_addr": "127.0.0.1:9100"}
    assert EngineSettings("unix:///run/eg.sock", "env://S", "t", "g").address() == {
        "socket_path": "/run/eg.sock"
    }
    with pytest.raises(IngestUnavailableError, match="valid endpoint"):
        EngineSettings("http://x:1", "env://S", "t", "g").address()


def test_unreachable_or_misconfigured_engine_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing_secret = EngineSettings("tcp://127.0.0.1:1", "env://EG_UNSET", "t", "g")
    monkeypatch.delenv("EG_UNSET", raising=False)
    with pytest.raises(IngestUnavailableError, match="misconfigured"):
        connect_ingest(missing_secret)
    monkeypatch.setenv("EG_SET", "secret-value")
    closed_port = EngineSettings("tcp://127.0.0.1:1", "env://EG_SET", "t", "g")
    with pytest.raises(IngestUnavailableError, match="unreachable"):
        connect_ingest(closed_port, timeout_s=5.0)


class _BlobClientDouble:
    """A minimal double for ``medulla.client.BlobClient.store``."""

    def __init__(self) -> None:
        self.stored: dict[str, bytes] = {}

    async def store(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        self.stored[digest] = data
        return digest


class _GeneratedClient:
    """A generated-client double speaking SourceIngest, Status and Blob."""

    def __init__(self, error: str | None = None) -> None:
        self.sink = InMemorySink()
        self.error = error
        self.blob = _BlobClientDouble()

    async def _send(
        self, method: str, params: Any, graph: Any, *, idempotency_key: Any = None
    ) -> Any:
        if method == "SourceIngestStatus":
            status = await self.sink.source_status(
                params["connector"], params["stream"]
            )
            return status.model_dump(mode="json")
        if self.error:
            raise RuntimeError(self.error)
        request = SourceIngestionRequest.model_validate(params["request"])
        receipt = await self.sink.submit(request)
        return {"outcome": "accepted", "receipt": receipt.model_dump(mode="json")}


class _AcceptingTransport(MedullaIngestTransport):
    """The generated transport whose engine accepted the test contract."""

    async def accepted_contract(self, connector: str) -> AcceptedContract | None:
        return AcceptedContract(version="1")


async def test_medulla_transport_uses_the_generated_contract() -> None:
    transport = _AcceptingTransport(_GeneratedClient())
    assert isinstance(transport, IngestTransport)
    receipt = await KnowledgeIngest(transport).submit(BINDING, _changes())
    assert receipt.affected_count == 2
    racing = MedullaIngestTransport(_GeneratedClient("CONFLICT: checkpoint"))
    with pytest.raises(IngestConflictError):
        await racing.submit(build_request(BINDING, _changes(), previous=None))
    failing = MedullaIngestTransport(_GeneratedClient("ACCESS_DENIED: no"))
    with pytest.raises(RuntimeError, match="ACCESS_DENIED"):
        await failing.submit(build_request(BINDING, _changes(), previous=None))
    with pytest.raises(ValueError, match="verified client"):
        SourceIngestChannel(None)


async def test_medulla_transport_stores_media_via_the_client_blob_api() -> None:
    """``store_blob`` delegates to the verified client's chunked-upload
    convenience (``client.blob.store``), so a change set with a media asset
    commits end to end through ``KnowledgeIngest``.
    """
    client = _GeneratedClient()
    transport = _AcceptingTransport(client)
    digest = await transport.store_blob(b"x")
    assert digest == hashlib.sha256(b"x").hexdigest()
    assert client.blob.stored == {digest: b"x"}
    receipt = await KnowledgeIngest(transport).submit(
        BINDING, ChangeSet(media=(MediaAsset(b"x", "text/plain", name="cover"),))
    )
    assert receipt.affected_count == 1
    (record,) = client.sink.batches[next(iter(client.sink.batches))].records
    assert record.record_id == f"blob:{digest}"


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.41")
async def test_accepted_cursor_refuses_malformed_or_mismatched_checkpoints() -> None:
    class Transport(_Transport):
        def __init__(self, status):
            super().__init__()
            self.status = status

        async def source_status(self, connector, stream):
            return self.status

    def status(
        position, *, connector="demo-mcp", stream="demo", checkpoint_stream="demo"
    ):
        return SourceIngestStatus(
            connector=connector,
            stream=stream,
            accepted_checkpoint=SourceCheckpoint(
                stream=checkpoint_stream, position=position
            ),
        )

    assert (
        await KnowledgeIngest(
            Transport(SourceIngestStatus(connector="demo-mcp", stream="demo"))
        ).accepted_cursor(BINDING)
        is None
    )
    assert (
        await KnowledgeIngest(Transport(status({"sequence": 1}))).accepted_cursor(
            BINDING
        )
        is None
    )
    assert (
        await KnowledgeIngest(Transport(status({"cursor": "next"}))).accepted_cursor(
            BINDING
        )
        == "next"
    )
    for bad in (
        status({"cursor": 123}),
        status(["bad"]),
        status({}, connector="other"),
        status({}, stream="other"),
        status({}, checkpoint_stream="other"),
    ):
        with pytest.raises(IngestError):
            await KnowledgeIngest(Transport(bad)).accepted_cursor(BINDING)


async def test_source_status_distinguishes_cursorless_checkpoint_from_empty() -> None:
    class Transport(_Transport):
        def __init__(self, status):
            super().__init__()
            self.status = status

        async def source_status(self, connector, stream):
            return self.status

    empty = SourceIngestStatus(connector="demo-mcp", stream="demo")
    present = SourceIngestStatus(
        connector="demo-mcp",
        stream="demo",
        accepted_checkpoint=SourceCheckpoint(stream="demo", position={}),
    )
    assert (
        await KnowledgeIngest(Transport(empty)).source_status(BINDING)
    ).accepted_checkpoint is None
    status = await KnowledgeIngest(Transport(present)).source_status(BINDING)
    assert status.accepted_checkpoint is not None
    assert await KnowledgeIngest(Transport(present)).accepted_cursor(BINDING) is None
    with pytest.raises(IngestError):
        await KnowledgeIngest(Transport(present)).source_status(bind("other", "demo"))


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.41")
async def test_stream_never_fetches_after_invalid_accepted_cursor() -> None:
    from scion_sdk.ingest import RecordMap, SourceStream

    class Transport(_Transport):
        async def source_status(self, connector, stream):
            return SourceIngestStatus(
                connector=connector,
                stream=stream,
                accepted_checkpoint=SourceCheckpoint(
                    stream=stream, position={"cursor": 99}
                ),
            )

    calls = []

    async def fetch(cursor):
        calls.append(cursor)
        return [], None

    stream = SourceStream(BINDING, {"item": RecordMap("Item", "demo:item:{_id}")})
    with pytest.raises(IngestError, match="cursor"):
        await stream.sync("item", fetch, ingest=KnowledgeIngest(Transport()))
    assert calls == []


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.42")
async def test_invalid_durable_sequence_refuses_before_submit() -> None:
    class Transport(_Transport):
        def __init__(self, position):
            super().__init__()
            self.position = position

        async def source_status(self, connector, stream):
            return SourceIngestStatus(
                connector=connector,
                stream=stream,
                accepted_checkpoint=SourceCheckpoint(
                    stream=stream, position=self.position
                ),
            )

    for invalid in (True, False, -1, "7", None, 1.5):
        transport = Transport({"sequence": invalid})
        with pytest.raises(IngestError, match="sequence"):
            await KnowledgeIngest(transport).submit(BINDING, _changes())
        assert transport.requests == []

    for position, expected in (({}, 1), ({"sequence": 0}, 1), ({"sequence": 4}, 5)):
        request = build_request(
            BINDING,
            _changes(),
            previous=SourceCheckpoint(stream="demo", position=position),
        )
        assert request.provider_checkpoint.position["sequence"] == expected


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.43")
async def test_source_ingest_uses_snapshot_when_caller_mutates_checkpoint() -> None:
    request = build_request(BINDING, _changes(), previous=None)

    class MutatingClient(_GeneratedClient):
        async def _send(self, method, params, graph, *, idempotency_key=None):
            request.provider_checkpoint.position["sequence"] = 99
            return await super()._send(
                method, params, graph, idempotency_key=idempotency_key
            )

    receipt = await SourceIngestChannel(MutatingClient()).submit(request)
    assert receipt.accepted_checkpoint.position["sequence"] == 1
    assert request.provider_checkpoint.position["sequence"] == 99


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.51")
async def test_custom_transport_status_identity_is_checked_before_submission() -> None:
    class WrongStatus(_Transport):
        def __init__(self, status):
            super().__init__()
            self.status = status

        async def source_status(self, connector, stream):
            return self.status

    for status in (
        SourceIngestStatus(connector="other", stream="demo"),
        SourceIngestStatus(connector="demo-mcp", stream="other"),
        SourceIngestStatus(
            connector="demo-mcp",
            stream="demo",
            accepted_checkpoint=SourceCheckpoint(stream="other", position={}),
        ),
    ):
        transport = WrongStatus(status)
        with pytest.raises(IngestError):
            await KnowledgeIngest(transport).submit(BINDING, _changes())
        assert transport.requests == []


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.44")
async def test_cursor_conflict_refuses_without_replaying_old_page() -> None:
    class Racing(_Transport):
        async def submit(self, request):
            self.requests.append(request)
            if len(self.requests) == 1:
                competing = build_request(
                    BINDING,
                    ChangeSet(entities=(Entity("new", "Item"),), cursor="newer"),
                    previous=request.expected_previous_checkpoint,
                )
                await self.sink.submit(competing)
                raise IngestConflictError("fixture concurrent writer")
            return await self.sink.submit(request)

    transport = Racing()
    changes = ChangeSet(entities=(Entity("a", "Item"),), cursor="source-page-2")
    with pytest.raises(IngestConflictError):
        await KnowledgeIngest(transport).submit(BINDING, changes)
    assert len(transport.requests) == 1
    status = await transport.source_status(BINDING.connector, BINDING.stream)
    assert status.accepted_checkpoint.position["cursor"] == "newer"


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.45")
async def test_chunk_failure_retains_previous_accepted_source_cursor() -> None:
    from scion_sdk.ingest import RecordMap, SourceStream

    class FailingTransport(_Transport):
        async def submit(self, request):
            if len(self.requests) == 2:
                raise IngestError("second chunk failed")
            return await super().submit(request)

    transport = FailingTransport()
    service = KnowledgeIngest(transport)
    await service.submit(
        BINDING, ChangeSet(entities=(Entity("old", "Item"),), cursor="old-page")
    )
    stream = SourceStream(
        BINDING, {"item": RecordMap("Item", "demo:item:{_id}")}, batch_size=1
    )

    async def fetch(cursor):
        assert cursor == "old-page"
        return [{"id": "1"}, {"id": "2"}], "next-page"

    with pytest.raises(IngestError, match="second chunk failed"):
        await stream.sync("item", fetch, ingest=service)
    assert await service.accepted_cursor(BINDING) == "old-page"


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.45")
async def test_chunked_page_advances_only_after_all_chunks_and_clears_at_end() -> None:
    from scion_sdk.ingest import RecordMap, SourceStream

    transport = _Transport()
    service = KnowledgeIngest(transport)
    await service.submit(
        BINDING, ChangeSet(entities=(Entity("old", "Item"),), cursor="old-page")
    )
    stream = SourceStream(
        BINDING, {"item": RecordMap("Item", "demo:item:{_id}")}, batch_size=1
    )

    async def fetch(cursor):
        if cursor == "old-page":
            return [{"id": "1"}, {"id": "2"}], "next-page"
        assert cursor == "next-page"
        return [{"id": "3"}], None

    await stream.sync("item", fetch, ingest=service)
    checkpoints = [
        r.provider_checkpoint.position.get("cursor") for r in transport.requests
    ]
    assert checkpoints == [
        "old-page",
        "old-page",
        "old-page",
        "next-page",
        "next-page",
        None,
    ]
    assert await service.accepted_cursor(BINDING) is None


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.47")
async def test_generated_status_rejects_checkpoint_for_another_stream() -> None:
    class WrongCheckpoint(_GeneratedClient):
        async def _send(self, method, params, graph, *, idempotency_key=None):
            assert method == "SourceIngestStatus"
            return {
                "connector": "demo-mcp",
                "stream": "demo",
                "accepted_checkpoint": {"stream": "other", "position": {"cursor": "x"}},
            }

    with pytest.raises(ValueError, match="checkpoint"):
        await SourceIngestChannel(WrongCheckpoint()).source_status("demo-mcp", "demo")


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.48")
@pytest.mark.parametrize("batch_size", [None, 1])
async def test_terminal_source_page_conflict_does_not_retry(batch_size) -> None:
    from scion_sdk.ingest import RecordMap, SourceStream

    class Racing(_Transport):
        async def submit(self, request):
            if not self.requests:
                return await super().submit(request)
            self.requests.append(request)
            if len(self.requests) == 2:
                competing = build_request(
                    BINDING,
                    ChangeSet(entities=(Entity("new", "Item"),), cursor="newer"),
                    previous=request.expected_previous_checkpoint,
                )
                await self.sink.submit(competing)
                raise IngestConflictError("concurrent writer")
            return await self.sink.submit(request)

    transport = Racing()
    service = KnowledgeIngest(transport)
    await service.submit(
        BINDING, ChangeSet(entities=(Entity("old", "Item"),), cursor="old")
    )
    stream = SourceStream(
        BINDING, {"item": RecordMap("Item", "demo:item:{_id}")}, batch_size=batch_size
    )

    async def fetch(cursor):
        assert cursor == "old"
        return [{"id": "1"}], None

    with pytest.raises(IngestConflictError):
        await stream.sync("item", fetch, ingest=service)
    assert len(transport.requests) == 2
    assert await service.accepted_cursor(BINDING) == "newer"


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.52")
async def test_non_page_write_preserves_existing_source_cursor() -> None:
    transport = _Transport()
    service = KnowledgeIngest(transport)
    await service.submit(
        BINDING, ChangeSet(entities=(Entity("a", "Item"),), cursor="page-2")
    )
    await service.submit(BINDING, ChangeSet(entities=(Entity("b", "Item"),)))
    assert await service.accepted_cursor(BINDING) == "page-2"


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.47")
async def test_a_quarantined_batch_raises_and_returns_no_receipt() -> None:
    from scion_sdk.ingest.errors import SourceQuarantinedError

    class Quarantining(_GeneratedClient):
        async def _send(self, method, params, graph, *, idempotency_key=None):
            return {
                "outcome": "quarantined",
                "receipt": {
                    "committed_graph_version": 3,
                    "mapping_revision": "m1",
                    "reason": "normalization_failed",
                    "replay": "replayable",
                    "restricted_evidence_ref": "evidence:1",
                    "rule_id": "DOCUMENT_NORMALIZATION_FAILED",
                    "source_digest": "a" * 64,
                },
            }

    request = build_request(BINDING, _changes(), previous=None)
    with pytest.raises(SourceQuarantinedError) as caught:
        await SourceIngestChannel(Quarantining()).submit(request)
    assert caught.value.reason == "normalization_failed"
    assert caught.value.rule_id == "DOCUMENT_NORMALIZATION_FAILED"
    assert caught.value.replayable is True
    assert "evidence:1" not in str(caught.value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R989")
async def test_an_unreadable_accepted_pack_refuses_and_says_how_to_repair() -> None:
    transport = MedullaIngestTransport(
        _GeneratedClient("PACK_RECORD_UNDECODABLE"), tenant_id="tenant-a"
    )

    async def refuse(*args: object, **kwargs: object) -> object:
        raise EngineResponseError("PACK_RECORD_UNDECODABLE", "a row does not decode")

    transport._client._send = refuse
    with pytest.raises(ContractNotAcceptedError, match="connector-sync --config"):
        await transport.accepted_contract("demo-agent")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R978")
def test_a_first_use_without_an_engine_says_so() -> None:
    """Nobody imported the error before: the module loads its names on first use."""
    code = (
        "import scion_sdk.ingest as ingest\n"
        "try:\n"
        "    ingest.current_ingest()\n"
        "except Exception as error:\n"
        "    print(type(error).__name__, error)\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("MEDULLA_")}
    done = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.startswith("IngestUnavailableError knowledge ingest is not")
    assert "MEDULLA_ENDPOINT" in done.stdout
