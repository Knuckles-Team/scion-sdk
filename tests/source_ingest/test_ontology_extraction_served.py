"""Served proof: the worker records the exact body of every batch it sends.

The full cycle runs against the freshrss fixture server with the engine's
job queue: one Extraction, one Induction and one Derived job. Each
``SourceIngest`` batch body is recorded as exact JSON; the recording is the
fixture the engine commits and replays through its own ``SourceIngest``
method.
"""

from __future__ import annotations

import json
from pathlib import Path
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

from scion_sdk.adapters.ocr_fragments import OcrRegion
from scion_sdk.runner.worker import ConnectorWorker, IngestEngine, IngestJobs

RECORDED = Path(__file__).parent / "recorded" / "worker_batches.json"

_SLICE = {
    "classes": [
        {
            "iri": "ex:Person",
            "label": "Person",
            "description": "A human being.",
            "labels": ["Person"],
            "comment": "A human being.",
        }
    ],
    "properties": [
        {
            "iri": "ex:knows",
            "label": "knows",
            "domains": ["ex:Person"],
            "ranges": ["ex:Person"],
            "max_count": 1,
            "allowed_values": [],
        }
    ],
    "bypassed": True,
    "slice_digest": "slice-digest-0123",
}

_SAMPLE = {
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

_RECEIPT = {
    "document_id": "doc-1",
    "file_sha256": "a" * 64,
    "units": [
        {"unit_id": "page-1", "media_type": "image/png"},
        {"unit_id": "figure-2", "media_type": "image/jpeg"},
    ],
}

_PAGE_BYTES = b"\x89PNG scanned page bytes"
_FIGURE_BYTES = b"\xff\xd8JPEG figure bytes"

_JOBS = [
    {
        "kind": "Extraction",
        "unit": "unit-1",
        "extractor": "doc-intel",
        "model_id": "model-x",
        "model_revision": "rev-1",
        "drain_id": "drain-1",
        "staging": "staging-1",
    },
    {"kind": "Induction", "scope": "corpus:doc-intel"},
    {
        "kind": "Derived",
        "document": "doc-1",
        "model_id": "model-x",
        "model_revision": "rev-1",
    },
]


class ServedEngine:
    """The engine's job and ingest surface: records every batch body."""

    def __init__(self, jobs: list[dict[str, Any]]) -> None:
        self._jobs = list(jobs)
        self.sent: list[dict[str, Any]] = []
        self.acked: list[tuple[dict[str, Any], str, str]] = []

    async def claim_ingest_job(self) -> dict[str, Any] | None:
        if not self._jobs:
            return None
        return self._jobs.pop(0)

    async def read_ontology_slice(self, unit: str) -> dict[str, Any]:
        return _SLICE

    async def read_unit_text(self, unit: str) -> dict[str, Any]:
        return {"atoms": [{"atom": "ex:atom-1", "text": "Ada knows Charles Babbage."}]}

    async def read_ontology_sample(self, scope: str) -> dict[str, Any]:
        return _SAMPLE

    async def read_document_receipt(self, document: str) -> dict[str, Any]:
        return _RECEIPT

    async def read_unit_bytes(self, unit_id: str) -> bytes:
        if unit_id == "page-1":
            return _PAGE_BYTES
        if unit_id == "figure-2":
            return _FIGURE_BYTES
        raise KeyError(unit_id)

    async def source_ingest(self, batch: dict[str, Any]) -> dict[str, Any]:
        self.sent.append(batch)
        return {"accepted": True}

    async def acknowledge_ingest_job(
        self, job: dict[str, Any], outcome: str, detail: str = ""
    ) -> None:
        self.acked.append((job, outcome, detail))


class ServedOcr:
    """The R908 OCR extractor: one region of text per unit."""

    async def extract(self, image: bytes, media_type: str) -> list[OcrRegion]:
        text = "Page text" if image == _PAGE_BYTES else "Figure caption"
        return [OcrRegion(text=text, x=0, y=0, width=10, height=2)]


async def _model(rendered: str) -> list[dict[str, Any]]:
    """The injected language-model call: facts for the slice, classes for
    the sample; the worker holds no model name of its own."""
    if rendered.startswith("Extraction prompt"):
        return [
            {
                "subject": "ex:Ada",
                "predicate": "ex:knows",
                "object": "ex:Charles",
                "confidence": 0.9,
                "evidence": {"source_ref": "ex:atom-1", "start": 0, "end": 25},
            }
        ]
    return [
        {"kind": "class", "iri": "ex:Person", "label": "Person"},
        {
            "kind": "property",
            "iri": "ex:knows",
            "domain": "ex:Person",
            "range": "ex:Person",
        },
    ]


@pytest.mark.spec("SCION-SOURCE-INGEST-R921.6")
async def test_worker_records_each_batch_body_it_sends() -> None:
    engine = ServedEngine(_JOBS)
    assert isinstance(engine, IngestEngine)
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
        ingest=IngestJobs(engine=engine, model=_model, ocr=ServedOcr()),
    )
    assert await worker.run_once() is True

    # The worker recorded the exact body of every batch it sent: one facts
    # batch, one proposals batch and one derived_fragments batch, in the
    # order the engine queued them.
    recorded = json.loads(RECORDED.read_text())
    assert engine.sent == recorded["batches"]
    kinds = [batch["kind"] for batch in engine.sent]
    assert kinds == ["facts", "proposals", "derived_fragments"]

    # The facts batch carries the extraction provenance and cited facts;
    # the proposals batch names the sample; the derived batch names the
    # document and one item per listed unit.
    facts = engine.sent[0]["extension"]["facts"]
    assert facts["header"]["admission"] == "ontology"
    assert facts["header"]["provenance"]["slice_digest"] == "slice-digest-0123"
    assert facts["facts"][0]["evidence"] == {
        "source_ref": "ex:atom-1",
        "start": 0,
        "end": 25,
    }
    proposals = engine.sent[1]["extension"]["proposals"]
    assert proposals["sample_id"] == "sample-1"
    derived = engine.sent[2]["extension"]["derived_fragments"]
    assert derived["document_id"] == "doc-1"
    assert len(derived["items"]) == 2

    # Every claimed job was acked after its body returned.
    assert [(job["kind"], outcome) for job, outcome, _ in engine.acked] == [
        ("Extraction", "succeeded"),
        ("Induction", "succeeded"),
        ("Derived", "succeeded"),
    ]

    # A second run produces the same recording: the batch bodies are
    # deterministic, so the engine can commit them as its fixture.
    second = ServedEngine(_JOBS)
    replay = ConnectorWorker(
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
        ingest=IngestJobs(engine=second, model=_model, ocr=ServedOcr()),
    )
    assert await replay.run_once() is True
    assert second.sent == recorded["batches"]
