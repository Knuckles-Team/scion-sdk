"""Ontology-guided extraction by the SDK worker (SCION-SOURCE-INGEST-R921).

The prompt holds the admitted slice and the unit's source text; the facts
batch carries the extraction provenance; only facts whose evidence lies
inside a served atom are sent; a claimed job never resends a refusal.
"""

from __future__ import annotations

import hashlib
from typing import Any

import anyio
import pytest
from fleet_fixtures import (
    FakeFreshRss,
    build_enumerated_freshrss_server,
    freshrss_items,
)
from runner_support import (
    RecordingSink,
    freshrss_descriptor,
    in_process,
    services,
)

from scion_sdk.runner.ontology_extraction import (
    EXTRACTION_PROVENANCE_MISSING,
    EXTRACTION_UNIT_EMPTY,
    ONTOLOGY_NOT_ADMITTED,
    EngineRefusal,
    ExtractionOutcome,
    OntologySlice,
    UnitText,
    extract_facts,
    render_prompt,
)
from scion_sdk.runner.worker import ConnectorWorker, IngestJobs

#: The ontology slice the engine admits for one unit.
SLICE_DOCUMENT: dict[str, Any] = {
    "labels": {"ex:Person": "Person", "ex:knows": "knows"},
    "comments": {"ex:Person": "A human being."},
    "shape_constraints": ["ex:Person sh:maxCount 1"],
    "slice_digest": "slice-digest-0123",
}

#: The unit's source text the engine serves: its atoms.
UNIT_DOCUMENT: dict[str, Any] = {
    "atoms": [{"atom": "ex:atom-1", "text": "Ada knows Charles Babbage."}],
}

#: The fact the model read from the atom: evidence inside its text.
CITED_FACT: dict[str, Any] = {
    "subject": "ex:Ada",
    "predicate": "ex:knows",
    "object": "ex:Charles",
    "confidence": 0.9,
    "evidence": {"source_ref": "ex:atom-1", "start": 0, "end": 25},
}

#: What the model returns: one cited claim, then claims that must not be
#: sent (no evidence, an unknown atom, a span past the text, not a mapping).
MODEL_FACTS: list[Any] = [
    CITED_FACT,
    {"subject": "ex:Ada", "predicate": "ex:knows", "object": "ex:Charles"},
    {**CITED_FACT, "evidence": {"source_ref": "ex:atom-9", "start": 0, "end": 3}},
    {**CITED_FACT, "evidence": {"source_ref": "ex:atom-1", "start": 20, "end": 99}},
    "Ada knows Charles",
]


class RecordingSender:
    """The engine client's seam: records every batch body it receives."""

    def __init__(self, refusal: str | None = None) -> None:
        self.sent: list[dict[str, Any]] = []
        self._refusal = refusal

    async def source_ingest(self, batch: dict[str, Any]) -> dict[str, Any]:
        self.sent.append(batch)
        if self._refusal is not None:
            raise EngineRefusal(self._refusal)
        return {"accepted": True}


class ExtractionEngine:
    """The engine's job and ingest surface for the claimed-job proof."""

    def __init__(self, jobs: list[dict[str, Any]], refusal: str | None = None) -> None:
        self._jobs = list(jobs)
        self._refusal = refusal
        self.sent: list[dict[str, Any]] = []
        self.acked: list[tuple[dict[str, Any], str, str]] = []
        self.claims = 0

    async def claim_ingest_job(self) -> dict[str, Any] | None:
        self.claims += 1
        if not self._jobs:
            return None
        return self._jobs.pop(0)

    async def read_ontology_slice(self, unit: str) -> dict[str, Any]:
        return SLICE_DOCUMENT

    async def read_unit_text(self, unit: str) -> dict[str, Any]:
        return UNIT_DOCUMENT

    async def source_ingest(self, batch: dict[str, Any]) -> dict[str, Any]:
        self.sent.append(batch)
        if self._refusal is not None:
            raise EngineRefusal(self._refusal)
        return {"accepted": True}

    async def acknowledge_ingest_job(
        self, job: dict[str, Any], outcome: str, detail: str = ""
    ) -> None:
        self.acked.append((job, outcome, detail))


