"""The medulla sink using generated SourceIngest and ConnectorPack."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from medulla.client import EngineResponseError
from medulla.connector_pack import (
    ConnectorPackClient,
    ConnectorPackWriteError,
    PackWriteErrorCode,
    pack_digest,
)
from medulla.generated import METHOD_IDS
from medulla.generated.connector_pack import (
    AgentLibraryMutationContext,
    McpCatalogSnapshotBinding,
    PackHeadRef,
    PackImportResult,
    PackImportResultImported,
    PackImportResultUnchanged,
    PackProducer,
)
from medulla.generated.source_ingestion import (
    SourceIngestionReceipt,
    SourceIngestionRequest,
    SourceIngestStatus,
)

from scion_sdk.ingest.channel import SourceIngestChannel
from scion_sdk.ports.sink import CapturedConnectorPack, SinkReadiness
from scion_sdk.sinks._pack_contract import _require_supported_mapping_contract
from scion_sdk.version import __version__

_logger = logging.getLogger(__name__)
_UNDECODABLE = "PACK_RECORD_UNDECODABLE"


async def read_pack_status[Status](
    read: Awaitable[Status], connector: str
) -> Status | None:
    """A pack status, or ``None`` when an older engine wrote the head.

    ``read`` is any pending ``ConnectorPack.Status`` call. The engine refuses
    to read such a head and replaces it on a fresh import with no expected
    head, so ``None`` means "import as if there were no head". Every other
    error goes through.
    """
    try:
        return await read
    except EngineResponseError as error:
        if error.code != _UNDECODABLE:
            raise
    _logger.warning("%s: replacing a pack head an older engine wrote", connector)
    return None


__all__ = [
    "MedullaSink",
    "PackImportAuthorityResolver",
    "read_pack_status",
]

PackImportAuthorityResolver = Callable[
    [str], Awaitable[tuple[McpCatalogSnapshotBinding, AgentLibraryMutationContext]]
]


def _require_pack_authority(
    client: object, resolver: PackImportAuthorityResolver | None
) -> PackImportAuthorityResolver:
    if client is None:
        raise ValueError("medulla sink requires a verified client")
    if resolver is None:
        raise ValueError("medulla sink requires a pack import authority resolver")
    return resolver


def _validate_pack_result(result: PackImportResult, expected_digest: str) -> None:
    actual: str | None
    if isinstance(result, PackImportResultImported):
        actual = result.receipt.pack_digest
    else:
        actual = result.pack_digest
    if actual is not None and actual != expected_digest:
        raise ValueError("ConnectorPack result does not bind the submitted pack")


async def _probe_commit_capabilities(client: Any) -> SinkReadiness:
    """Fail closed if the installed contract or connected engine lacks a path."""
    required = ("SourceIngest", "SourceIngestStatus", "ConnectorPack")
    missing = [method for method in required if method not in METHOD_IDS]
    if missing:
        return SinkReadiness(
            ready=False, reason=f"engine wheel lacks {', '.join(missing)}"
        )
    supports = getattr(client, "supports", None)
    if not callable(supports):
        return SinkReadiness(ready=False, reason="engine capability probe unavailable")
    try:
        for method in required:
            if await supports(method) is not True:
                return SinkReadiness(
                    ready=False, reason=f"engine does not advertise {method}"
                )
    except Exception:
        # The health response is public; do not echo a transport exception
        # that may contain connection details or credential-bearing URLs.
        return SinkReadiness(ready=False, reason="engine capability probe failed")
    return SinkReadiness(ready=True)


class MedullaSink:
    """Submits batches and packs to medulla through its Python client."""

    def __init__(
        self,
        client: Any,
        pack_import_authority: PackImportAuthorityResolver | None = None,
    ) -> None:
        resolver = _require_pack_authority(client, pack_import_authority)
        self._client = client
        self._channel = SourceIngestChannel(client)
        self._packs = ConnectorPackClient(client)
        self._pack_import_authority = resolver

    async def submit(self, batch: SourceIngestionRequest) -> SourceIngestionReceipt:
        """Commit one exact generated ``SourceIngest`` request.

        Delegates to the shared :class:`~scion_sdk.ingest.channel.
        SourceIngestChannel` -- the knowledge-ingest facade uses the exact
        same channel, so the wire call and receipt-binding check live in one
        place.
        """
        return await self._channel.submit(batch)

    async def source_status(self, connector: str, stream: str) -> SourceIngestStatus:
        """Read the sole durable checkpoint from EG's generated status method."""
        return await self._channel.source_status(connector, stream)

    def import_pack(
        self, pack: CapturedConnectorPack, *, allow_mass_withdrawal: bool = False
    ) -> Awaitable[PackImportResult]:
        """Resolve current authority and import through the generated facade.

        ``allow_mass_withdrawal`` passes the operator's decision through to EG,
        which then requires ``admin:connector-pack``.
        """
        return self._import_pack(pack, allow_mass_withdrawal=allow_mass_withdrawal)

    async def _import_pack(
        self, pack: CapturedConnectorPack, *, allow_mass_withdrawal: bool
    ) -> PackImportResult:
        _require_supported_mapping_contract(pack)
        catalog, context = await self._pack_import_authority(pack.connector)
        status = await read_pack_status(
            self._packs.status(tenant_id=context.tenant_id, connector=pack.connector),
            pack.connector,
        )
        try:
            return await self._import_after_status(
                pack,
                catalog=catalog,
                context=context,
                status=status,
                allow_mass_withdrawal=allow_mass_withdrawal,
            )
        except ConnectorPackWriteError as error:
            if error.code is not PackWriteErrorCode.PACK_HEAD_CONFLICT:
                raise
        status = await read_pack_status(
            self._packs.status(tenant_id=context.tenant_id, connector=pack.connector),
            pack.connector,
        )
        return await self._import_after_status(
            pack,
            catalog=catalog,
            context=context,
            status=status,
            allow_mass_withdrawal=allow_mass_withdrawal,
        )

    async def _import_after_status(
        self,
        pack: CapturedConnectorPack,
        *,
        catalog: McpCatalogSnapshotBinding,
        context: AgentLibraryMutationContext,
        status: Any,
        allow_mass_withdrawal: bool = False,
    ) -> PackImportResult:
        digest = pack_digest(
            pack.connector, catalog, pack.archive.server, pack.archive.entries
        )
        head = None if status is None else status.head
        if head is not None and head.pack_digest == digest:
            return PackImportResultUnchanged(
                result="unchanged",
                pack_digest=digest,
                binding_revision=head.binding_revision,
            )
        result = await self._packs.import_pack(
            pack.archive,
            connector=pack.connector,
            server_package_version=pack.server_package_version,
            producer=PackProducer(name="scion-sdk", version=__version__),
            catalog=catalog,
            context=context,
            allow_mass_withdrawal=allow_mass_withdrawal,
            expected_head=(
                None
                if head is None
                else PackHeadRef(
                    binding_revision=head.binding_revision,
                    pack_digest=head.pack_digest,
                )
            ),
        )
        _validate_pack_result(result, digest)
        return result

    async def readiness(self) -> SinkReadiness:
        """Require the pinned client and live EG to advertise every commit path."""
        return await _probe_commit_capabilities(self._client)
