"""A source checkpoint is one explicit machine; its cursor never passes a committed record (SCION-SOURCE-INGEST-R929)."""

from __future__ import annotations

import itertools
from typing import Any

import pytest
from test_source_sync import ITEMS, _Checkpoints, _Ingest, _runner, _Session, _spec

from scion_sdk.ingest._sync_models import (
    CHECKPOINT_EVENTS,
    CheckpointState,
    SourceCheckpointState,
    SourceSyncError,
    SyncState,
    transition_checkpoint,
)
from scion_sdk.ingest.source_sync import KvSourceCheckpoints, SyncBudget

TARGET = {
    "batch_committed": CheckpointState.RUNNING,
    "sync_completed": CheckpointState.COMPLETED,
    "sync_partial": CheckpointState.PARTIAL,
    "sync_failed": CheckpointState.FAILED,
    "reset": CheckpointState.NEVER,
}


def _checkpoint(state: CheckpointState) -> SourceCheckpointState:
    return SourceCheckpointState(
        connector="c",
        source_id="s",
        state=state,
        cursor="2026-01-02",
        digests={"1": "d1", "2": "d2"},
        records=2,
    )


@pytest.mark.parametrize(
    ("state", "event"), list(itertools.product(CheckpointState, CHECKPOINT_EVENTS))
)
@pytest.mark.spec("SCION-SOURCE-INGEST-R929")
def test_every_event_from_every_state_is_defined(
    state: CheckpointState, event: str
) -> None:
    after = transition_checkpoint(_checkpoint(state), event, cursor="2026-01-04")
    assert after.state is TARGET[event]


@pytest.mark.spec("SCION-SOURCE-INGEST-R929")
def test_an_event_outside_the_table_is_refused() -> None:
    with pytest.raises(SourceSyncError) as refused:
        transition_checkpoint(_checkpoint(CheckpointState.NEVER), "finish")
    assert refused.value.reason == "checkpoint_transition_refused"


@pytest.mark.spec("SCION-SOURCE-INGEST-R929")
def test_partial_and_failed_keep_the_previous_cursor_and_reset_clears_it() -> None:
    start = _checkpoint(CheckpointState.RUNNING)
    for event in ("sync_partial", "sync_failed", "sync_completed"):
        after = transition_checkpoint(start, event)
        assert (after.cursor, after.digests, after.records) == (
            start.cursor,
            start.digests,
            start.records,
        )
    cleared = transition_checkpoint(start, "reset")
    assert (cleared.cursor, cleared.digests, cleared.records) == (None, {}, 0)


@pytest.mark.spec("SCION-SOURCE-INGEST-R929")
def test_the_report_states_are_checkpoint_states() -> None:
    from typing import get_args

    assert {CheckpointState(state) for state in get_args(SyncState)} <= set(
        CheckpointState
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R929")
def test_an_unknown_state_is_not_a_checkpoint() -> None:
    with pytest.raises(ValueError):
        SourceCheckpointState.model_validate(
            {"connector": "c", "source_id": "s", "state": "paused"}
        )


@pytest.mark.spec("SCION-SOURCE-INGEST-R929")
async def test_a_stored_checkpoint_with_an_unknown_state_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from medulla.generated import storage

    stored = (
        _checkpoint(CheckpointState.NEVER)
        .model_dump_json()
        .replace('"never"', '"paused"')
    )

    class Entry:
        value = stored.encode()
        version = 3

    async def send(client: Any, request: Any) -> Any:
        return None

    monkeypatch.setattr(storage, "send_kv_get", send)
    monkeypatch.setattr(storage, "decode_kv_get", lambda _response: Entry())
    with pytest.raises(SourceSyncError) as refused:
        await KvSourceCheckpoints(object()).load("c", "s")
    assert refused.value.reason == "checkpoint_state_unknown"


@pytest.mark.spec("SCION-SOURCE-INGEST-R929.1")
def test_the_cursor_moves_only_on_a_committed_batch_or_a_reset() -> None:
    """Bounded exhaustive check of `sync/cursor_never_passes_uncommitted` over the table.

    Over every event sequence up to length 5, the cursor after an event equals the
    cursor before it unless the event is `batch_committed` (which names the committed
    position) or `reset` (which clears it).
    """
    frontier = [_checkpoint(CheckpointState.NEVER)]
    for _ in range(5):
        grown = []
        for before in frontier:
            for event in CHECKPOINT_EVENTS:
                after = transition_checkpoint(before, event, cursor="2026-01-09")
                if event not in {"batch_committed", "reset"}:
                    assert (after.cursor, after.digests) == (
                        before.cursor,
                        before.digests,
                    )
                grown.append(after)
        frontier = list({c.model_dump_json(): c for c in grown}.values())


@pytest.mark.spec("SCION-SOURCE-INGEST-R929.1")
async def test_a_partial_run_stores_only_the_cursor_of_what_it_committed() -> None:
    checkpoints = _Checkpoints()
    report = await _runner(
        _Session(ITEMS), _Ingest(), checkpoints, budget=SyncBudget(max_pages=1)
    ).sync(_spec())
    stored, _ = await checkpoints.load("fixture-mcp", "items")
    assert report.state == "partial" and stored.state is CheckpointState.PARTIAL
    committed = ITEMS[: report.submitted]
    assert stored.cursor == max(item["updated"] for item in committed)
    assert set(stored.digests) == {str(item["id"]) for item in committed}
