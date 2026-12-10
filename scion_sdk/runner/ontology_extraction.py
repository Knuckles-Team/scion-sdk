"""Ontology-guided extraction by the SDK worker (SCION-SOURCE-INGEST-R921).

The worker reads the ontology slice the engine admits, asks the language
model for facts that cite their source, and sends them as ``facts``
batches. The language model call stays in the worker — it is an injected
callable, so this module holds no model name; validation, reasoning and
admission stay in the engine.

The prompt holds the labels, comments and shape constraints of the
:class:`OntologySlice` (and nothing else of the ontology) and the unit's own
source text, the :class:`UnitText` atoms the engine serves, each under its
atom id. The batch is a
``SourceIngest`` of kind ``facts`` whose extension carries the batch header
(admission mode ``ontology``, the extraction provenance, the drain id and
the staging target) beside the extracted facts, with no leading header
element among the facts. ``prompt_digest`` is the SHA-256 hex of the
rendered prompt and ``slice_digest`` the digest the engine returned.

Every claim cites its atom and span in the engine's ``ExtractedFact`` shape:
``evidence`` names one of the unit's atoms as ``source_ref`` and a character
span ``start < end`` inside that atom's text. A fact that is not a mapping,
or whose evidence does not lie inside a served atom, is not sent. A unit the
engine serves no text for refuses with :data:`EXTRACTION_UNIT_EMPTY` before
any model call. The engine codes ``EXTRACTION_PROVENANCE_MISSING`` and
``ONTOLOGY_NOT_ADMITTED`` surface as typed outcomes, and a refused batch
is never resent unchanged.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

__all__ = [
    "EXTRACTION_PROVENANCE_MISSING",
    "EXTRACTION_UNIT_EMPTY",
    "ONTOLOGY_NOT_ADMITTED",
    "EngineRefusal",
    "ExtractionOutcome",
    "OntologySlice",
    "UnitText",
    "extract_facts",
    "render_prompt",
]

#: The engine's admission code for a batch whose provenance is missing.
EXTRACTION_PROVENANCE_MISSING = "EXTRACTION_PROVENANCE_MISSING"
#: The engine's refusal when the ontology was never admitted.
ONTOLOGY_NOT_ADMITTED = "ONTOLOGY_NOT_ADMITTED"

#: The worker's outcome when the engine served no source text for the unit.
EXTRACTION_UNIT_EMPTY = "EXTRACTION_UNIT_EMPTY"

ADMISSION_ONTOLOGY = "ontology"


class EngineRefusal(Exception):
    """The engine refused a call with one of its closed codes."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class SourceIngestSender(Protocol):
    """The engine client's ``source_ingest``: one batch in, its reply out."""

    async def source_ingest(self, batch: Mapping[str, Any]) -> Mapping[str, Any]:
        """Send one exact batch body; raise :class:`EngineRefusal` on a code."""
        ...


#: The injected language-model call: the rendered prompt in, the facts it
#: extracted out. The worker holds no model name of its own.
ModelCall = Callable[[str], Awaitable[Sequence[Mapping[str, Any]]]]


@dataclass(frozen=True)
class OntologySlice:
    """The ontology slice the engine admits for one unit.

    Attributes:
        labels: Each admitted term's label, in the engine's order.
        comments: Each admitted term's comment, in the engine's order.
        shape_constraints: The slice's shape constraint texts.
        slice_digest: The digest the engine returned for this slice; the
            batch cites it unchanged.
    """

    labels: tuple[tuple[str, str], ...]
    comments: tuple[tuple[str, str], ...]
    shape_constraints: tuple[str, ...]
    slice_digest: str

    @classmethod
    def from_engine(cls, document: Mapping[str, Any]) -> OntologySlice:
        """Read the slice the engine returned for one unit."""
        digest = document.get("slice_digest")
        if not isinstance(digest, str) or not digest:
            raise EngineRefusal(ONTOLOGY_NOT_ADMITTED)
        return cls(
            labels=_pairs(document.get("labels")),
            comments=_pairs(document.get("comments")),
            shape_constraints=_texts(document.get("shape_constraints")),
            slice_digest=digest,
        )


def _pairs(value: Any) -> tuple[tuple[str, str], ...]:
    if value is None:
        return ()
    if not isinstance(value, Mapping):
        raise EngineRefusal(ONTOLOGY_NOT_ADMITTED)
    return tuple((str(term), str(label)) for term, label in value.items())


