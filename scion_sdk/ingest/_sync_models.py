"""Errors, checkpoint state, budget and report models of the source runner."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from scion_sdk.ingest import source_budget as _budget
from scion_sdk.ingest.errors import IngestError
from scion_sdk.manifest.for_each import MAX_FAN_OUT

#: The KV namespace every source checkpoint lives in.
CHECKPOINT_NAMESPACE = "scion-sdk"


SyncState = Literal["completed", "partial", "failed"]


class CheckpointState(StrEnum):
    """The closed states of one source checkpoint (SCION-SOURCE-INGEST-R929)."""

    NEVER = "never"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class SourceSyncError(IngestError):
    """A sync refused or failed; ``reason`` is a stable machine code."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(f"{reason}: {message}")
        self.reason = reason


@runtime_checkable
class SourceSession(Protocol):
    """The tool calls a source sync needs from an MCP session."""

    async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """``tools/call``, returning the decoded result."""
        ...

    async def tool_is_read_only(self, name: str) -> bool:
        """Whether the server marks ``name`` read-only."""
        ...


class SourceCheckpointState(BaseModel):
    """The durable checkpoint of one source."""

    model_config = ConfigDict(extra="forbid")

    connector: str
    source_id: str
    cursor: str | None = None
    digests: dict[str, str] = Field(default_factory=dict)
    state: CheckpointState = CheckpointState.NEVER
    records: int = 0
    last_job_id: str | None = None
    last_report: dict[str, Any] | None = None


CHECKPOINT_EVENTS = (
    "batch_committed",
    "sync_completed",
    "sync_partial",
    "sync_failed",
    "reset",
)
_EVENT_TARGET = {
    "batch_committed": CheckpointState.RUNNING,
    "sync_completed": CheckpointState.COMPLETED,
    "sync_partial": CheckpointState.PARTIAL,
    "sync_failed": CheckpointState.FAILED,
    "reset": CheckpointState.NEVER,
}


def transition_checkpoint(
    checkpoint: SourceCheckpointState,
    event: str,
    *,
    cursor: str | None = None,
    digests: Mapping[str, str] | None = None,
    **fields: Any,
) -> SourceCheckpointState:
    """The one function that changes a checkpoint's state (SCION-SOURCE-INGEST-R929).

    ``batch_committed`` is the only event that moves the cursor and the digests, and
    it takes the position of a batch the engine already accepted. ``sync_completed``,
    ``sync_partial`` and ``sync_failed`` keep the committed cursor and digests, so a
    run that stopped short never leaves the cursor past an uncommitted record.
    ``reset`` clears the cursor and the digests. Any other event refuses
    ``checkpoint_transition_refused``; a move to the state the event names is legal
    from every state.
    """
    target = _EVENT_TARGET.get(event)
    if target is None:
        raise SourceSyncError(
            "checkpoint_transition_refused",
            f"no event {event!r} in the checkpoint table",
        )
    update: dict[str, Any] = {"state": target, **fields}
    if event == "batch_committed":
        update.update(cursor=cursor, digests=dict(digests or {}))
    elif event == "reset":
        update.update(cursor=None, digests={}, records=0)
    return checkpoint.model_copy(update=update)


#: How many refused-key records one report names; the count stays exact.
MAX_REFUSAL_SAMPLES = 20


class LinkRefusalSample(BaseModel):
    """One record whose link key was refused (SCION-SOURCE-INGEST-R926.3)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: str
    code: str
    contract: str


class SourceSyncReport(BaseModel):
    """What one sync run did. Holds no credential and no record payload."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    connector: str
    source_id: str
    mode: str
    state: SyncState
    pages: int = 0
    records_seen: int = 0
    submitted: int = 0
    unchanged: int = 0
    batch_digests: tuple[str, ...] = ()
    cursor_before: str | None = None
    cursor_after: str | None = None
    reason: str | None = None
    #: The engine's refusal code (for example ``UNKNOWN_MAPPING_REFERENCE``)
    #: when ``reason`` is ``ingest_refused``; never a payload.
    engine_code: str | None = None
    #: Link keys refused as malformed (``LINK_KEY_INVALID``); each refused edge is
    #: left out and the record keeps its other edges. Never silently dropped.
    link_refusals: int = 0
    #: The first records refused, at most ``MAX_REFUSAL_SAMPLES``.
    link_refusal_samples: tuple[LinkRefusalSample, ...] = ()
    #: Records by ``Type.field`` that sent a field the pack does not declare; the
    #: engine did not store it.
    unmapped_fields: dict[str, int] = Field(default_factory=dict)


@dataclass(frozen=True)
class SyncBudget:
    """Bounds of one run: pages, records, batch size, seconds, tool retries."""

    max_pages: int = 50
    max_records: int = 5_000
    batch_size: int = 200
    max_seconds: float = 120.0
    max_fan_out: int = MAX_FAN_OUT
    attempts: int = 3
    backoff_initial_seconds: float = 0.5
    backoff_max_seconds: float = 8.0

    def __post_init__(self) -> None:
        _budget._validate_budget(self)


def checkpoint_key(connector: str, source_id: str) -> str:
    """The KV key of one source checkpoint."""
    return f"ingest-source/{connector}/{source_id}"


def record_digest(record: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical JSON of one record."""
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


class KvSourceCheckpoints:
    """Source checkpoints in engine KV, compare-and-swap writes.

    ``shared`` chooses the scope of the rows. A host that keeps its checkpoints for its
    own identity passes ``False``; load and store always use the same scope.
    """

    def __init__(
        self,
        client: Any,
        *,
        namespace: str = CHECKPOINT_NAMESPACE,
        shared: bool = True,
    ) -> None:
        self._client = client
        self._namespace = namespace
        self._shared = shared

    async def load(
        self, connector: str, source_id: str
    ) -> tuple[SourceCheckpointState, int]:
        """The checkpoint and its KV version; version 0 when none is stored."""
        from medulla.generated import storage

        entry = storage.decode_kv_get(
            await storage.send_kv_get(
                self._client,
                {
                    "namespace": self._namespace,
                    "key": checkpoint_key(connector, source_id),
                    "shared": self._shared,
                },
            )
        )
        if entry is None:
            return SourceCheckpointState(connector=connector, source_id=source_id), 0
        try:
            state = SourceCheckpointState.model_validate_json(entry.value)
        except ValidationError:
            raise SourceSyncError(
                "checkpoint_state_unknown", "the stored source checkpoint is not valid"
            ) from None
        return state, entry.version

    async def store(self, state: SourceCheckpointState, version: int) -> int:
        """Swap in ``state`` if the stored version is still ``version``.

        Raises:
            SourceSyncError: ``checkpoint_conflict`` when another writer moved it.
        """
        from medulla.generated import storage

        outcome = storage.decode_kv_cas(
            await storage.send_kv_cas(
                self._client,
                {
                    "namespace": self._namespace,
                    "key": checkpoint_key(state.connector, state.source_id),
                    "expected_version": version,
                    "new": state.model_dump_json().encode("utf-8"),
                    "shared": self._shared,
                },
            )
        )
        if not outcome.swapped:
            raise SourceSyncError(
                "checkpoint_conflict", "another writer moved the source checkpoint"
            )
        return outcome.version
