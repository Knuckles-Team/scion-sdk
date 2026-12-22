"""Map a typed change set to one generated ``SourceIngestionRequest``.

Pure: no I/O. The previous checkpoint comes from medulla's durable
``SourceIngestStatus``; the next one advances its sequence and names the batch
content, so every submission differs from the checkpoint it replaces.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from medulla.generated.source_ingestion import (
    SourceCheckpoint,
    SourceEntityRef,
    SourceIngestionMode,
    SourceIngestionRequest,
    SourceRecord,
    SourceRecordProvenance,
    SourceRelationship,
    SourceWithdrawal,
)
from pydantic import JsonValue, TypeAdapter, ValidationError

from scion_sdk.ingest._request_checkpoint import _checkpoint
from scion_sdk.ingest.errors import IngestError, UndeclaredNestedValueError
from scion_sdk.ingest.model import (
    ChangeSet,
    Entity,
    EntityRef,
    IngestBinding,
    Relationship,
)
from scion_sdk.ingest.readers import configured_readers, with_readers
from scion_sdk.ingest.records import document_entity
from scion_sdk.ingest.unmapped import relation_domain
from scion_sdk.privacy import PersistencePrivacyGuard

__all__ = ["build_request"]

_JSON_OBJECT = TypeAdapter(dict[str, JsonValue])


def _json_object(
    value: Mapping[str, Any],
    *,
    what: str,
    guard: PersistencePrivacyGuard | None,
    record_class: str | None = None,
) -> dict[str, JsonValue]:
    present = {key: item for key, item in value.items() if item is not None}
    if guard is not None:
        # The access list names readers on purpose; redacting it would change them.
        governed = present.pop("_governance", None)
        present, _ = guard.sanitize(present, record_class=record_class)
        if governed is not None:
            present["_governance"] = governed
    try:
        return _JSON_OBJECT.validate_python(present)
    except ValidationError as exc:
        raise IngestError(f"{what} is not JSON data") from exc


def _uri(binding: IngestBinding, *parts: str) -> str:
    path = "/".join(quote(part, safe="") for part in parts)
    return f"connector://{quote(binding.connector, safe='')}/{path}"


def _provenance(binding: IngestBinding, source_uri: str) -> SourceRecordProvenance:
    return SourceRecordProvenance(
        connector=binding.connector,
        adapter_kind=binding.adapter_kind,
        server=binding.server_name,
        tool=binding.tool,
        tool_schema_sha256=binding.identity_digest(),
        source_uri=source_uri,
    )


def _record(
    binding: IngestBinding,
    entity: Entity,
    guard: PersistencePrivacyGuard | None,
    readers: tuple[str, ...] | None,
) -> SourceRecord:
    if not entity.id or not entity.node_type:
        raise IngestError("every entity needs an id and a node_type")
    uri = entity.source_uri or _uri(binding, binding.stream, entity.id)
    return SourceRecord(
        stream=binding.stream,
        record_id=entity.id,
        mapping_reference=binding.mapping_reference(entity.node_type),
        payload=_json_object(
            with_readers(entity.properties, readers),
            what=f"entity {entity.id!r}",
            guard=guard,
            record_class=entity.node_type,
        ),
        updated_at=entity.updated_at,
        provenance=_provenance(binding, uri),
    )


def _endpoint(
    binding: IngestBinding, value: str | EntityRef, types: Mapping[str, str]
) -> tuple[SourceEntityRef, str | None]:
    ref = value if isinstance(value, EntityRef) else EntityRef(value)
    node_type = ref.node_type or types.get(ref.id)
    return SourceEntityRef(stream=ref.stream or binding.stream, record_id=ref.id), (
        node_type
    )


def _relationship(
    binding: IngestBinding,
    relationship: Relationship,
    *,
    types: Mapping[str, str],
    guard: PersistencePrivacyGuard | None,
) -> SourceRelationship:
    source, source_type = _endpoint(binding, relationship.source, types)
    target, _ = _endpoint(binding, relationship.target, types)
    if not source_type:
        raise IngestError(
            f"relationship source {source.record_id!r} has no node_type; "
            "pass an EntityRef or include the source in the change set"
        )
    uri = _uri(
        binding,
        source.stream,
        source.record_id,
        relationship.relationship,
        target.record_id,
    )
    properties = relationship.properties
    return SourceRelationship(
        source=source,
        target=target,
        relation_reference=(
            f"connector:{binding.connector}#relations/"
            f"{relation_domain(binding.connector, source_type)}"
            f"/{relationship.relationship}"
        ),
        properties=(
            None
            if properties is None
            else _json_object(properties, what="relationship properties", guard=guard)
        ),
        provenance=_provenance(binding, uri),
    )


def _child_properties(
    parent: Mapping[str, Any], value: Mapping[str, Any]
) -> dict[str, Any]:
    """The properties of a nested record; its parent alone says who reads it.

    A nested value is closed when its parent has no access member and either the
    value brings one or the parent is called confidential or restricted.
    """
    child = dict(value)
    if "_governance" in parent:
        child["_governance"] = parent["_governance"]
    elif "_governance" in child or str(parent.get("classification")).lower() in (
        "confidential",
        "restricted",
    ):
        child["_governance"] = None
    return child


def expand_nested(
    binding: IngestBinding, entities: tuple[Entity, ...]
) -> tuple[tuple[Entity, ...], tuple[Relationship, ...]]:
    """Turn nested dictionary values into declared entities and relationships.

    A nested value without a declared mapping raises
    ``UndeclaredNestedValueError``; nothing is flattened silently.
    """
    out: list[Entity] = []
    edges: list[Relationship] = []
    for entity in entities:
        kept: dict[str, Any] = {}
        for name, value in entity.properties.items():
            if not isinstance(value, Mapping) or name == "_governance":
                kept[name] = value
                continue
            declared = binding.nested.get(f"{entity.node_type}.{name}")
            if declared is None:
                raise UndeclaredNestedValueError(
                    f"undeclared_nested_value: {entity.node_type}.{name}"
                )
            child = Entity(
                id=f"{entity.id}/{name}",
                node_type=declared.node_type,
                properties=_child_properties(entity.properties, value),
                updated_at=entity.updated_at,
                source_uri=entity.source_uri,
            )
            out.append(child)
            edges.append(Relationship(entity.id, child.id, declared.relationship))
        out.append(
            Entity(
                entity.id,
                entity.node_type,
                kept,
                entity.updated_at,
                entity.source_uri,
            )
        )
    return tuple(out), tuple(edges)


def _live_ids(
    binding: IngestBinding, changes: ChangeSet
) -> list[SourceEntityRef] | None:
    if changes.mode is not SourceIngestionMode.RECONCILE:
        return None
    return [
        SourceEntityRef(stream=binding.stream, record_id=record_id)
        for record_id in changes.live_ids or ()
    ]


def build_request(
    binding: IngestBinding,
    changes: ChangeSet,
    *,
    previous: SourceCheckpoint | None,
    extra_entities: tuple[Entity, ...] = (),
) -> SourceIngestionRequest:
    """The exact generated request for ``changes`` after ``previous``.

    ``extra_entities`` carries records derived outside the change set (stored
    media). Record and relationship properties pass through
    :class:`~scion_sdk.privacy.PersistencePrivacyGuard` unless the
    binding sets ``sanitize=False``; identifiers are never rewritten. Raises :class:`IngestError` for anything medulla would
    refuse structurally: missing identity, non-JSON data, an untyped
    relationship source, or a batch over the contract's bounds.
    """
    entities = (
        *changes.entities,
        *(document_entity(binding, item) for item in changes.documents),
        *extra_entities,
    )
    entities, nested_edges = expand_nested(binding, tuple(entities))
    types = {entity.id: entity.node_type for entity in entities}
    guard = (
        PersistencePrivacyGuard(citable_fields=binding.citable_fields)
        if binding.sanitize
        else None
    )
    try:
        readers = configured_readers()
        records = [_record(binding, entity, guard, readers) for entity in entities]
        relationships = [
            _relationship(binding, item, types=types, guard=guard)
            for item in (*changes.relationships, *nested_edges)
        ]
        return SourceIngestionRequest(
            connector=binding.connector,
            mode=changes.mode,
            strict_schema=binding.strict_schema,
            records=records,
            relationships=relationships,
            provider_checkpoint=_checkpoint(
                binding,
                previous,
                (*records, *relationships),
                cursor=changes.cursor,
                preserve_cursor=changes.preserve_cursor
                or (changes.cursor is None and not changes.source_page),
            ),
            expected_previous_checkpoint=previous,
            authoritative_live_ids=_live_ids(binding, changes),
            empty_authoritative_approval=changes.empty_approval,
            withdrawals=[
                SourceWithdrawal(
                    entity=SourceEntityRef(stream=binding.stream, record_id=item.id),
                    reason=item.reason,
                )
                for item in changes.withdrawals
            ],
        )
    except ValidationError as exc:
        raise IngestError("change set violates the SourceIngest contract") from exc
