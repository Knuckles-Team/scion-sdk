"""Derived text from the document's visual units (SCION-SOURCE-INGEST-R922).

Each listed visual unit becomes one derived item with model provenance,
sent as a ``derived_fragments`` batch through the R908 OCR extractor; the
worker adds no second reader.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from scion_sdk.adapters.ocr_fragments import OcrRegion
from scion_sdk.runner.derived_fragments import (
    DERIVED_DOCUMENT_UNKNOWN,
    DERIVED_PROVENANCE_MISSING,
    DERIVED_UNIT_UNKNOWN,
    DerivedOutcome,
    render_unit_prompt,
    send_derived,
)
from scion_sdk.runner.ontology_extraction import EngineRefusal

#: The receipt the engine returns for the document.
RECEIPT: dict[str, Any] = {
    "document_id": "doc-1",
    "file_sha256": "a" * 64,
    "units": [
        {"unit_id": "page-1", "media_type": "image/png"},
        {"unit_id": "figure-2", "media_type": "image/jpeg"},
    ],
}

_PAGE_BYTES = b"\x89PNG scanned page bytes"
_FIGURE_BYTES = b"\xff\xd8JPEG figure bytes"


class FakeUnitReader:
    """Reads one visual unit's bytes by unit id."""

    async def __call__(self, unit_id: str) -> bytes:
        if unit_id == "page-1":
            return _PAGE_BYTES
        if unit_id == "figure-2":
            return _FIGURE_BYTES
        raise EngineRefusal(DERIVED_UNIT_UNKNOWN)


class FakeOcr:
    """The R908 OCR extractor: one region of text per unit."""

    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str]] = []

    async def extract(self, image: bytes, media_type: str) -> list[OcrRegion]:
        self.calls.append((image, media_type))
        text = "Page text" if image == _PAGE_BYTES else "Figure caption"
        return [OcrRegion(text=text, x=0, y=0, width=10, height=2)]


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


@pytest.mark.spec("SCION-SOURCE-INGEST-R922")
@pytest.mark.spec("SCION-SOURCE-INGEST-R922.2")
async def test_each_listed_unit_becomes_one_derived_item() -> None:
    ocr = FakeOcr()
    sender = RecordingSender()
    outcome = await send_derived(
        connector="archivebox-api",
        receipt=RECEIPT,
        read_unit=FakeUnitReader(),
        ocr=ocr,
        model_id="model-x",
        model_revision="rev-1",
        send=sender,
    )
    assert isinstance(outcome, DerivedOutcome)
    assert outcome.refusal == ""
    assert outcome.batches == tuple(sender.sent)
    assert len(outcome.batches) == 1

    # The batch is a derived_fragments batch naming the document, its file
    # digest and one item per listed unit.
    batch = outcome.batches[0]
    assert batch["kind"] == "derived_fragments"
    body = batch["extension"]["derived_fragments"]
    assert body["document_id"] == "doc-1"
    assert body["file_sha256"] == "a" * 64
    assert len(body["items"]) == 2

    # Every item names its unit, the model identity and the prompt digest
    # of the rendered prompt the unit's extraction ran under.
    for unit_id, media_type, text in (
        ("page-1", "image/png", "Page text"),
        ("figure-2", "image/jpeg", "Figure caption"),
    ):
        item = next(entry for entry in body["items"] if entry["unit_id"] == unit_id)
        assert item["model_id"] == "model-x"
        assert item["model_revision"] == "rev-1"
        prompt = render_unit_prompt(
            unit_id,
            media_type,
            hashlib.sha256(
                _PAGE_BYTES if unit_id == "page-1" else _FIGURE_BYTES
            ).hexdigest(),
        )
        assert item["prompt_digest"] == hashlib.sha256(prompt.encode()).hexdigest()
        assert item["text"] == text

    # The R908 extractor ran on every listed unit; no second reader.
    assert ocr.calls == [(_PAGE_BYTES, "image/png"), (_FIGURE_BYTES, "image/jpeg")]

    # Missing model provenance refuses without a send.
    refused = await send_derived(
        connector="archivebox-api",
        receipt=RECEIPT,
        read_unit=FakeUnitReader(),
        ocr=ocr,
        model_id="",
        model_revision="rev-1",
        send=RecordingSender(),
    )
    assert refused.refusal == DERIVED_PROVENANCE_MISSING
    assert refused.batches == ()

    # A receipt naming no document refuses with the engine's code.
    unknown = await send_derived(
        connector="archivebox-api",
        receipt={"file_sha256": "a" * 64, "units": []},
        read_unit=FakeUnitReader(),
        ocr=ocr,
        model_id="model-x",
        model_revision="rev-1",
        send=RecordingSender(),
    )
    assert unknown.refusal == DERIVED_DOCUMENT_UNKNOWN

    # A unit without an identity refuses with the engine's code.
    unitless = await send_derived(
        connector="archivebox-api",
        receipt={
            "document_id": "doc-1",
            "file_sha256": "a" * 64,
            "units": [{"media_type": "image/png"}],
        },
        read_unit=FakeUnitReader(),
        ocr=ocr,
        model_id="model-x",
        model_revision="rev-1",
        send=RecordingSender(),
    )
    assert unitless.refusal == DERIVED_UNIT_UNKNOWN

    # An engine refusal on the send surfaces as a typed outcome; the batch
    # is never resent unchanged.
    sender_refused = RecordingSender(refusal=DERIVED_DOCUMENT_UNKNOWN)
    refused_send = await send_derived(
        connector="archivebox-api",
        receipt=RECEIPT,
        read_unit=FakeUnitReader(),
        ocr=ocr,
        model_id="model-x",
        model_revision="rev-1",
        send=sender_refused,
    )
    assert refused_send.refusal == DERIVED_DOCUMENT_UNKNOWN
    assert len(sender_refused.sent) == 1
