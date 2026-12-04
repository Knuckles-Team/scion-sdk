"""The schema-individual rule: a schema member holds vocabulary, never instance data.

SCION-CONNECTOR-CONTROL-R936.1. The rule is ``MEDULLA-TYPED-PACKS-R821.1`` and the
engine refuses a pack that breaks it with ``ATTACH_PACK_SCHEMA_INSTANCE_DATA``. The SDK
applies the same rule when a connector's tests run and when its pack is built, so the
connector learns before the engine does. The lists below are data copied from the engine
rule; ``tests/test_schema_individuals.py`` runs the engine's table against them.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from rdflib import RDF, BNode, Graph, URIRef

from scion_sdk.ontology_namespaces import CORE_NAMESPACE, module_namespace

__all__ = [
    "ENGINE_DECLARATION_CLASSES",
    "ENGINE_DECLARATION_NAMESPACES",
    "META_NAMESPACES",
    "SchemaIndividual",
    "first_schema_individual",
    "schema_individual_finding",
    "schema_member_findings",
]

#: Types in these namespaces are vocabulary (``owl:NamedIndividual`` is the exception).
META_NAMESPACES: tuple[str, ...] = (
    "http://www.w3.org/2002/07/owl#",
    "http://www.w3.org/2000/01/rdf-schema#",
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "http://www.w3.org/ns/shacl#",
    "http://www.w3.org/2001/XMLSchema#",
)
_NAMED_INDIVIDUAL = "http://www.w3.org/2002/07/owl#NamedIndividual"

#: The declaration vocabularies the engine reads from a pack ontology member itself
#: (access contracts, ingest contract and surface links, virtual mappings).
ENGINE_DECLARATION_NAMESPACES: tuple[str, ...] = (
    module_namespace("access"),
    module_namespace("connector-pack"),
    module_namespace("virtual-graph"),
)
#: The object-model declaration classes the engine reads from a pack ontology member.
ENGINE_DECLARATION_CLASSES: frozenset[str] = frozenset(
    f"{CORE_NAMESPACE}{name}"
    for name in ("ValueType", "LinkType", "JunctionLink", "Interface")
)

CODE = "ATTACH_PACK_SCHEMA_INSTANCE_DATA"


@dataclass(frozen=True)
class SchemaIndividual:
    """The first offending subject of a schema member and its smallest offending class."""

    subject: str
    class_iri: str


def _is_vocabulary_type(iri: str) -> bool:
    if iri == _NAMED_INDIVIDUAL:
        return False
    return (
        iri.startswith(META_NAMESPACES)
        or iri.startswith(ENGINE_DECLARATION_NAMESPACES)
        or iri in ENGINE_DECLARATION_CLASSES
    )


def first_schema_individual(graph: Graph) -> SchemaIndividual | None:
    """The first individual of ``graph`` by the engine rule, or ``None``.

    A subject is an individual when any ``rdf:type`` IRI is neither vocabulary nor an
    engine declaration type. Named subjects order by IRI, then blank nodes by label.
    """
    offending: dict[str, list[str]] = {}
    blanks: dict[str, list[str]] = {}
    for subject, kind in graph.subject_objects(RDF.type):
        if not isinstance(kind, URIRef) or _is_vocabulary_type(str(kind)):
            continue
        target = blanks if isinstance(subject, BNode) else offending
        target.setdefault(str(subject), []).append(str(kind))
    for table in (offending, blanks):
        if table:
            subject = min(table)
            return SchemaIndividual(subject, min(table[subject]))
    return None


def schema_individual_finding(uri: str, individual: SchemaIndividual) -> str:
    """The refusal text, with the engine's code as its first token."""
    return (
        f"{CODE}: {uri} types subject {individual.subject} "
        f"with class {individual.class_iri}; instance data ships as the seed catalog"
    )


def schema_member_findings(members: Iterable[tuple[str, str]]) -> list[str]:
    """The findings of ``(uri, turtle)`` schema members, in URI order, one per member."""
    findings: list[str] = []
    for uri, text in sorted(members):
        graph = Graph()
        graph.parse(data=text, format="turtle")
        individual = first_schema_individual(graph)
        if individual is not None:
            findings.append(schema_individual_finding(uri, individual))
    return findings
