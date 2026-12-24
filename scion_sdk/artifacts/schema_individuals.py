"""The schema-individual rule: a schema member holds vocabulary, never instance data.

SCION-CONNECTOR-CONTROL-R999.1. The rule is ``MEDULLA-TYPED-PACKS-R821.1`` and the
engine refuses a pack that breaks it with ``ATTACH_PACK_SCHEMA_INSTANCE_DATA``. The SDK
applies the same rule when a connector's tests run and when its pack is built, so the
connector learns before the engine does. The lists below are data copied from the engine
rule; ``tests/test_schema_individuals.py`` runs the engine's table against them.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from scion_sdk.ontology.turtle_triples import Term, Verb, read_statements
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
_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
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


def _typed(subject: str, verbs: Sequence[Verb]) -> Iterator[tuple[str, str]]:
    """``(subject, class)`` of every type stated here; a blank node is ``_:<place>``."""
    for verb in verbs:
        for term in verb.objects:
            if verb.predicate.iri == _TYPE and term.iri:
                yield subject, term.iri
            yield from _typed_inside(term)


def _typed_inside(term: Term) -> Iterator[tuple[str, str]]:
    yield from _typed(f"_:{term.start}", term.inner)
    for member in term.members or ():
        yield from _typed_inside(member)


def first_schema_individual(turtle: str) -> SchemaIndividual | None:
    """The first individual of a Turtle text by the engine rule, or ``None``.

    A subject is an individual when any ``rdf:type`` IRI is neither vocabulary nor an
    engine declaration type. Named subjects order by IRI, then blank nodes by place.

    Raises:
        TurtleSyntaxError: the text is no Turtle.
    """
    offending: dict[str, list[str]] = {}
    blanks: dict[str, list[str]] = {}
    for statement in read_statements(turtle):
        term = statement.subject
        subject = term.iri or f"_:{term.start}"
        for found, kind in (*_typed(subject, statement.verbs), *_typed_inside(term)):
            if not _is_vocabulary_type(kind):
                target = blanks if found.startswith("_:") else offending
                target.setdefault(found, []).append(kind)
    for table in (offending, blanks):
        if table:
            first = min(table)
            return SchemaIndividual(first, min(table[first]))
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
        individual = first_schema_individual(text)
        if individual is not None:
            findings.append(schema_individual_finding(uri, individual))
    return findings
