"""The one generated ``SourceIngest`` channel.

Sends an exact generated request, checks that the receipt binds it, and reads
the durable ``SourceIngestStatus``. The bundled medulla sink and the
knowledge-ingest transport both use it.
"""

from __future__ import annotations

from typing import Any

from medulla.generated.ingestion import (
    SourceIngestStatusRequest,
    send_source_ingest,
    send_source_ingest_status,
)
from medulla.generated.source_ingestion import (
    ReplayDisposition,
    SourceIngestionAccepted,
    SourceIngestionReceipt,
    SourceIngestionRequest,
    SourceIngestStatus,
)

from scion_sdk.ingest.errors import SourceQuarantinedError

__all__ = ["SourceIngestChannel"]


def _validate_source_receipt(
    request: SourceIngestionRequest, receipt: SourceIngestionReceipt, digest: str
) -> None:
    if (
        receipt.batch_digest != digest
        or receipt.accepted_checkpoint != request.provider_checkpoint
        or receipt.mode != request.mode
        or receipt.content_hash != request.provider_checkpoint.content_hash
    ):
        raise ValueError("SourceIngest receipt does not bind the request")


class SourceIngestChannel:
    """Generated ``SourceIngest`` and ``SourceIngestStatus`` over one client."""

    def __init__(self, client: Any) -> None:
        if client is None:
            raise ValueError("a SourceIngest channel requires a verified client")
        self._client = client

    async def submit(self, request: SourceIngestionRequest) -> SourceIngestionReceipt:
        """Commit one exact generated request; the receipt must bind it."""
        # The caller retains the generated model and its nested mutable values.
        # Bind both the wire body and receipt to one independent validated snapshot.
        request = SourceIngestionRequest.model_validate(
            request.model_dump(mode="python")
        )
        digest = request.canonical_digest()
        outcome = await send_source_ingest(
            self._client,
            {"request": request.model_dump(mode="json", exclude_none=True)},
            idempotency_key=f"source-ingest:{request.connector}:{digest}",
        )
        if not isinstance(outcome, SourceIngestionAccepted):
            held = outcome.receipt
            raise SourceQuarantinedError(
                reason=held.reason.value,
                rule_id=held.rule_id,
                replayable=held.replay is ReplayDisposition.REPLAYABLE,
                evidence_ref=held.restricted_evidence_ref,
            )
        receipt = outcome.receipt
        _validate_source_receipt(request, receipt, digest)
        return receipt

    async def source_status(self, connector: str, stream: str) -> SourceIngestStatus:
        """Read the sole durable checkpoint; it must name the requested stream."""
        request = SourceIngestStatusRequest(connector=connector, stream=stream)
        status = await send_source_ingest_status(self._client, request)
        if status.connector != connector or status.stream != stream:
            raise ValueError("SourceIngest status does not bind the requested stream")
        if (
            status.accepted_checkpoint is not None
            and status.accepted_checkpoint.stream != stream
        ):
            raise ValueError(
                "SourceIngest checkpoint does not bind the requested stream"
            )
        return status
