"""Knowledge ingest: connectors push typed change sets into medulla.

A connector describes what it observed as a :class:`ChangeSet` and submits it
with its :class:`IngestBinding`::

    from scion_sdk.ingest import (
        ChangeSet,
        ContractSource,
        Entity,
        ingest_changes,
    )

    BINDING = ContractSource(digest=ACCEPTED_DIGEST).bind("demo-mcp", "demo")
    receipt = ingest_changes(BINDING, ChangeSet(entities=(Entity("demo:1", "Item"),)))

The SDK maps the change set to one generated medulla ``SourceIngest``
request against the stream's durable checkpoint and returns the generated
receipt. medulla resolves every record and relation against the
connector's declared mappings (``connector://resources``), so each ``node_type`` and
relationship must be declared there.

The process's service is the one :func:`install_ingest` set, else one built
from ``MEDULLA_*`` settings on first use
(:mod:`scion_sdk.ingest.engine`), else ingest is unavailable and
raises :class:`IngestUnavailableError`.
"""

from __future__ import annotations

import threading
from importlib import import_module
from typing import TYPE_CHECKING, Any

import anyio

if TYPE_CHECKING:
    from medulla.generated.source_ingestion import SourceIngestionReceipt

    from scion_sdk.ingest.contract import (
        AcceptedContract,
        ContractEvidence,
        contract_evidence,
    )
    from scion_sdk.ingest.errors import (
        ContractNotAcceptedError,
        IngestConflictError,
        IngestError,
        IngestUnavailableError,
        UndeclaredNestedValueError,
    )
    from scion_sdk.ingest.live_declaration import (
        DeclarationError,
        load_declaration,
    )
    from scion_sdk.ingest.mapping import (
        EdgeMap,
        Mapped,
        Mapper,
        RecordMap,
        document_from_record,
        entity_from_record,
        ext_id,
        read_field,
        records_of,
        relationship_from_record,
        slug,
    )
    from scion_sdk.ingest.model import (
        ChangeSet,
        ContractSource,
        Document,
        Entity,
        EntityRef,
        IngestBinding,
        MediaAsset,
        NestedMapping,
        Relationship,
        Withdrawal,
    )
    from scion_sdk.ingest.paging import (
        CursorStrategy,
        HighWaterCursor,
        KeysetCursor,
        OffsetCursor,
        TimeWindowCursor,
    )
    from scion_sdk.ingest.privacy import Pseudonymizer
    from scion_sdk.ingest.service import IngestReceipt, KnowledgeIngest
    from scion_sdk.ingest.stream import FetchPage, SourceStream, open_client
    from scion_sdk.ingest.tools import IngestTool, ingest_registration

# Every name loads on first use: a connector answers its handshake before it
# needs the engine client's generated models.
_HOMES = {
    "AcceptedContract": "scion_sdk.ingest.contract",
    "ChangeSet": "scion_sdk.ingest.model",
    "ContractEvidence": "scion_sdk.ingest.contract",
    "ContractNotAcceptedError": "scion_sdk.ingest.errors",
    "ContractSource": "scion_sdk.ingest.model",
    "CursorStrategy": "scion_sdk.ingest.paging",
    "DeclarationError": "scion_sdk.ingest.live_declaration",
    "Document": "scion_sdk.ingest.model",
    "EdgeMap": "scion_sdk.ingest.mapping",
    "EngineSettings": "scion_sdk.ingest.engine",
    "Entity": "scion_sdk.ingest.model",
    "EntityRef": "scion_sdk.ingest.model",
    "FetchPage": "scion_sdk.ingest.stream",
    "HighWaterCursor": "scion_sdk.ingest.paging",
    "IngestBinding": "scion_sdk.ingest.model",
    "IngestConflictError": "scion_sdk.ingest.errors",
    "IngestError": "scion_sdk.ingest.errors",
    "IngestReceipt": "scion_sdk.ingest.service",
    "IngestTool": "scion_sdk.ingest.tools",
    "IngestUnavailableError": "scion_sdk.ingest.errors",
    "KeysetCursor": "scion_sdk.ingest.paging",
    "KnowledgeIngest": "scion_sdk.ingest.service",
    "Mapped": "scion_sdk.ingest.mapping",
    "Mapper": "scion_sdk.ingest.mapping",
    "MediaAsset": "scion_sdk.ingest.model",
    "NestedMapping": "scion_sdk.ingest.model",
    "OffsetCursor": "scion_sdk.ingest.paging",
    "Pseudonymizer": "scion_sdk.ingest.privacy",
    "RecordMap": "scion_sdk.ingest.mapping",
    "Relationship": "scion_sdk.ingest.model",
    "SourceIngestionReceipt": "medulla.generated.source_ingestion",
    "SourceStream": "scion_sdk.ingest.stream",
    "TimeWindowCursor": "scion_sdk.ingest.paging",
    "UndeclaredNestedValueError": "scion_sdk.ingest.errors",
    "Withdrawal": "scion_sdk.ingest.model",
    "connect_ingest": "scion_sdk.ingest.engine",
    "contract_evidence": "scion_sdk.ingest.contract",
    "document_from_record": "scion_sdk.ingest.mapping",
    "entity_from_record": "scion_sdk.ingest.mapping",
    "ext_id": "scion_sdk.ingest.mapping",
    "ingest_registration": "scion_sdk.ingest.tools",
    "load_declaration": "scion_sdk.ingest.live_declaration",
    "open_client": "scion_sdk.ingest.stream",
    "read_field": "scion_sdk.ingest.mapping",
    "records_of": "scion_sdk.ingest.mapping",
    "relationship_from_record": "scion_sdk.ingest.mapping",
    "slug": "scion_sdk.ingest.mapping",
}


