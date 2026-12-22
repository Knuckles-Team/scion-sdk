"""Give every declared record type a class and a schema mapping (SCION-SOURCE-INGEST-R926.25).

The engine takes a record only under a mapping that names a class. What a
connector declares itself stays. For the rest the SDK derives a class in the
connector's own namespace, with a stable id from the connector and the record
type, below the core's class for a provider-owned record.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from typing import Any

from scion_sdk.manifest.link_vocabulary import LINK_KEY_NODE_TYPE
from scion_sdk.manifest.model import SchemaMapping
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.privacy_rules import declared_secret_fields, names_private_field

__all__ = [
    "GENERAL_CLASS",
    "RecordClassConflict",
    "complete_mappings",
    "documents_without_text",
    "general_record_types",
    "records_turtle",
]

_CORE = "https://knuckles-team.github.io/ontology/core#"
_CONNECTOR = "https://knuckles-team.github.io/ontology/connector/"

#: The core's class for "a provider-owned structured metadata record".
GENERAL_CLASS = f"{_CORE}SourceRecord"

#: Record types the SDK's own streams emit, each a class of the core ontology.
_SHARED_PARENTS = {
    name: f"{_CORE}{name}"
    for name in (
        "OrganismObservation",
        "Taxon",
        "WeatherEvent",
        "WeatherObservation",
    )
}

_DATATYPES = {
    "integer": "xsd:integer",
    "number": "xsd:decimal",
    "boolean": "xsd:boolean",
}
_FORMATS = {"date-time": "xsd:dateTime", "date": "xsd:date", "uri": "xsd:anyURI"}


class RecordClassConflict(ValueError):
    """Two record types of one connector would get the same class."""


def _fragment(record_type: str) -> str:
    """The engine's node type for a class of this name."""
    return re.sub(r"[^A-Za-z0-9_]", "_", record_type)


def _iri(connector: str, record_type: str) -> str:
    return f"{_CONNECTOR}{connector}#{_fragment(record_type)}"


def _resolve(schema: Any, root: Mapping[str, Any], depth: int = 0) -> dict[str, Any]:
    if not isinstance(schema, dict) or depth > 8:
        return {}
    reference = schema.get("$ref")
    if isinstance(reference, str):
        node: Any = root
        for part in reference.removeprefix("#/").split("/"):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        return _resolve(node, root, depth + 1)
    for choice in schema.get("anyOf", ()):
        if isinstance(choice, dict) and choice.get("type") != "null":
            return _resolve(choice, root, depth + 1)
    return schema


def _record_properties(source: IngestSourceSpec, tool: Any) -> dict[str, Any]:
    """The declared properties of one record of ``source``, as its tool states them."""
    root = getattr(tool, "output_schema", None) or {}
    node = _resolve(root, root)
    for part in filter(None, source.records_path.split(".")):
        node = _resolve(node.get("properties", {}).get(part), root)
    if node.get("type") == "array":
        node = _resolve(node.get("items"), root)
    found = node.get("properties", {})
    return {name: _resolve(value, root) for name, value in found.items()}


def _private(name: str, schema: Mapping[str, Any], record_type: str) -> bool:
    """Whether a field is declared, or named as, a secret or personal value."""
    if schema.get("x-secret-bearing") or schema.get("format") == "password":
        return True
    return names_private_field(name, (record_type.lower(),))


def _properties_mapping(
    ontology_class: str,
    sources: list[IngestSourceSpec],
    tools: Mapping[str, Any],
) -> SchemaMapping:
    fields: dict[str, str] = {}
    datatypes: dict[str, str] = {}
    for source in sources:
        tool = tools.get(source.tools[0])
        declared = _record_properties(source, tool)
        secret = set(declared_secret_fields(tool))
        named = (source.id_field, source.title_field, source.text_field)
        for name in [*(n for n in named if n), *declared]:
            schema = declared.get(name, {})
            if name in secret or _private(name, schema, source.record_type):
                continue
            if schema.get("type") in {"object", "array"}:
                continue
            fields[name] = name
            datatype = _FORMATS.get(str(schema.get("format"))) or _DATATYPES.get(
                str(schema.get("type"))
            )
            if datatype:
                datatypes[name] = datatype
    return SchemaMapping(
        ontology_class=ontology_class, fields=fields, datatypes=datatypes
    )


def _completed(mapping: SchemaMapping | None, derived: SchemaMapping) -> SchemaMapping:
    """``mapping`` with what it leaves open filled from ``derived``."""
    if mapping is None:
        return derived
    if mapping.ontology_class:
        return mapping
    filled: dict[str, Any] = {"ontology_class": derived.ontology_class}
    if not mapping.fields:
        filled |= {"fields": derived.fields, "datatypes": derived.datatypes}
    return mapping.model_copy(update=filled)


