"""What a connector pack needs so the engine takes the declared link edges.

The engine accepts a record only under a mapping the pack declares, and a
relationship only when the pack's ontology names it as an object property with
one domain and one range. Both follow from the declared link edges, so the SDK
derives them and no connector writes them (SCION-SOURCE-INGEST-R926.24).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping

from scion_sdk.manifest.link_vocabulary import LINK_KEY_NODE_TYPE
from scion_sdk.manifest.model import SchemaMapping
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.ontology.core_catalog import declared_classes

__all__ = ["LinkVocabularyConflict", "link_mapping", "link_relations", "links_turtle"]

_CORE = "https://knuckles-team.github.io/ontology/core#"
_CONNECTOR = "https://knuckles-team.github.io/ontology/connector/"
_logger = logging.getLogger(__name__)


class LinkVocabularyConflict(ValueError):
    """A connector defines a link term differently from the derived one."""


def link_relations(sources: Iterable[IngestSourceSpec]) -> list[tuple[str, str]]:
    """``(record type, relationship)`` for every declared edge to a key node."""
    return sorted(
        {
            (spec.record_type, edge.relationship)
            for spec in sources
            for edge in spec.edges
            if edge.contract is not None and edge.role is not None
        }
    )


def typed_relations(
    sources: Iterable[IngestSourceSpec],
) -> list[tuple[str, str, str]]:
    """``(record type, relationship, target type)`` of every edge to a record."""
    return sorted(
        {
            (spec.record_type, edge.relationship, edge.target_type)
            for spec in sources
            for edge in spec.edges
            if edge.contract is None and edge.target_type is not None
        }
    )


def link_mapping() -> SchemaMapping:
    """The mapping of the shared key node."""
    return SchemaMapping(
        ontology_class=LINK_KEY_NODE_TYPE,
        fields={"contract": "xsd:string", "key": "xsd:string"},
    )


def _local(iri: str) -> str:
    return iri.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


def class_names(mappings: Mapping[str, SchemaMapping]) -> dict[str, str]:
    """The class of each mapped record type: the name a relationship's domain has."""
    return {
        record_type: _local(mapping.ontology_class)
        for record_type, mapping in mappings.items()
        if mapping.ontology_class
    }


def links_turtle(
    connector: str,
    relations: list[tuple[str, str]],
    ontologies: Iterable[str],
    record_classes: Mapping[str, str],
    typed: list[tuple[str, str, str]] | None = None,
) -> str | None:
    """The derived relationships as Turtle, or ``None`` when there are none.

    A relationship the connector's own ontology already declares with the same
    domain and range is not declared a second time. An edge in ``typed`` gets a
    property too, unless the ontology declares one for its domain, a class is
    missing, or two record types of one class give it different ranges.

    Raises:
        LinkVocabularyConflict: the connector's ontology declares a key class of
            its own or one of these relationships with another range, or no class
            exists for a record type.
    """
    if not relations and not typed:
        return None
    from rdflib import OWL, RDF, RDFS, Graph, URIRef

    own = Graph()
    for text in ontologies:
        own.parse(data=text, format="turtle")
    classes = {
        _local(str(s)): str(s)
        for s in own.subjects(RDF.type, OWL.Class)
        if isinstance(s, URIRef)
    }
    if LINK_KEY_NODE_TYPE in classes:
        raise LinkVocabularyConflict(
            f"{connector}: the ontology declares its own {LINK_KEY_NODE_TYPE} class; "
            "remove it, the SDK uses the core class"
        )
    declared: dict[tuple[str, str], str] = {}
    for prop in own.subjects(RDF.type, OWL.ObjectProperty):
        domains = list(own.objects(prop, RDFS.domain))
        ranges = list(own.objects(prop, RDFS.range))
        if len(domains) == 1 == len(ranges) and isinstance(domains[0], URIRef):
            declared[(_local(str(domains[0])), _local(str(prop)))] = _local(
                str(ranges[0])
            )
    blocks = []
    keyed = sorted(
        {
            (record_classes.get(kind, kind), relationship)
            for kind, relationship in relations
        }
    )
    for record_type, relationship in keyed:
        found = declared.get((record_type, relationship))
        if found == LINK_KEY_NODE_TYPE:
            continue
        if found is not None:
            raise LinkVocabularyConflict(
                f"{connector}: {record_type}.{relationship} is declared with range "
                f"{found}, a link edge ends at {LINK_KEY_NODE_TYPE}"
            )
        core = f"{_CORE}{record_type}"
        domain = classes.get(record_type) or (
            core if core in declared_classes() else None
        )
        if domain is None:
            raise LinkVocabularyConflict(
                f"{connector}: {record_type}.{relationship} needs a class named "
                f"{record_type} in the connector's ontology or in the core catalog"
            )
        blocks.append(
            f"<{_CONNECTOR}{connector}/links/{record_type}#{relationship}> "
            f"a <{OWL.ObjectProperty}> ;\n"
            f"    <{RDFS.subPropertyOf}> <{_CORE}{relationship}> ;\n"
            f"    <{RDFS.domain}> <{domain}> ;\n"
            f"    <{RDFS.range}> <{_CORE}{LINK_KEY_NODE_TYPE}> ."
        )

    def class_of(record_type: str) -> str | None:
        name = record_classes.get(record_type, record_type)
        core = f"{_CORE}{name}"
        return classes.get(name) or (core if core in declared_classes() else None)

    ranges_of: dict[tuple[str, str], set[tuple[str | None, str | None]]] = {}
    for record_type, relationship, target in typed or ():
        domain_name = record_classes.get(record_type, record_type)
        ranges_of.setdefault((domain_name, relationship), set()).add(
            (class_of(record_type), class_of(target))
        )
    for (domain_name, relationship), ends in sorted(ranges_of.items()):
        if (domain_name, relationship) in declared:
            continue
        domain, target_class = next(iter(ends))
        if len(ends) != 1 or domain is None or target_class is None:
            _logger.warning(
                "%s: no property for the edge %s.%s: %s",
                connector,
                domain_name,
                relationship,
                "two target classes" if len(ends) != 1 else "a class is missing",
            )
            continue
        blocks.append(
            f"<{_CONNECTOR}{connector}/edges/{domain_name}#{relationship}> "
            f"a <{OWL.ObjectProperty}> ;\n"
            f"    <{RDFS.domain}> <{domain}> ;\n"
            f"    <{RDFS.range}> <{target_class}> ."
        )
    if not (relations or blocks):
        return None
    header = f"<{_CONNECTOR}{connector}/links> a <{OWL.Ontology}> ."
    return "\n\n".join([header, *blocks]) + "\n"
