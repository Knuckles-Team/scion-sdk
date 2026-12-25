"""Commit typed change sets through an medulla ingest transport.

Each submission reads the stream's durable checkpoint, builds one generated
``SourceIngestionRequest`` that expects exactly that checkpoint, and commits it.
Submissions for one stream are serialized in this process; a race with another
process re-reads and rebuilds cursorless submissions within a bounded budget.
A source page instead reports the conflict for the caller to re-read.

The transport's client belongs to one event loop. Async callers on any loop and
synchronous callers on any other thread run the commit on that loop.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
from typing import TypeVar

from medulla.generated.source_ingestion import (
    SourceIngestionReceipt,
    SourceIngestionRequest,
    SourceIngestStatus,
)
from pydantic import Field

from scion_sdk.ingest._service_support import (
    _guard,
    _require_rebuildable,
    _running_loop,
    _validate_status,
)
from scion_sdk.ingest.contract import _write_refusal, require_accepted
from scion_sdk.ingest.errors import (
    IngestConflictError,
    IngestError,
    IngestUnavailableError,
)
from scion_sdk.ingest.model import ChangeSet, Entity, IngestBinding
from scion_sdk.ingest.records import media_entity
from scion_sdk.ingest.request import build_request
from scion_sdk.ingest.transport import IngestTransport
from scion_sdk.ingest.unmapped import count_unmapped, note_mistyped

__all__ = [
    "DEFAULT_ATTEMPTS",
    "DEFAULT_SYNC_TIMEOUT_S",
    "IngestReceipt",
    "KnowledgeIngest",
]

DEFAULT_ATTEMPTS = 3
DEFAULT_SYNC_TIMEOUT_S = 30.0
_MESSAGE_LIMIT = 300
_T = TypeVar("_T")


class IngestReceipt(SourceIngestionReceipt):
    """A receipt of a batch that sent fields the pack does not declare.

    ``unmapped_fields`` counts records by ``Type.field``; it is not part of the
    engine's receipt and is left out of a dump.
    """

    unmapped_fields: dict[str, int] = Field(default_factory=dict, exclude=True)


class KnowledgeIngest:
    """The process's knowledge-ingest service over one transport.

    Args:
        transport: The medulla transport (see
            :class:`~scion_sdk.ingest.transport.MedullaIngestTransport`).
        loop: The loop the transport's client runs on; ``None`` when the
            transport is used only from its caller's own loop.
        sync_timeout_s: Bound on :meth:`submit_blocking`.
        attempts: Checkpoint-race attempts before ``IngestConflictError``.
    """

    def __init__(
        self,
        transport: IngestTransport,
        *,
        loop: asyncio.AbstractEventLoop | None = None,
        sync_timeout_s: float = DEFAULT_SYNC_TIMEOUT_S,
        attempts: int = DEFAULT_ATTEMPTS,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self._transport = transport
        self._loop = loop
        self._sync_timeout_s = sync_timeout_s
        self._attempts = attempts
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    async def submit(
        self, binding: IngestBinding, changes: ChangeSet
    ) -> SourceIngestionReceipt:
        """Commit ``changes`` for ``binding``; the receipt is returned after commit.

        Raises:
            IngestError: the change set is malformed or medulla refused it.
            IngestConflictError: the checkpoint kept moving.
        """
        call = self._commit(binding, changes)
        loop = self._loop
        if loop is None or loop is _running_loop():
            return await call
        future = asyncio.run_coroutine_threadsafe(call, loop)
        return await asyncio.wrap_future(future)

    async def source_status(self, binding: IngestBinding) -> SourceIngestStatus:
        """Read the bound stream's status without advancing its checkpoint."""
        call = _guard(self._transport.source_status(binding.connector, binding.stream))
        loop = self._loop
        if loop is None or loop is _running_loop():
            status = await call
        else:
            future = asyncio.run_coroutine_threadsafe(call, loop)
            status = await asyncio.wrap_future(future)
        _validate_status(binding, status)
        return status

    async def accepted_cursor(self, binding: IngestBinding) -> str | None:
        """The provider cursor stored in the stream's durable accepted checkpoint.

        ``None`` before the first accepted submission, or when the accepted
        checkpoint carries no cursor.
        """
        status = await self.source_status(binding)
        checkpoint = status.accepted_checkpoint
        if checkpoint is None:
            return None
        if not isinstance(checkpoint.position, dict):
            raise IngestError("accepted checkpoint does not match the requested stream")
        cursor = checkpoint.position.get("cursor")
        if cursor is not None and not isinstance(cursor, str):
            raise IngestError("accepted checkpoint cursor must be a string")
        return cursor

    def submit_blocking(
        self, binding: IngestBinding, changes: ChangeSet
    ) -> SourceIngestionReceipt:
        """Commit from synchronous code on a thread other than the engine loop's.

        Raises:
            IngestUnavailableError: there is no engine loop to run on, or this
                thread is that loop's own thread.
            IngestError: as :meth:`submit`, or the commit timed out.
        """
        loop = self._loop
        if loop is None or loop.is_closed():
            raise IngestUnavailableError("no engine loop a synchronous ingest can use")
        if loop is _running_loop():
            raise IngestUnavailableError(
                "synchronous ingest cannot run on the engine loop's own thread"
            )
        return self._wait(
            asyncio.run_coroutine_threadsafe(self._commit(binding, changes), loop)
        )

    def _wait(
        self, future: concurrent.futures.Future[SourceIngestionReceipt]
    ) -> SourceIngestionReceipt:
        try:
            return future.result(timeout=self._sync_timeout_s)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            raise IngestError("the change set commit timed out") from exc

    async def _commit(
        self, binding: IngestBinding, changes: ChangeSet
    ) -> SourceIngestionReceipt:
        media = await _guard(self._store_media(binding, changes))
        key = (binding.connector, binding.stream)
        async with self._locks.setdefault(key, asyncio.Lock()):
            return await self._retrying(binding, changes, media)

    async def _retrying(
        self, binding: IngestBinding, changes: ChangeSet, media: tuple[Entity, ...]
    ) -> SourceIngestionReceipt:
        for _ in range(self._attempts):
            try:
                return await self._attempt(binding, changes, media)
            except IngestConflictError as conflict:
                _require_rebuildable(changes, conflict)
        raise IngestConflictError(
            f"stream {binding.stream!r} checkpoint moved {self._attempts} times"
        )

    async def _attempt(
        self, binding: IngestBinding, changes: ChangeSet, media: tuple[Entity, ...]
    ) -> SourceIngestionReceipt:
        await _guard(require_accepted(self._transport, binding))
        status = await _guard(
            self._transport.source_status(binding.connector, binding.stream)
        )
        _validate_status(binding, status)
        request = build_request(
            binding,
            changes,
            previous=status.accepted_checkpoint,
            extra_entities=media,
        )
        sent = [
            (record.mapping_reference.rsplit("/", 1)[-1], record.payload)
            for record in request.records
        ]
        unmapped = count_unmapped(binding.connector, sent)
        note_mistyped(binding.connector, sent)
        receipt = await _guard(self._write(binding, request))
        if not unmapped:
            return receipt
        return IngestReceipt.model_construct(
            **{**dict(receipt), "unmapped_fields": unmapped}
        )

    async def _write(
        self, binding: IngestBinding, request: SourceIngestionRequest
    ) -> SourceIngestionReceipt:
        try:
            return await self._transport.submit(request)
        except RuntimeError as error:
            refusal = _write_refusal(binding, error)
            if refusal is None:
                raise
            raise refusal from error

    async def _store_media(
        self, binding: IngestBinding, changes: ChangeSet
    ) -> tuple[Entity, ...]:
        stored = []
        for asset in changes.media:
            if not asset.data:
                raise IngestError("a media asset has no bytes")
            digest = await self._transport.store_blob(asset.data)
            stored.append(media_entity(binding, asset, digest))
        return tuple(stored)