def _texts(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise EngineRefusal(ONTOLOGY_NOT_ADMITTED)
    return tuple(str(item) for item in value)


@dataclass(frozen=True)
class UnitText:
    """The source text of one unit: its atoms, as the engine serves them.

    Attributes:
        unit: The unit id the extraction job names.
        atoms: ``(atom id, text)`` pairs in the engine's order.
    """

    unit: str
    atoms: tuple[tuple[str, str], ...]

    @classmethod
    def from_engine(cls, unit: str, document: Mapping[str, Any]) -> UnitText:
        """Read the atoms the engine served; an entry without text is skipped."""
        entries = document.get("atoms", ())
        if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
            return cls(unit=unit, atoms=())
        atoms = tuple(
            (entry["atom"], entry["text"])
            for entry in entries
            if isinstance(entry, Mapping)
            and isinstance(entry.get("atom"), str)
            and isinstance(entry.get("text"), str)
            and entry["atom"]
            and entry["text"]
        )
        return cls(unit=unit, atoms=atoms)


@dataclass(frozen=True)
class ExtractionOutcome:
    """What one ``extract_facts`` call produced.

    Attributes:
        batch: The exact body of the batch it sent, or ``None`` when nothing
            was sent.
        refusal: The typed outcome code when the batch was refused or never
            built, else empty.
        facts: The facts the batch carried (each citing its atom and span).
    """

    batch: Mapping[str, Any] | None = None
    refusal: str = ""
    facts: tuple[Mapping[str, Any], ...] = ()


def render_prompt(slice: OntologySlice, unit: UnitText) -> str:
    """The rendered prompt: the slice's labels, comments and shapes, then the
    unit's atoms the facts must cite."""
    lines = ["Extraction prompt built from the admitted ontology slice:"]
    lines.append("Labels:")
    lines.extend(f"- {term}: {label}" for term, label in slice.labels)
    lines.append("Comments:")
    lines.extend(f"- {term}: {comment}" for term, comment in slice.comments)
    lines.append("Shape constraints:")
    lines.extend(f"- {constraint}" for constraint in slice.shape_constraints)
    lines.append(f"Source text of unit {unit.unit}, one atom per block:")
    for atom, text in unit.atoms:
        lines.append(f"[atom {atom}]")
        lines.append(text)
    lines.append(
        "Return facts as subject, predicate, object and confidence, each with "
        "evidence {source_ref: the atom id, start, end}: the character span of "
        "that atom's text the fact was read from."
    )
    return "\n".join(lines) + "\n"


def _prompt_digest(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()


def _cites_an_atom(fact: Mapping[str, Any], texts: Mapping[str, str]) -> bool:
    evidence = fact.get("evidence")
    if not isinstance(evidence, Mapping):
        return False
    source_ref = evidence.get("source_ref")
    start, end = evidence.get("start"), evidence.get("end")
    if not isinstance(source_ref, str) or source_ref not in texts:
        return False
    if not isinstance(start, int) or not isinstance(end, int):
        return False
    text = texts[source_ref]
    return 0 <= start < end <= len(text)


def _cited_facts(
    model_facts: Sequence[Any], unit: UnitText
) -> tuple[Mapping[str, Any], ...]:
    """The facts the model returned that cite a span of one of the unit's atoms.

    Model output is untrusted: an entry that is not a mapping, or whose
    evidence does not lie inside a served atom, is not sent.
    """
    texts = dict(unit.atoms)
    return tuple(
        dict(fact)
        for fact in model_facts
        if isinstance(fact, Mapping) and _cites_an_atom(fact, texts)
    )


async def extract_facts(
    *,
    connector: str,
    ontology_slice: OntologySlice,
    unit: UnitText,
    model: ModelCall,
    send: SourceIngestSender,
    extractor: str,
    model_id: str,
    model_revision: str,
    drain_id: str = "",
    staging: str = "",
) -> ExtractionOutcome:
    """Extract one unit's facts under the admitted slice and send them.

    The prompt holds the slice and the unit's atoms; the batch carries the extraction
    provenance (extractor, model identity, prompt digest, slice digest),
    the drain id and the staging target. A missing provenance refuses with
    :data:`EXTRACTION_PROVENANCE_MISSING` without a send; an engine refusal
    surfaces as a typed outcome and the batch is never resent unchanged.
    """
    if not (extractor and model_id and model_revision):
        return ExtractionOutcome(refusal=EXTRACTION_PROVENANCE_MISSING)
    if not unit.atoms:
        return ExtractionOutcome(refusal=EXTRACTION_UNIT_EMPTY)
    prompt = render_prompt(ontology_slice, unit)
    try:
        model_facts = await model(prompt)
    except EngineRefusal as exc:
        return ExtractionOutcome(refusal=exc.code)
    facts = _cited_facts(model_facts, unit)
    batch: Mapping[str, Any] = {
        "kind": "facts",
        "connector": connector,
        "extension": {
            "facts": {
                "header": {
                    "admission": ADMISSION_ONTOLOGY,
                    "provenance": {
                        "extractor": extractor,
                        "model_id": model_id,
                        "model_revision": model_revision,
                        "prompt_digest": _prompt_digest(prompt),
                        "slice_digest": ontology_slice.slice_digest,
                    },
                    "drain_id": drain_id,
                    "staging": staging,
                },
                "facts": [dict(fact) for fact in facts],
            }
        },
    }
    try:
        await send.source_ingest(batch)
    except EngineRefusal as exc:
        return ExtractionOutcome(batch=batch, refusal=exc.code, facts=facts)
    return ExtractionOutcome(batch=batch, facts=facts)