def complete_mappings(
    connector: str,
    sources: Mapping[str, IngestSourceSpec],
    mappings: dict[str, SchemaMapping],
    own: dict[str, SchemaMapping],
    *,
    own_classes: Mapping[str, str],
    tools: Mapping[str, Any],
) -> None:
    """Fill ``mappings`` and ``own`` so every record type names a class.

    ``own_classes`` maps the local name of each class the connector's ontology
    declares to its IRI. A record type whose sources disagree on their mapping
    keeps no record-type mapping.

    Raises:
        RecordClassConflict: two record types would get the same class.
    """
    by_type: dict[str, list[IngestSourceSpec]] = {}
    for source in sources.values():
        by_type.setdefault(source.record_type, []).append(source)
    seen: dict[str, str] = {}
    for record_type in sorted({*by_type, *mappings} - {LINK_KEY_NODE_TYPE}):
        other = seen.setdefault(_fragment(record_type), record_type)
        if other != record_type:
            raise RecordClassConflict(
                f"{connector}: record types {other!r} and {record_type!r} "
                "would get the same class; rename one"
            )
        of_type = by_type.get(record_type, [])
        current = mappings.get(record_type)
        iri = (
            (current.ontology_class if current else None)
            or own_classes.get(record_type)
            or _iri(connector, record_type)
        )
        derived = _properties_mapping(iri, of_type, tools)
        disputed = (
            current is None
            and any(s.source_id in own for s in of_type)
            and len(
                {
                    own.get(s.source_id) and own[s.source_id].model_dump_json()
                    for s in of_type
                }
            )
            > 1
        )
        if not disputed:
            mappings[record_type] = _completed(current, derived)
        for source in of_type:
            if source.source_id in own:
                own[source.source_id] = _completed(own[source.source_id], derived)


def _generated(
    connector: str,
    mappings: Iterable[tuple[str, SchemaMapping]],
    own_classes: Mapping[str, str],
) -> dict[str, str]:
    """Each derived class IRI and the record type it stands for."""
    return {
        _iri(connector, record_type): record_type
        for record_type, mapping in mappings
        if mapping.ontology_class == _iri(connector, record_type)
        and record_type not in own_classes
    }


def _all_mappings(declaration: Any) -> list[tuple[str, SchemaMapping]]:
    types = {s.source_id: s.record_type for s in declaration.sources}
    return [
        *declaration.schema_mappings.items(),
        *((types[key], value) for key, value in declaration.source_mappings.items()),
    ]


def general_record_types(declaration: Any, own_classes: Mapping[str, str]) -> list[str]:
    """The record types whose class sits under the general class: work to improve."""
    generated = _generated(
        declaration.connector, _all_mappings(declaration), own_classes
    )
    return sorted(t for t in generated.values() if t not in _SHARED_PARENTS)


@lru_cache(maxsize=8)
def _document_classes(ontologies: tuple[str, ...]) -> frozenset[str]:
    """The names of the document classes these ontologies declare.

    Each list and read of a resource asks for them, and the parser takes tenths of a
    second for a large ontology. So the same texts are parsed once.
    """
    from rdflib import RDFS, Graph, URIRef

    graph = Graph()
    for text in ontologies:
        graph.parse(data=text, format="turtle")
    document = URIRef(f"{_CORE}Document")
    return frozenset(
        _fragment(str(found).rsplit("#", 1)[-1])
        for found in graph.transitive_subjects(RDFS.subClassOf, document)
    )


def documents_without_text(declaration: Any, ontologies: Iterable[str]) -> list[str]:
    """The record types declared as documents that map no field to a text.

    The engine reads a record of a document class as a document and refuses it
    without ``body`` or ``content_ref``, so every record of such a type is lost.
    """
    classes = _document_classes(tuple(ontologies))
    return sorted(
        {
            record_type
            for record_type, mapping in _all_mappings(declaration)
            if _fragment(str(mapping.ontology_class).rsplit("#", 1)[-1]) in classes
            and not {"body", "content_ref"} & set(mapping.fields.values())
        }
    )


def records_turtle(declaration: Any, own_classes: Mapping[str, str]) -> str | None:
    """The derived classes as Turtle, or ``None`` when there are none."""
    connector = declaration.connector
    generated = _generated(connector, _all_mappings(declaration), own_classes)
    if not generated:
        return None
    blocks = [
        f"<{_CONNECTOR}{connector}/records> a <http://www.w3.org/2002/07/owl#Ontology> ."
    ]
    for iri, record_type in sorted(generated.items()):
        parent = _SHARED_PARENTS.get(record_type, GENERAL_CLASS)
        blocks.append(
            f"<{iri}> a <http://www.w3.org/2002/07/owl#Class> ;\n"
            f'    <http://www.w3.org/2000/01/rdf-schema#label> "{_fragment(record_type)}" ;\n'
            f"    <http://www.w3.org/2000/01/rdf-schema#subClassOf> <{parent}> ."
        )
    return "\n\n".join(blocks) + "\n"
