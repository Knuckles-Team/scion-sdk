"""The production engine adapter serves the worker's IngestEngine port (R921.8)."""

# spec: SCION-SOURCE-INGEST-R921.8

from __future__ import annotations

import json
from typing import Any

import msgpack
import pytest
from medulla.client import EngineResponseError

from scion_sdk.runner.medulla_ingest_engine import (
    EngineMethodUnavailable,
    MedullaIngestEngine,
)
from scion_sdk.runner.ontology_extraction import EngineRefusal
from scion_sdk.runner.worker import IngestEngine

CHUNK = "chunk:doc-1:0"
TEXT = "Ada Lovelace was the daughter of Lord Byron."
GRAPH = "tenant-graph"


class Recorder:
    """Records each method the adapter sends and answers from a table."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.sent: list[tuple[str, Any, Any]] = []

    async def send_by_id(
        self, client: Any, method: str, params: Any = None, graph: Any = None
    ) -> Any:
        if method not in self.answers:
            raise ValueError(f"{method} is not an engine-contract method")
        self.sent.append((method, params, graph))
        answer = self.answers[method]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def send_get_node_properties(
        self, client: Any, params: Any, graph: Any = None
    ) -> Any:
        self.sent.append(("GetNodeProperties", params, graph))
        nodes = self.answers.get("GetNodeProperties", {})
        if params["node_id"] not in nodes:
            raise KeyError(params["node_id"])
        return msgpack.packb(nodes[params["node_id"]])


def _engine(
    monkeypatch: pytest.MonkeyPatch, answers: dict[str, Any]
) -> tuple[MedullaIngestEngine, Recorder]:
    recorder = Recorder(answers)
    monkeypatch.setattr("medulla.generated._runtime.send_by_id", recorder.send_by_id)
    monkeypatch.setattr(
        "medulla.generated.graph.send_get_node_properties",
        recorder.send_get_node_properties,
    )
    engine = MedullaIngestEngine(
        object(), worker_id="worker-1", grant_id="grant-1", lease_ms=30_000, graph=GRAPH
    )
    return engine, recorder


def _task(kind: str, target: str) -> dict[str, Any]:
    envelope = {
        "attempt": 1,
        "corpus_key": "corpus",
        "job_id": "job-1",
        "kind": kind,
        "target": target,
        "tenant": "acme",
    }
    return {
        "attempt": 1,
        "kind": kind,
        "lease_expires_at_ms": 9_000,
        "payload_ref": json.dumps(envelope),
        "queue": "ingest",
        "task_id": "task-1",
    }


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_the_adapter_is_the_worker_engine_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, _ = _engine(monkeypatch, {})
    assert isinstance(engine, IngestEngine)


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_a_claim_answers_none_or_the_envelope_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, recorder = _engine(monkeypatch, {"TaskQueueClaim": None})
    assert await engine.claim_ingest_job() is None
    assert recorder.sent == [
        (
            "TaskQueueClaim",
            {"worker_id": "worker-1", "grant_id": "grant-1", "lease_ms": 30_000},
            GRAPH,
        )
    ]

    recorder.answers["TaskQueueClaim"] = msgpack.packb(_task("extraction", CHUNK))
    job = await engine.claim_ingest_job()
    assert job is not None
    assert job["kind"] == "Extraction"
    assert job["unit"] == CHUNK
    assert job["task_id"] == "task-1"
    assert job["envelope"]["job_id"] == "job-1"

    recorder.answers["TaskQueueClaim"] = _task("skill_workflows", "pack:1")
    job = await engine.claim_ingest_job()
    assert job is not None
    assert job["kind"] == "SkillWorkflows"
    assert job["target"] == "pack:1"
    assert "unit" not in job

    # A payload that is not an envelope answers the task kind only.
    recorder.answers["TaskQueueClaim"] = {
        **_task("extraction", CHUNK),
        "payload_ref": "opaque",
    }
    job = await engine.claim_ingest_job()
    assert job is not None
    assert job["kind"] == "Extraction"
    assert "envelope" not in job
    assert "unit" not in job


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_an_ack_sends_each_outcome_in_the_engine_spelling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, recorder = _engine(monkeypatch, {"TaskQueueAck": None})
    job = {"task_id": "task-1", "kind": "Extraction"}
    for outcome, wire in (
        ("succeeded", "Succeeded"),
        ("failed", "Failed"),
        ("Retry", "Retry"),
    ):
        await engine.acknowledge_ingest_job(job, outcome, f"detail {wire}")
        assert recorder.sent[-1] == (
            "TaskQueueAck",
            {
                "task_id": "task-1",
                "worker_id": "worker-1",
                "outcome": wire,
                "detail": f"detail {wire}",
            },
            GRAPH,
        )
    with pytest.raises(ValueError, match="unknown ack outcome"):
        await engine.acknowledge_ingest_job(job, "done")


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_the_slice_is_asked_with_the_unit_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slice_document = {
        "bypassed": False,
        "classes": [],
        "properties": [],
        "slice_digest": "d1",
    }
    engine, recorder = _engine(
        monkeypatch,
        {
            "OntologySlice": msgpack.packb(slice_document),
            "GetNodeProperties": {CHUNK: {"type": "Chunk", "text": TEXT}},
        },
    )
    assert await engine.read_ontology_slice(CHUNK) == slice_document
    assert recorder.sent == [
        ("GetNodeProperties", {"node_id": CHUNK}, GRAPH),
        ("OntologySlice", {"request": {"unit_text": TEXT, "max_classes": 32}}, GRAPH),
    ]
    assert await engine.read_unit_text(CHUNK) == {
        "atoms": [{"atom": CHUNK, "text": TEXT}]
    }

    # A unit with no served text refuses before the slice is asked.
    with pytest.raises(EngineRefusal) as caught:
        await engine.read_ontology_slice("chunk:absent")
    assert caught.value.code == "EXTRACTION_UNIT_EMPTY"
    assert [method for method, _, _ in recorder.sent].count("OntologySlice") == 1


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_the_sample_is_asked_for_the_scope_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample = {"sample_id": "s1", "strata": [], "units": []}
    engine, recorder = _engine(monkeypatch, {"OntologySample": sample})
    assert await engine.read_ontology_sample("container:a") == sample
    assert recorder.sent == [
        (
            "OntologySample",
            {
                "request": {
                    "scope": {"container_id": "container:a"},
                    "max_documents": 20,
                    "max_units": 200,
                    "seed": 0,
                }
            },
            GRAPH,
        )
    ]


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_the_receipt_reads_the_document_node_and_unit_bytes_are_unserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unit = {"unit_id": "abcd:1:0", "page": 1, "kind": "ImageOnlyPage"}
    engine, recorder = _engine(
        monkeypatch,
        {
            "GetNodeProperties": {
                "doc-1": {
                    "type": "Document",
                    "source_raw_sha256": "f" * 64,
                    "visual_units": [unit],
                }
            }
        },
    )
    assert await engine.read_document_receipt("doc-1") == {
        "document_id": "doc-1",
        "file_sha256": "f" * 64,
        "units": [unit],
    }
    assert recorder.sent == [("GetNodeProperties", {"node_id": "doc-1"}, GRAPH)]
    assert await engine.read_document_receipt("doc-absent") == {
        "document_id": "doc-absent",
        "file_sha256": "",
        "units": [],
    }
    with pytest.raises(EngineMethodUnavailable) as caught:
        await engine.read_unit_bytes("abcd:1:0")
    assert caught.value.method == "read_unit_bytes"


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_source_ingest_answers_the_receipt_or_raises_the_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, _ = _engine(monkeypatch, {})
    sent: list[tuple[Any, ...]] = []

    class Receipt:
        def model_dump(self, mode: str) -> dict[str, Any]:
            return {"receipt_id": "r1", "mode": mode}

    class Accepted:
        outcome = "accepted"
        receipt = Receipt()

    class _Reason:
        value = "schema_drift"

    class _Held:
        reason = _Reason()

    class Quarantined:
        outcome = "quarantined"
        receipt = _Held()

    async def send(client: Any, params: Any, graph: Any = None) -> Any:
        sent.append((params, graph))
        if params["kind"] == "refused":
            raise EngineResponseError("ONTOLOGY_NOT_ADMITTED", "no admitted ontology")
        if params["kind"] == "held":
            return Quarantined()
        return Accepted()

    monkeypatch.setattr("medulla.generated.ingestion.send_source_ingest", send)
    batch = {"kind": "facts", "connector": "c"}
    assert await engine.source_ingest(batch) == {"receipt_id": "r1", "mode": "json"}
    assert sent == [(batch, GRAPH)]

    with pytest.raises(EngineRefusal) as caught:
        await engine.source_ingest({"kind": "refused"})
    assert caught.value.code == "ONTOLOGY_NOT_ADMITTED"

    with pytest.raises(EngineRefusal) as held:
        await engine.source_ingest({"kind": "held"})
    assert held.value.code == "source_quarantined:schema_drift"


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.8")
async def test_a_method_the_client_lacks_raises_the_typed_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, _ = _engine(monkeypatch, {})
    with pytest.raises(
        EngineMethodUnavailable, match="engine client lacks TaskQueueClaim"
    ):
        await engine.claim_ingest_job()
    with pytest.raises(EngineMethodUnavailable) as caught:
        await engine.read_ontology_sample("container:a")
    assert caught.value.method == "OntologySample"

    # An engine refusal code on a read surfaces as the typed refusal.
    refusing, _ = _engine(
        monkeypatch, {"OntologySample": EngineResponseError("SAMPLE_SCOPE_EMPTY")}
    )
    with pytest.raises(EngineRefusal) as refused:
        await refusing.read_ontology_sample("container:a")
    assert refused.value.code == "SAMPLE_SCOPE_EMPTY"
