"""Declared ingestible sources of a connector (SCION-SOURCE-INGEST-R004.19, R004.21).

A connector declares one source per ingestible record type with
``source_meta`` on the read tool that pages it (SCION-CONNECTOR-CONTROL-R075.2).
A source names the read-only tool, where the records are in each result, the
record identity and the cursor field. The server serves the assembled
declaration as the resource ``connector://resources``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from scion_sdk.manifest.connector_declaration import (
    CapabilityClaim,
    Compatibility,
    DashboardCard,
    read_declared_fields,
)
from scion_sdk.manifest.connector_profile import ConnectorProfile
from scion_sdk.manifest.edge_path import check_path
from scion_sdk.manifest.for_each import ForEach, check_for_each
from scion_sdk.manifest.link_vocabulary import (
    HAS_LINK_KEY,
    LINK_KEY_NODE_TYPE,
    PEER_KEY_RELATIONSHIPS,
    LinkRole,
)
from scion_sdk.manifest.model import ResourceSpec, SchemaMapping

__all__ = ["EdgeSpec", "IngestSourceDeclaration", "IngestSourceSpec"]

_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EdgeSpec(_Strict):
    """A relationship from each record to the record one of its fields names.

    The declarative form of :class:`~scion_sdk.ingest.mapping.EdgeMap`
    for declared sources (SCION-SOURCE-INGEST-R004.36). ``target_field`` is a
    dotted path into the record; it may resolve to a scalar id, a mapping (a
    reference such as ServiceNow's ``{"value": sys_id}``) or a list of either.
    For a mapping, ``target_id_key`` names the key that holds the id.
    ``target_id_template`` forms the target record id from ``{type}`` and
    ``{id}``. The target is emitted once per batch as a ``target_type`` record
    carrying ``target_fields`` (property to key of the referenced mapping), and
    the edge type is ``relationship``: the pack ontology must declare it as an
    object property whose domain is the source record type. With
    ``target_stream`` the target is that source's own record (for example a CI
    of ``cmdb-cis``): no stub is emitted and the edge names that stream.

    With ``contract`` the edge joins the record to a shared key node of that
    link contract instead (SCION-SOURCE-INGEST-R926.3): ``target_field`` is the
    field the key is read from, and ``role`` says how the record takes part. An
    ``anchor`` emits ``hasLinkKey`` to the key node and a ``peer`` emits the key
    relationship of its contract (``hasHostKey`` for ``workload-inventory-link``),
    so that is its ``relationship``; a ``reference`` emits its own
    ``relationship``, which the pack declares a sub-property of the contract's
    derived core property. ``key_namespace`` names the emitting system and is
    put before the field value as ``<namespace>:<value>``, for a contract whose
    key is namespaced by system (``incident:<system>:<id>``). ``target_field``
    may select one entry of a list by a field of the entry
    (``Env[name=CLIENT_ID].value``, :mod:`scion_sdk.manifest.edge_path`). The target is always the key node, so ``target_type``,
    ``target_id_template``, ``target_fields`` and ``target_stream`` are not set.
    """

    relationship: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    target_field: str = Field(min_length=1)
    target_type: str = Field(default=LINK_KEY_NODE_TYPE, min_length=1, max_length=128)
    target_id_key: str | None = None
    target_id_template: str = "{type}:{id}"
    target_fields: dict[str, str] = Field(default_factory=dict)
    target_stream: str | None = Field(default=None, pattern=_ID_PATTERN)
    contract: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]{0,63}$")
    role: LinkRole | None = None
    key_namespace: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_-]{0,31}$")

    @model_validator(mode="after")
    def _check(self) -> EdgeSpec:
        try:
            check_path(self.target_field)
        except ValueError as exc:
            raise ValueError(f"target_field: {exc}") from None
        if self.contract is None:
            if self.key_namespace is not None:
                raise ValueError("key_namespace needs a contract")
            if self.role is not None:
                raise ValueError("role needs a contract")
            if "target_type" not in self.model_fields_set:
                raise ValueError("target_type is required without a contract")
        else:
            self._check_contract_edge()
        if "{id}" not in self.target_id_template:
            raise ValueError("target_id_template must contain {id}")
        return self

    def _check_contract_edge(self) -> None:
        if self.role is None:
            raise ValueError("a contract edge needs a role")
        if self.role == "anchor" and self.relationship != HAS_LINK_KEY:
            raise ValueError(f"an anchor edge emits {HAS_LINK_KEY}")
        if self.role == "peer" and self.relationship not in {
            HAS_LINK_KEY,
            *PEER_KEY_RELATIONSHIPS,
        }:
            raise ValueError("a peer edge emits the key relationship of its contract")
        extras = self.model_fields_set & {
            "target_type",
            "target_id_template",
            "target_fields",
            "target_stream",
        }
        if extras:
            raise ValueError(
                f"a contract edge targets the shared key node; remove {sorted(extras)}"
            )


class IngestSourceSpec(_Strict):
    """One ingestible source: the tools that page it and how its records read.

    ``tools`` are called in order; each must be a read-only tool. ``arguments``
    are the fixed arguments of every call. A ``page`` source adds
    ``page_param`` (starting at ``start_page``) and ``page_size_param``; a
    page shorter than ``page_size`` ends the sweep. ``cursor_field`` names the
    record field that orders records; an ``incremental`` source skips records
    at or before the stored cursor. ``for_each`` runs the source once per
    record of a parent source, passing the parent's field as a tool argument.
    ``edges`` link each record to the records its reference fields name.
    """

    source_id: str = Field(pattern=_ID_PATTERN)
    access_mode: Literal["synced", "checked_at_read"] | None = None
    record_type: str = Field(min_length=1, max_length=128)
    tools: tuple[str, ...] = Field(min_length=1)
    records_path: str = ""
    id_field: str = Field(min_length=1)
    title_field: str | None = None
    text_field: str | None = None
    cursor_field: str | None = None
    incremental: bool = False
    arguments: dict[str, JsonValue] = Field(default_factory=dict)
    pagination: Literal["none", "page", "cursor", "offset"] = "none"
    page_param: str | None = None
    cursor_param: str | None = None
    next_cursor_path: str | None = None
    pagination_completion: Literal["short_page", "cursor_null"] | None = None
    offset_param: str | None = None
    start_offset: int = Field(default=0, ge=0, le=1_000_000)
    page_size_param: str | None = None
    page_size: int = Field(default=100, ge=1, le=1000)
    start_page: int = Field(default=1, ge=0)
    description: str = ""
    server: str = ""
    preset: dict[str, JsonValue] | None = None
    feed_kind: Literal["rum", "security_audit", "ci_cd"] | None = None
    for_each: ForEach | None = None
    edges: tuple[EdgeSpec, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> IngestSourceSpec:
        if self.incremental and not self.cursor_field:
            raise ValueError(
                f"incremental source {self.source_id!r} needs a cursor_field"
            )
        if self.pagination == "page" and not self.page_param:
            raise ValueError(f"paged source {self.source_id!r} needs a page_param")
        if len(set(self.tools)) != len(self.tools) or not all(self.tools):
            raise ValueError(f"source {self.source_id!r} tools must be unique names")
        return self


class SurfaceDigest(_Strict):
    """Count and SHA-256 of the canonical members of one served surface."""

    count: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class IngestSourceDeclaration(_Strict):
    """Every ingestible source one connector declares."""

    connector: str = Field(min_length=1, max_length=128)
    sources: tuple[IngestSourceSpec, ...] = ()
    schema_mappings: dict[str, SchemaMapping] = Field(default_factory=dict)
    source_mappings: dict[str, SchemaMapping] = Field(default_factory=dict)
    resources: tuple[ResourceSpec, ...] = ()
    descriptors: tuple[dict[str, Any], ...] = ()
    surfaces: dict[str, SurfaceDigest] = Field(default_factory=dict)
    title: str | None = None
    capabilities: tuple[CapabilityClaim, ...] = ()
    dashboard: DashboardCard | None = None
    enforces: tuple[str, ...] = ()
    compatibility: Compatibility | None = None
    profile: ConnectorProfile | None = None

    @classmethod
    def read(cls, body: str | bytes | Mapping[str, Any]) -> IngestSourceDeclaration:
        """Read a served body, ignoring keys this SDK does not know (SCION-CONNECTOR-CONTROL-R075.10).

        Authoring stays strict (``extra="forbid"``): a connector cannot write a
        misspelt key. Reading must not break on a field a newer SDK added, so a
        runner older than the connector still reads it.
        """
        data = json.loads(body) if isinstance(body, str | bytes) else dict(body)
        if not isinstance(data, dict):
            raise ValueError("connector://resources must be a JSON object")
        known = {k: v for k, v in data.items() if k in cls.model_fields}
        known.update(read_declared_fields(data))
        return cls.model_validate(known)

    @model_validator(mode="after")
    def _unique(self) -> IngestSourceDeclaration:
        ids = [source.source_id for source in self.sources]
        if len(set(ids)) != len(ids):
            raise ValueError("source_id values must be unique within a connector")
        check_for_each({s.source_id: s.for_each for s in self.sources})
        unknown = sorted(set(self.source_mappings) - set(ids))
        if unknown:
            raise ValueError(f"source_mappings name no declared source: {unknown}")
        return self

    def mapping_for(self, source: IngestSourceSpec) -> SchemaMapping | None:
        """The mapping that applies to ``source``: its own, else its record type's.

        ``source_mappings`` is keyed by source name, which is unique, so two
        sources of one record type each keep their own field map.
        """
        return self.source_mappings.get(source.source_id) or self.schema_mappings.get(
            source.record_type
        )

    def source(self, source_id: str) -> IngestSourceSpec | None:
        """The declared source ``source_id``, or ``None``."""
        return next((s for s in self.sources if s.source_id == source_id), None)
