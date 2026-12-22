"""Shared in-memory ingest transport base for ingest tests.

The stand-in refuses what the real engine refuses; the answers are copied from
``test_ingest_accepted_pack_live.py``.
"""

from __future__ import annotations

from medulla.generated.source_ingestion import (
    SourceIngestionReceipt,
    SourceIngestionRequest,
    SourceIngestStatus,
)

from scion_sdk.ingest import AcceptedContract, ContractSource, IngestBinding
from scion_sdk.ingest.engine import INGEST_SCOPES
from scion_sdk.testing.sinks import InMemorySink

CONTRACT = ContractSource()
#: What the engine answers to an identity without the scope that reads a pack.
NO_PACK_READ = (
    "ACCESS_DENIED: verified request context lacks required scope 'agent:pack-read'"
)
#: What the engine answers to a write for a connector with no imported pack.
NO_PACK = "UNKNOWN_MAPPING_REFERENCE: connector has no imported pack"
#: The accepted head of the stand-in; a binding without a version fits it.
HELD = AcceptedContract(version="1")


def bind(connector: str, stream: str, **fields: object) -> IngestBinding:
    """A binding under the accepted test contract."""
    return CONTRACT.bind(connector, stream, **fields)  # type: ignore[arg-type]


class SinkBackedEngine:
    """Records submissions and delegates them to an in-memory sink.

    ``scopes`` are those of the identity; the plain ingest identity cannot read
    the pack head. ``head`` is the imported pack, ``None`` for none.
    """

    def __init__(
        self,
        head: AcceptedContract | None = HELD,
        scopes: tuple[str, ...] = INGEST_SCOPES,
    ) -> None:
        self.sink = InMemorySink()
        self.requests: list[SourceIngestionRequest] = []
        self.head = head
        self.scopes = scopes

    def _gate(self) -> None:
        """Raise here to refuse a submission after it is recorded."""

    async def submit(self, request: SourceIngestionRequest) -> SourceIngestionReceipt:
        if "source:ingest" not in self.scopes:
            raise RuntimeError(
                "ACCESS_DENIED: verified request context lacks required scope "
                "'source:ingest'"
            )
        if self.head is None:
            raise RuntimeError(NO_PACK)
        self.requests.append(request)
        self._gate()
        return await self.sink.submit(request)

    async def accepted_contract(self, connector: str) -> AcceptedContract | None:
        if "agent:pack-read" not in self.scopes:
            return AcceptedContract(version="", not_checked=NO_PACK_READ)
        return self.head

    async def source_status(self, connector: str, stream: str) -> SourceIngestStatus:
        return await self.sink.source_status(connector, stream)


class AcceptingSink(InMemorySink):
    """An in-memory sink whose engine has an accepted pack."""

    async def accepted_contract(self, connector: str) -> AcceptedContract | None:
        return HELD
