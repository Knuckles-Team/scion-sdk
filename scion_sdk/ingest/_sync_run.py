"""Mutable per-run state of the declared source runner."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from scion_sdk.ingest.model import Entity, Relationship
from scion_sdk.manifest.sources import IngestSourceSpec

from ._sync_models import (
    MAX_REFUSAL_SAMPLES,
    LinkRefusalSample,
    SourceCheckpointState,
    record_digest,
)


@dataclass
class _Run:
    spec: IngestSourceSpec
    state: SourceCheckpointState
    version: int
    mode: str
    started: float
    pages: int = 0
    seen: int = 0
    submitted: int = 0
    unchanged: int = 0
    batches: list[str] = field(default_factory=list)
    pending: list[tuple[Entity, str]] = field(default_factory=list)
    pending_tool: str | None = None
    pending_edges: list[tuple[Entity | None, Relationship]] = field(
        default_factory=list
    )
    link_refusals: int = 0
    link_refusal_samples: list[LinkRefusalSample] = field(default_factory=list)
    cursor: str | None = None
    cursor_before: str | None = None
    unmapped: Counter[str] = field(default_factory=Counter)


def _note_refusal(run: _Run, record_id: str, code: str, contract: str) -> None:
    """Count one refused link key and keep a bounded sample of the records."""
    run.link_refusals += 1
    if len(run.link_refusal_samples) < MAX_REFUSAL_SAMPLES:
        run.link_refusal_samples.append(
            LinkRefusalSample(record_id=record_id, code=code, contract=contract)
        )


def _is_unchanged(
    run: _Run, record_id: str, *, cursor: str | None, record: Any
) -> bool:
    spec = run.spec
    if (
        spec.incremental
        and run.mode != "full"
        and cursor is not None
        and run.state.cursor is not None
        and cursor <= run.state.cursor
    ):
        return True
    return run.state.digests.get(record_id) == record_digest(record)
