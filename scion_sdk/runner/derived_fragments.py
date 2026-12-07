"""Derived text from the document's visual units (SCION-SOURCE-INGEST-R922).

When a receipt lists visual units for a document, the worker runs the OCR
extractor of SCION-SOURCE-INGEST-R908 on each unit and sends the text back
as ``derived_fragments`` batches: it adds no second reader. Every item
names its ``unit_id``, the model id, the model revision and the prompt
digest — the SHA-256 hex of the rendered prompt the unit's extraction ran
under. The engine codes ``DERIVED_DOCUMENT_UNKNOWN``,
``DERIVED_UNIT_UNKNOWN`` and ``DERIVED_PROVENANCE_MISSING`` surface as
typed outcomes, and a refused batch is never resent unchanged.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from scion_sdk.adapters.ocr_fragments import OcrExtractor, OcrRegion
from scion_sdk.runner.ontology_extraction import EngineRefusal, SourceIngestSender

__all__ = [
    "DERIVED_DOCUMENT_UNKNOWN",
    "DERIVED_PROVENANCE_MISSING",
    "DERIVED_UNIT_UNKNOWN",
    "DerivedOutcome",
    "render_unit_prompt",
    "send_derived",
]

#: The engine's refusal when the receipt names an unknown document.
DERIVED_DOCUMENT_UNKNOWN = "DERIVED_DOCUMENT_UNKNOWN"
#: The engine's refusal when the receipt names an unknown visual unit.
DERIVED_UNIT_UNKNOWN = "DERIVED_UNIT_UNKNOWN"
#: The engine's refusal when an item carries no model provenance.
DERIVED_PROVENANCE_MISSING = "DERIVED_PROVENANCE_MISSING"

#: Reads one visual unit's bytes from the engine by unit id.
UnitReader = Callable[[str], Awaitable[bytes]]


@dataclass(frozen=True)
class DerivedOutcome:
    """What one ``send_derived`` call produced.

    Attributes:
        batches: The exact bodies of the batches it sent, empty when nothing
            was sent.
        refusal: The typed outcome code when the work was refused, else
            empty.
    """

    batches: tuple[Mapping[str, Any], ...] = ()
    refusal: str = ""


def render_unit_prompt(unit_id: str, media_type: str, digest: str) -> str:
    """The rendered prompt one unit's derived text ran under.

    Deterministic and citable: the unit id, its media type and the digest
    of the bytes the extractor read. The item's ``prompt_digest`` is the
    SHA-256 hex of this text.
    """
    return f"derived text for unit {unit_id} ({media_type}) at {digest}\n"


def _prompt_digest(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()


def _units_of(receipt: Mapping[str, Any]) -> tuple[Mapping[str, Any], ...]:
    units = receipt.get("units")
    if not isinstance(units, Sequence) or isinstance(units, (str, bytes)):
        raise EngineRefusal(DERIVED_DOCUMENT_UNKNOWN)
    return tuple(units)  # type: ignore[arg-type]


async def send_derived(
    *,
    connector: str,
    receipt: Mapping[str, Any],
    read_unit: UnitReader,
    ocr: OcrExtractor,
    model_id: str,
    model_revision: str,
    send: SourceIngestSender,
) -> DerivedOutcome:
    """One derived item per listed visual unit, sent as ``derived_fragments``.

    The receipt names the document and its file digest; each unit's item
    carries the text the R908 OCR extractor read and the model provenance
    the item names. A missing provenance refuses with
    :data:`DERIVED_PROVENANCE_MISSING` without a send; an engine refusal
    surfaces as a typed outcome and the batch is never resent unchanged.
    """
    document_id = receipt.get("document_id")
    file_sha256 = receipt.get("file_sha256")
    if not isinstance(document_id, str) or not document_id:
        return DerivedOutcome(refusal=DERIVED_DOCUMENT_UNKNOWN)
    if not isinstance(file_sha256, str) or not file_sha256:
        return DerivedOutcome(refusal=DERIVED_DOCUMENT_UNKNOWN)
    if not (model_id and model_revision):
        return DerivedOutcome(refusal=DERIVED_PROVENANCE_MISSING)
    items: list[dict[str, Any]] = []
    try:
        for unit in _units_of(receipt):
            unit_id = unit.get("unit_id")
            media_type = unit.get("media_type", "image/octet-stream")
            if not isinstance(unit_id, str) or not unit_id:
                return DerivedOutcome(refusal=DERIVED_UNIT_UNKNOWN)
            data = await read_unit(unit_id)
            bytes_digest = hashlib.sha256(data).hexdigest()
            prompt = render_unit_prompt(unit_id, str(media_type), bytes_digest)
            regions: Sequence[OcrRegion] = await ocr.extract(data, str(media_type))
            text = "\n".join(region.text for region in regions if region.text.strip())
            items.append(
                {
                    "unit_id": unit_id,
                    "model_id": model_id,
                    "model_revision": model_revision,
                    "prompt_digest": _prompt_digest(prompt),
                    "text": text,
                }
            )
    except EngineRefusal as exc:
        return DerivedOutcome(refusal=exc.code)
    batch: Mapping[str, Any] = {
        "kind": "derived_fragments",
        "connector": connector,
        "extension": {
            "derived_fragments": {
                "document_id": document_id,
                "file_sha256": file_sha256,
                "items": items,
            }
        },
    }
    try:
        await send.source_ingest(batch)
    except EngineRefusal as exc:
        return DerivedOutcome(batches=(batch,), refusal=exc.code)
    return DerivedOutcome(batches=(batch,))
