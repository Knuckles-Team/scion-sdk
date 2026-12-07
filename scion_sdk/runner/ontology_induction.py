"""Ontology induction by the SDK worker (SCION-SOURCE-INGEST-R923).

When the worker claims an induction job it reads the stratified
``OntologySample`` the engine holds for the job scope, asks the injected
language-model callable what classes and properties the sample induces, and
sends the result as a ``proposals`` batch whose body names the ``sample_id``.
The engine judges the proposal; the worker holds no judgement of its own.

``SAMPLE_UNKNOWN`` and ``SOURCE_BATCH_KIND_MISMATCH`` surface as typed
outcomes, and a refused batch is never resent unchanged. The language model
call stays in the worker; validation, reasoning and admission stay in the
engine.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from scion_sdk.runner.ontology_extraction import (
    EngineRefusal,
    ModelCall,
    SourceIngestSender,
)

__all__ = [
    "SAMPLE_UNKNOWN",
    "SOURCE_BATCH_KIND_MISMATCH",
    "InductionOutcome",
    "OntologySample",
    "induce",
    "render_sample_prompt",
]

#: The engine's refusal when the job names an unknown sample.
SAMPLE_UNKNOWN = "SAMPLE_UNKNOWN"
#: The engine's refusal when a batch's kind does not match its queue.
SOURCE_BATCH_KIND_MISMATCH = "SOURCE_BATCH_KIND_MISMATCH"


@dataclass(frozen=True)
class OntologySample:
    """The stratified sample the engine holds for one induction scope.

    Attributes:
        sample_id: The sample's identity; the proposals batch names it.
        scope: The corpus scope the sample stratifies over.
        entries: The sampled atoms, each citing its source.
    """

    sample_id: str
    scope: str
    entries: tuple[Mapping[str, Any], ...]

    @classmethod
    def from_engine(cls, document: Mapping[str, Any]) -> OntologySample:
        """Read the sample the engine returned for the job scope.

        A document that names no sample is the engine's
        :data:`SAMPLE_UNKNOWN`, never a guess.
        """
        sample_id = document.get("sample_id")
        if not isinstance(sample_id, str) or not sample_id:
            raise EngineRefusal(SAMPLE_UNKNOWN)
        scope = document.get("scope", "")
        entries = document.get("entries", ())
        if not isinstance(entries, Sequence) or isinstance(entries, (str, bytes)):
            raise EngineRefusal(SAMPLE_UNKNOWN)
        return cls(
            sample_id=sample_id,
            scope=str(scope),
            entries=tuple(entry for entry in entries if isinstance(entry, Mapping)),
        )


@dataclass(frozen=True)
class InductionOutcome:
    """What one ``induce`` call produced.

    Attributes:
        batch: The exact body of the batch it sent, or ``None`` when nothing
            was sent.
        refusal: The typed outcome code when the work was refused, else
            empty.
        proposals: The proposals the batch carried.
    """

    batch: Mapping[str, Any] | None = None
    refusal: str = ""
    proposals: tuple[Mapping[str, Any], ...] = ()


def render_sample_prompt(sample: OntologySample) -> str:
    """The rendered prompt: the sample's scope, identity and entries only."""
    lines = [
        f"Induction prompt for sample {sample.sample_id} over scope {sample.scope}:",
    ]
    for entry in sample.entries:
        lines.append(f"- {entry}")
    return "\n".join(lines) + "\n"


async def induce(
    *,
    connector: str,
    sample: OntologySample,
    model: ModelCall,
    send: SourceIngestSender,
) -> InductionOutcome:
    """Induce classes and properties from ``sample`` and send them.

    The proposals batch names the sample; the engine judges it. An engine
    refusal surfaces as a typed outcome and the batch is never resent
    unchanged.
    """
    prompt = render_sample_prompt(sample)
    try:
        model_proposals = await model(prompt)
    except EngineRefusal as exc:
        return InductionOutcome(refusal=exc.code)
    proposals = tuple(
        dict(proposal) for proposal in model_proposals if isinstance(proposal, Mapping)
    )
    batch: Mapping[str, Any] = {
        "kind": "proposals",
        "connector": connector,
        "extension": {
            "proposals": {
                "sample_id": sample.sample_id,
                "proposals": [dict(proposal) for proposal in proposals],
            }
        },
    }
    try:
        await send.source_ingest(batch)
    except EngineRefusal as exc:
        return InductionOutcome(batch=batch, refusal=exc.code, proposals=proposals)
    return InductionOutcome(batch=batch, proposals=proposals)