def __getattr__(name: str) -> Any:
    home = _HOMES.get(name)
    if home is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = globals()[name] = getattr(import_module(home), name)
    return value


__all__ = [
    "AcceptedContract",
    "ChangeSet",
    "ContractEvidence",
    "ContractNotAcceptedError",
    "ContractSource",
    "CursorStrategy",
    "DeclarationError",
    "Document",
    "EdgeMap",
    "Entity",
    "EntityRef",
    "FetchPage",
    "HighWaterCursor",
    "IngestBinding",
    "IngestConflictError",
    "IngestError",
    "IngestReceipt",
    "IngestTool",
    "IngestUnavailableError",
    "KeysetCursor",
    "KnowledgeIngest",
    "Mapped",
    "Mapper",
    "MediaAsset",
    "NestedMapping",
    "OffsetCursor",
    "Pseudonymizer",
    "RecordMap",
    "Relationship",
    "SourceStream",
    "TimeWindowCursor",
    "UndeclaredNestedValueError",
    "Withdrawal",
    "aingest_changes",
    "contract_evidence",
    "current_ingest",
    "document_from_record",
    "entity_from_record",
    "ext_id",
    "ingest_changes",
    "ingest_registration",
    "install_ingest",
    "load_declaration",
    "open_client",
    "read_field",
    "records_of",
    "relationship_from_record",
    "slug",
]

_PROCESS: list[KnowledgeIngest | None] = [None]
_LOCK = threading.Lock()


def install_ingest(ingest: KnowledgeIngest | None) -> None:
    """Install ``ingest`` for the whole process (``None`` uninstalls)."""
    with _LOCK:
        _PROCESS[0] = ingest


def current_ingest() -> KnowledgeIngest:
    """The installed service, else one connected from settings (cached).

    Raises:
        IngestUnavailableError: nothing is installed and no endpoint is
            configured, or the configured engine is unreachable.
    """
    with _LOCK:
        installed = _PROCESS[0]
        if installed is None:
            from scion_sdk.ingest.engine import EngineSettings, connect_ingest

            settings = EngineSettings.from_settings()
            if settings is None:
                from scion_sdk.ingest.errors import IngestUnavailableError

                raise IngestUnavailableError(
                    "knowledge ingest is not configured: set MEDULLA_ENDPOINT"
                )
            installed = _PROCESS[0] = connect_ingest(settings)
        return installed


def ingest_changes(
    binding: IngestBinding, changes: ChangeSet
) -> SourceIngestionReceipt:
    """Commit ``changes`` from synchronous code; see :class:`KnowledgeIngest`."""
    return current_ingest().submit_blocking(binding, changes)


async def aingest_changes(
    binding: IngestBinding, changes: ChangeSet
) -> SourceIngestionReceipt:
    """Commit ``changes`` from asynchronous code; see :class:`KnowledgeIngest`.

    A first use that has to connect does so in a worker thread.
    """
    ingest = await anyio.to_thread.run_sync(current_ingest)
    return await ingest.submit(binding, changes)
