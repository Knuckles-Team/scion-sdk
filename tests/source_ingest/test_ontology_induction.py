"""Ontology induction by the SDK worker (SCION-SOURCE-INGEST-R923).

The worker reads the stratified sample the engine holds for the job scope
and sends a proposals batch naming its sample id; the engine judges the
proposal and the worker holds no judgement of its own.
"""

from __future__ import annotations

from typing import Any

import pytest

from scion_sdk.runner.ontology_extraction import EngineRefusal
from scion_sdk.runner.ontology_induction import (
    SAMPLE_UNKNOWN,
    SOURCE_BATCH_KIND_MISMATCH,
    InductionOutcome,
    OntologySample,
    induce,
    render_sample_prompt,
)

#: The stratified sample the engine holds for the induction scope.
SAMPLE_DOCUMENT: dict[str, Any] = {
    "sample_id": "sample-1",
    "units": [
        {
            "document_id": "doc-1",
            "atom_id": "ex:atom-1",
            "provenance_key": "doc-1#0",
            "text": "A person knows a person.",
        },
        {
            "document_id": "doc-2",
            "atom_id": "ex:atom-2",
            "provenance_key": "doc-2#0",
            "text": "A document cites a source.",
        },
    ],
    "strata": [
        {
            "media_type": "text/html",
            "container_id": "corpus:doc-intel",
            "documents": 2,
            "chosen": 2,
        }
    ],
}

PROPOSALS: list[dict[str, Any]] = [
    {"kind": "class", "iri": "ex:Person", "label": "Person"},
    {
        "kind": "property",
        "iri": "ex:knows",
        "domain": "ex:Person",
        "range": "ex:Person",
    },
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


@pytest.mark.spec("SCION-SOURCE-INGEST-R923")
@pytest.mark.spec("SCION-SOURCE-INGEST-R923.1")
async def test_worker_reads_the_sample_and_sends_a_proposal_with_its_sample_id() -> (
    None
):
    sample = OntologySample.from_engine(SAMPLE_DOCUMENT)
    prompt = render_sample_prompt(sample)

    async def model(rendered: str) -> list[dict[str, Any]]:
        assert rendered == prompt
        return PROPOSALS

    sender = RecordingSender()
    outcome = await induce(
        connector="freshrss-agent",
        sample=sample,
        model=model,
        send=sender,
    )
    assert isinstance(outcome, InductionOutcome)
    assert outcome.refusal == ""
    assert outcome.batch == sender.sent[0]

    # The batch is a proposals batch whose body names the sample.
    assert outcome.batch is not None
    assert outcome.batch["kind"] == "proposals"
    body = outcome.batch["extension"]["proposals"]
    assert body["sample_id"] == "sample-1"
    assert body["proposals"] == PROPOSALS
    assert outcome.proposals == tuple(PROPOSALS)

    # The prompt holds the sample's identity, strata and units only.
    assert "sample-1" in prompt
    assert "corpus:doc-intel" in prompt
    assert "A person knows a person." in prompt

    # A document that names no sample is the engine's SAMPLE_UNKNOWN.
    with pytest.raises(EngineRefusal) as refused_sample:
        OntologySample.from_engine({"units": [], "strata": []})
    assert refused_sample.value.code == SAMPLE_UNKNOWN

    # An engine refusal on the send surfaces as a typed outcome; the batch
    # is never resent unchanged.
    refusing = RecordingSender(refusal=SOURCE_BATCH_KIND_MISMATCH)
    refused = await induce(
        connector="freshrss-agent",
        sample=sample,
        model=model,
        send=refusing,
    )
    assert refused.refusal == SOURCE_BATCH_KIND_MISMATCH
    assert refused.batch == refusing.sent[0]
    assert len(refusing.sent) == 1