@pytest.mark.spec("SCION-SOURCE-INGEST-R921")
@pytest.mark.spec("SCION-SOURCE-INGEST-R921.1")
async def test_prompt_holds_the_slice_only_and_batch_carries_provenance() -> None:
    ontology_slice = OntologySlice.from_engine(SLICE_DOCUMENT)
    unit = UnitText.from_engine("unit-1", UNIT_DOCUMENT)
    prompt = render_prompt(ontology_slice, unit)

    # The prompt holds the slice's labels, comments and shape constraints,
    # and the unit's own source text under its atom id: the model reads the
    # text it extracts from.
    assert "ex:Person" in prompt
    assert "A human being." in prompt
    assert "ex:Person sh:maxCount 1" in prompt
    assert "[atom ex:atom-1]" in prompt
    assert "Ada knows Charles Babbage." in prompt

    async def model(rendered: str) -> list[dict[str, Any]]:
        assert rendered == prompt
        return MODEL_FACTS

    sender = RecordingSender()
    outcome = await extract_facts(
        connector="freshrss-agent",
        ontology_slice=ontology_slice,
        unit=unit,
        model=model,
        send=sender,
        extractor="doc-intel",
        model_id="model-x",
        model_revision="rev-1",
        drain_id="drain-1",
        staging="staging-1",
    )
    assert isinstance(outcome, ExtractionOutcome)
    assert outcome.refusal == ""
    assert outcome.batch == sender.sent[0]
    assert outcome.batch is not None

    # The batch is a facts batch whose extension carries the header and
    # the facts, with no leading header element among the facts.
    assert outcome.batch["kind"] == "facts"
    extension = outcome.batch["extension"]["facts"]
    header = extension["header"]
    assert header["admission"] == "ontology"
    assert header["provenance"] == {
        "extractor": "doc-intel",
        "model_id": "model-x",
        "model_revision": "rev-1",
        "prompt_digest": hashlib.sha256(prompt.encode()).hexdigest(),
        "slice_digest": "slice-digest-0123",
    }
    assert header["drain_id"] == "drain-1"
    assert header["staging"] == "staging-1"
    # Only the fact whose evidence lies inside a served atom is sent.
    assert extension["facts"] == [CITED_FACT]

    # A unit the engine served no text for refuses before any model call.
    async def unreachable(rendered: str) -> list[dict[str, Any]]:
        raise AssertionError("the model must not be called without source text")

    empty = await extract_facts(
        connector="freshrss-agent",
        ontology_slice=ontology_slice,
        unit=UnitText.from_engine("unit-2", {"atoms": []}),
        model=unreachable,
        send=RecordingSender(),
        extractor="doc-intel",
        model_id="model-x",
        model_revision="rev-1",
    )
    assert empty.refusal == EXTRACTION_UNIT_EMPTY
    assert empty.batch is None

    # A missing provenance refuses without a send.
    refused = await extract_facts(
        connector="freshrss-agent",
        ontology_slice=ontology_slice,
        unit=unit,
        model=model,
        send=RecordingSender(),
        extractor="",
        model_id="model-x",
        model_revision="rev-1",
    )
    assert refused.refusal == EXTRACTION_PROVENANCE_MISSING
    assert refused.batch is None

    # A slice the engine never admitted refuses with its code.
    with pytest.raises(EngineRefusal) as refused_slice:
        OntologySlice.from_engine({"labels": {}})
    assert refused_slice.value.code == ONTOLOGY_NOT_ADMITTED


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.3")
async def test_claimed_job_sends_facts_with_atom_and_span_and_does_not_resend_a_refusal() -> (
    None
):
    job = {
        "kind": "Extraction",
        "unit": "unit-1",
        "extractor": "doc-intel",
        "model_id": "model-x",
        "model_revision": "rev-1",
        "drain_id": "drain-1",
        "staging": "staging-1",
    }
    engine = ExtractionEngine([job], refusal=ONTOLOGY_NOT_ADMITTED)

    async def model(rendered: str) -> list[dict[str, Any]]:
        return MODEL_FACTS

    worker = ConnectorWorker(
        freshrss_descriptor(),
        services(
            RecordingSink(),
            in_process(
                {
                    "freshrss-agent": build_enumerated_freshrss_server(
                        FakeFreshRss(freshrss_items(0, 2))
                    )
                }
            ),
        ),
        anyio.CapacityLimiter(1),
        ingest=IngestJobs(engine=engine, model=model),
    )
    assert await worker.run_once() is True

    # The claimed job read the unit's text and sent the fact citing a span
    # of its atom.
    assert len(engine.sent) == 1
    facts = engine.sent[0]["extension"]["facts"]["facts"]
    assert facts == [CITED_FACT]

    # The refusal surfaced as the ack detail; the batch was never resent.
    assert engine.claims == 2  # the job, then the empty queue
    assert engine.acked == [(job, "failed", ONTOLOGY_NOT_ADMITTED)]
