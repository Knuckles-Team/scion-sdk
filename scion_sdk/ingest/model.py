"""Typed change sets a connector hands to the knowledge-ingest facade.

A change set names source observations only: entity records, text documents,
binary media and the relationships between them. Mapping, identity, raw
admission, tombstones and the durable checkpoint belong to medulla's
``SourceIngest`` contract; nothing here builds graph rows.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import version
from typing import Any

from medulla.generated.source_ingestion import SourceIngestionMode

from scion_sdk.installed_packages import distributions_of

__all__ = [
    "ChangeSet",
    "ContractSource",
    "Document",
    "Entity",
    "EntityRef",
    "IngestBinding",
    "MediaAsset",
    "NestedMapping",
    "Relationship",
    "Withdrawal",
]

_ADAPTER_KIND = "connector_push"


@dataclass(frozen=True)
class NestedMapping:
    """How one nested dictionary value becomes an entity plus a relationship.

    Attributes:
        node_type: The declared manifest resource of the nested entity.
        relationship: The declared relation from the parent to that entity.
    """

    node_type: str
    relationship: str


def _package_version(package: str) -> str:
    """The version of the distribution that provides ``package``, else empty."""
    for distribution in distributions_of(package):
        return version(distribution)
    return ""


@dataclass(frozen=True)
class ContractSource:
    """The accepted ingest contract a connector's bindings run under.

    The one place a connector names its contract: every binding built from it
    carries ``contract:<connector>``, so a runner or a lineage writer cannot
    submit without one.

    Attributes:
        digest: Not taken since 0.18.0. A value is refused at the first
            submit, with the reason.
        revision: The accepted revision named in run evidence.
        cursor_policy_iri: The declared cursor policy named in the checkpoint.
        nested: ``"<node_type>.<field>"`` to its nested mapping.
    """

    digest: str = ""
    revision: str = ""
    cursor_policy_iri: str = ""
    nested: Mapping[str, NestedMapping] = field(
        default_factory=dict, hash=False, compare=False
    )

    def bind(self, connector: str, stream: str, **fields: Any) -> IngestBinding:
        """The binding of ``stream`` under this contract."""
        return IngestBinding(
            connector=connector,
            stream=stream,
            contract_iri=f"contract:{connector}",
            contract_digest=self.digest,
            contract_revision=self.revision,
            cursor_policy_iri=self.cursor_policy_iri,
            nested=fields.pop("nested", self.nested),
            **fields,
        )


@dataclass(frozen=True)
class IngestBinding:
    """Where a connector's change sets land: its manifest identity and stream.

    Attributes:
        connector: The Connector Manifest ``connector`` id (for example
            ``"searxng-mcp"``); mapping references resolve against it.
        stream: The source partition; one durable checkpoint per stream.
        server: The serving MCP server named in provenance; ``connector``
            when omitted.
        tool: The producing operation named in provenance.
        document_type: The manifest resource documents are recorded as.
        media_type: The manifest resource media assets are recorded as.
        strict_schema: Reject fields the manifest mapping does not declare.
        sanitize: Pass record properties through the persistence privacy
            guard (:mod:`scion_sdk.privacy`) before they leave the
            process.
        citable_fields: Location fields whose value is a public ``http(s)``
            URL the record cites, such as a public web page's ``source_uri``.
            The guard keeps such a value; any other value of the field, and
            every other location field, is still redacted.
        contract_iri: Required. The ingest contract the engine accepted, of
            the form ``contract:<connector>``. Ingest runs only under it:
            records reference ``connector:<connector>#mappings/<record type>``
            (the imported pack's mapping) and a submit is
            refused with ``contract_not_accepted`` unless the engine's accepted
            pack head fits.
        contract_digest: Not taken since 0.18.0; a value is refused at submit.
        connector_version: The version the accepted pack must be of; set by
            :meth:`for_package` from the installed distribution.
        contract_revision: The accepted revision named in run evidence.
        cursor_policy_iri: The declared cursor policy named in the checkpoint.
        nested: ``"<node_type>.<field>"`` to the mapping that turns a nested
            dictionary value into an entity and a relationship. A nested value
            without an entry is refused with ``undeclared_nested_value``.
    """

    connector: str
    stream: str
    contract_iri: str
    contract_digest: str = ""
    server: str = ""
    tool: str = "knowledge-ingest"
    document_type: str = "Document"
    media_type: str = "MediaAsset"
    strict_schema: bool = False
    sanitize: bool = True
    citable_fields: frozenset[str] = frozenset()
    contract_revision: str = ""
    cursor_policy_iri: str = ""
    nested: Mapping[str, NestedMapping] = field(
        default_factory=dict, hash=False, compare=False
    )
    connector_version: str = ""

    def __post_init__(self) -> None:
        for name in (
            "connector",
            "stream",
            "tool",
            "document_type",
            "media_type",
            "contract_iri",
        ):
            if not str(getattr(self, name)).strip():
                raise ValueError(f"ingest binding {name} is required")
        if self.contract_iri != f"contract:{self.connector}":
            raise ValueError("contract_iri must be contract:<connector>")

    @classmethod
    def for_package(
        cls, package: str, stream: str, contract: ContractSource, **fields: Any
    ) -> IngestBinding:
        """Bind ``package``'s change sets under its declared fleet name.

        The connector comes from
        :func:`scion_sdk.connector_identity.connector_name`, so the binding,
        the content pack and the manifest all carry the one identity.
        """
        from scion_sdk.connector_identity import connector_name

        fields.setdefault("connector_version", _package_version(package))
        return contract.bind(connector_name(package), stream, **fields)

    def mapping_reference(self, node_type: str) -> str:
        """The mapping reference a record of ``node_type`` carries."""
        return f"connector:{self.connector}#mappings/{node_type}"

    @property
    def server_name(self) -> str:
        """The server named in provenance."""
        return self.server or self.connector

    @property
    def adapter_kind(self) -> str:
        """Provenance adapter kind for pushed observations."""
        return _ADAPTER_KIND

    def identity_digest(self) -> str:
        """SHA-256 of the canonical binding identity, used as the provenance pin.

        Pushed observations have no pinned MCP tool schema; the digest names the
        exact producer (connector, server, tool, adapter kind) instead.
        """
        identity = {
            "adapter_kind": _ADAPTER_KIND,
            "connector": self.connector,
            "server": self.server_name,
            "tool": self.tool,
        }
        encoded = json.dumps(identity, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Entity:
    """One typed source record; ``node_type`` is its manifest resource."""

    id: str
    node_type: str
    properties: Mapping[str, Any] = field(default_factory=dict)
    updated_at: str | None = None
    source_uri: str | None = None


@dataclass(frozen=True)
class Document:
    """A text record for semantic search; medulla enriches it."""

    id: str
    text: str
    title: str | None = None
    source_uri: str | None = None
    properties: Mapping[str, Any] = field(default_factory=dict)
    updated_at: str | None = None


@dataclass(frozen=True)
class MediaAsset:
    """Binary content stored in medulla Blob CAS plus its asset record.

    ``id`` defaults to ``blob:<digest>`` once the bytes are stored.
    """

    data: bytes
    mime_type: str
    id: str | None = None
    name: str = ""
    properties: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EntityRef:
    """A relationship endpoint; ``node_type`` is needed only for the source."""

    id: str
    node_type: str | None = None
    stream: str | None = None


@dataclass(frozen=True)
class Relationship:
    """A declared manifest relation from ``source`` to ``target``."""

    source: str | EntityRef
    target: str | EntityRef
    relationship: str
    properties: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Withdrawal:
    """A provider-declared removal of a previously ingested record."""

    id: str
    reason: str


@dataclass(frozen=True)
class ChangeSet:
    """One atomic submission for a binding's stream.

    ``mode`` is ``DELTA`` for pushed observations. ``RECONCILE`` requires the
    complete ``live_ids`` snapshot; an empty snapshot also needs
    ``empty_approval``. ``FULL`` never deletes. ``preserve_cursor`` retains
    the cursor from the checkpoint read for this commit, for partial work.
    ``source_page`` marks page work that must not be retried after a conflict.
    """

    entities: tuple[Entity, ...] = ()
    documents: tuple[Document, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    media: tuple[MediaAsset, ...] = ()
    withdrawals: tuple[Withdrawal, ...] = ()
    mode: SourceIngestionMode = SourceIngestionMode.DELTA
    live_ids: tuple[str, ...] | None = None
    empty_approval: str | None = None
    cursor: str | None = None
    preserve_cursor: bool = False
    source_page: bool = False

    def __post_init__(self) -> None:
        if self.preserve_cursor and self.cursor is not None:
            raise ValueError("cannot set and preserve the cursor together")
        if self.mode is SourceIngestionMode.RECONCILE and self.live_ids is None:
            raise ValueError("a reconcile change set needs its complete live_ids")
        if self.mode is not SourceIngestionMode.RECONCILE and self.live_ids:
            raise ValueError("live_ids apply only to a reconcile change set")
