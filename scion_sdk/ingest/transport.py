"""The transport knowledge ingest commits through.

``MedullaIngestTransport`` wraps the shared
:class:`~scion_sdk.ingest.channel.SourceIngestChannel` and marks
checkpoint races as retryable. Media bytes are stored through the verified
client's own ``blob`` convenience, which drives the generated chunked-upload
protocol (``BlobBegin``/``BlobChunkPut``/``BlobCommit``) in one call.
"""

from __future__ import annotations

from typing import Any, Protocol, cast, runtime_checkable

from medulla.client import EngineResponseError
from medulla.generated.source_ingestion import (
    SourceIngestionReceipt,
    SourceIngestionRequest,
    SourceIngestStatus,
)

from scion_sdk.ingest.channel import SourceIngestChannel
from scion_sdk.ingest.contract import AcceptedContract
from scion_sdk.ingest.errors import (
    ContractNotAcceptedError,
    IngestConflictError,
    IngestError,
)

__all__ = ["IngestTransport", "MedullaIngestTransport"]

_CONFLICT_MARKER = "CONFLICT"
#: The one refusal of ``ConnectorPack.Status`` that leaves the check undone: the
#: plain ingest identity does not hold this scope. Any other refusal is an error.
_NO_PACK_READ = (
    "ACCESS_DENIED",
    "verified request context lacks required scope 'agent:pack-read'",
)


@runtime_checkable
class IngestTransport(Protocol):
    """What the ingest facade needs from medulla."""

    async def submit(self, request: SourceIngestionRequest) -> SourceIngestionReceipt:
        """Commit one request; raise ``IngestConflictError`` on a checkpoint race."""
        ...

    async def source_status(self, connector: str, stream: str) -> SourceIngestStatus:
        """The durable checkpoint for one stream."""
        ...

    async def store_blob(self, data: bytes) -> str:
        """Store bytes content-addressed; return the digest."""
        ...


class MedullaIngestTransport:
    """The ingest transport over a verified medulla client.

    Implements :class:`IngestTransport` for everything the generated client
    exposes -- ``submit`` and ``source_status`` over the shared
    :class:`~scion_sdk.ingest.channel.SourceIngestChannel`, and
    ``store_blob`` over the client's own ``blob`` convenience (see
    ``store_blob``).
    """

    def __init__(self, client: Any, *, tenant_id: str = "") -> None:
        self._channel = SourceIngestChannel(client)
        self._client = client
        self._tenant_id = tenant_id

    async def accepted_contract(self, connector: str) -> AcceptedContract | None:
        """The connector pack head the engine accepted, from ``ConnectorPack.Status``."""
        from medulla.connector_pack import ConnectorPackClient

        if not self._tenant_id:
            raise IngestError("a contract check needs the transport's tenant_id")
        try:
            status = await ConnectorPackClient(self._client).status(
                tenant_id=self._tenant_id, connector=connector
            )
        except EngineResponseError as refusal:
            if refusal.code == "PACK_RECORD_UNDECODABLE":
                raise ContractNotAcceptedError(
                    f"contract_not_accepted: {refusal.code}: an older engine stored "
                    f"the accepted pack of {connector}; import the pack again after "
                    "the upgrade with `connector-sync --config <runner.yaml> --once`, "
                    "or let arbora onboard the connector again"
                ) from refusal
            if (refusal.code, refusal.detail) != _NO_PACK_READ:
                raise
            return AcceptedContract(version="", not_checked=str(refusal))
        if status.head is None:
            return None
        return AcceptedContract(
            version=str(status.head.server_package_version),
            revision=str(status.head.binding_revision),
        )

    async def submit(self, request: SourceIngestionRequest) -> SourceIngestionReceipt:
        """Commit ``request``; a checkpoint race becomes ``IngestConflictError``."""
        try:
            return await self._channel.submit(request)
        except RuntimeError as exc:
            if _CONFLICT_MARKER in str(exc).upper():
                raise IngestConflictError("the stream checkpoint moved") from exc
            raise

    async def source_status(self, connector: str, stream: str) -> SourceIngestStatus:
        """The durable checkpoint for one stream."""
        return await self._channel.source_status(connector, stream)

    async def store_blob(self, data: bytes) -> str:
        """Store ``data`` content-addressed; return its digest.

        Delegates to the verified client's ``blob.store`` convenience, which
        drives the generated chunked-upload protocol (``BlobBegin`` ->
        ``BlobChunkPut`` x N -> ``BlobCommit``) in one call and returns the
        committed manifest's stable content digest. Identical bytes always
        yield the same digest (the engine dedups on arrival).
        """
        digest = await self._client.blob.store(data)
        return cast(str, digest)
