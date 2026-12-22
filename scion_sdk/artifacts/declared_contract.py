"""The form of a declared contract the engine can be asked about (SCION-CONNECTOR-CONTROL-R067.8).

The engine keeps the ``contract://`` Turtle of a declaration as content and
never projects it. It builds the contract graph a SPARQL read answers from the
``schema_mappings`` and ``contract`` members of ``connector://resources``, and
only for a pack that holds a schema or seed member.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from medulla.connector_pack import ConnectorPackEntryContent
from medulla.generated.connector_pack import PackEntryKind

from scion_sdk.manifest.pack_declaration import ConnectorPackDeclaration
from scion_sdk.manifest.pack_turtle import (
    CURSOR_KIND,
    PROVENANCE_FIELDS,
    declaration_digest,
)
from scion_sdk.manifest.resource_descriptor import RESOURCES_URI

_PROJECTED = (
    PackEntryKind.ONTOLOGY,
    PackEntryKind.SHAPES,
    PackEntryKind.SEED_PART,
)


def _contract(declaration: ConnectorPackDeclaration) -> dict[str, Any]:
    sources = declaration.sources
    contract: dict[str, Any] = {
        "version": declaration.contract_version,
        "digest": declaration_digest(declaration),
        "access": {"default_acl": "quarantine"},
    }
    for value in {p for s in sources for p in s.privacy_classes}:
        contract["privacy_class"] = value  # a declaration holds exactly one
    for mode in {s.cursor.mode for s in sources} - {"none"}:
        contract["cursor"] = {"kind": CURSOR_KIND[mode]}
    if any(s.provenance_required for s in sources):
        contract["provenance"] = {"required_fields": list(PROVENANCE_FIELDS)}
    return contract


def _mappings(declaration: ConnectorPackDeclaration) -> dict[str, Any]:
    return {
        source.name: {
            "ontology_class": source.class_iri,
            "key_fields": list(source.key_fields),
            "fields": {m.field: m.property_iri for m in source.field_mappings},
        }
        for source in declaration.sources
    }


def with_readable_contract(
    entries: tuple[ConnectorPackEntryContent, ...],
    declaration: ConnectorPackDeclaration,
) -> tuple[ConnectorPackEntryContent, ...]:
    """``entries`` with the declared contract where the engine projects it from."""
    if not any(source.privacy_classes for source in declaration.sources):
        return entries
    connector = declaration.connector
    body: dict[str, Any] = {"connector": connector}
    for entry in entries:
        if entry.uri == RESOURCES_URI:
            body = json.loads(entry.body)
    body["schema_mappings"] = {
        **body.get("schema_mappings", {}),
        **_mappings(declaration),
    }
    body["contract"] = _contract(declaration)
    added = [
        ConnectorPackEntryContent(
            kind=PackEntryKind.RESOURCE,
            uri=RESOURCES_URI,
            name="resources",
            media_type="application/json",
            body=json.dumps(body, sort_keys=True, separators=(",", ":")).encode(),
            output_schema=b'{"type":"object"}',
        )
    ]
    if not any(entry.kind in _PROJECTED for entry in entries):
        subject = f"urn:scion:{quote(connector, safe='')}:contract"
        label = "http://www.w3.org/2000/01/rdf-schema#label"
        added.append(
            ConnectorPackEntryContent(
                kind=PackEntryKind.SEED_PART,
                uri="seed://catalog",
                name="catalog",
                media_type="text/turtle",
                body=f'<{subject}> <{label}> "source contract" .\n'.encode(),
            )
        )
    return tuple(e for e in entries if e.uri != RESOURCES_URI) + tuple(added)
