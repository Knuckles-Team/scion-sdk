"""The schema-individual rule (SCION-CONNECTOR-CONTROL-R936.1)."""

from __future__ import annotations

import pytest
from rdflib import Graph

from scion_sdk.artifacts.schema_individuals import (
    ENGINE_DECLARATION_CLASSES,
    ENGINE_DECLARATION_NAMESPACES,
    META_NAMESPACES,
    SchemaIndividual,
    first_schema_individual,
    schema_individual_finding,
    schema_member_findings,
)

PREFIXES = """\
@prefix : <https://knuckles-team.github.io/ontology/core#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix acc: <https://knuckles-team.github.io/ontology/access#> .
@prefix x: <https://example.invalid/pack#> .
"""
EXAMPLE = "https://example.invalid/pack#"
CORE = "https://knuckles-team.github.io/ontology/core#"

# One table of cases; the engine runs the same rows against its own implementation.
CASES = [
    ("x:C a owl:Class .", None),
    ("x:p a owl:ObjectProperty .", None),
    ("x:S a sh:NodeShape .", None),
    ("<https://example.invalid/o> a owl:Ontology .", None),
    ("x:a a acc:ReadOperation .", None),
    (":V a :ValueType .", None),
    ("x:i a x:Thing .", SchemaIndividual(EXAMPLE + "i", EXAMPLE + "Thing")),
    (
        "x:i a owl:NamedIndividual .",
        SchemaIndividual(
            EXAMPLE + "i", "http://www.w3.org/2002/07/owl#NamedIndividual"
        ),
    ),
    ("x:C a owl:Class, x:Thing .", SchemaIndividual(EXAMPLE + "C", EXAMPLE + "Thing")),
    ("x:z a x:B, x:A . x:a a x:C .", SchemaIndividual(EXAMPLE + "a", EXAMPLE + "C")),
    ("[] a x:Thing .", SchemaIndividual("", EXAMPLE + "Thing")),
]


def _graph(body: str) -> Graph:
    graph = Graph()
    graph.parse(data=PREFIXES + body, format="turtle")
    return graph


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.1")
@pytest.mark.parametrize(("body", "expected"), CASES)
def test_the_rule_matches_the_engine_table(body, expected) -> None:
    found = first_schema_individual(_graph(body))
    if expected is None:
        assert found is None
    else:
        assert found is not None
        assert found.class_iri == expected.class_iri
        if expected.subject:
            assert found.subject == expected.subject


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.1")
def test_engine_declaration_classes_are_the_object_model_set() -> None:
    assert {
        CORE + name for name in ("ValueType", "LinkType", "JunctionLink", "Interface")
    } == ENGINE_DECLARATION_CLASSES


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.1")
def test_findings_name_the_code_member_subject_and_class() -> None:
    (finding,) = schema_member_findings(
        [
            ("ontology://c/a.ttl", PREFIXES + "x:i a x:Thing ."),
            ("ontology://c/b.ttl", PREFIXES + "x:C a owl:Class ."),
        ]
    )
    assert finding.startswith("ATTACH_PACK_SCHEMA_INSTANCE_DATA: ontology://c/a.ttl")
    assert EXAMPLE + "i" in finding and EXAMPLE + "Thing" in finding


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.1")
def test_declaration_namespaces_and_finding_text() -> None:
    assert all(ns.endswith(("#", "/")) for ns in META_NAMESPACES)
    assert {ns.rsplit("/", 1)[-1] for ns in ENGINE_DECLARATION_NAMESPACES} == {
        "access#",
        "connector-pack#",
        "virtual-graph#",
    }
    text = schema_individual_finding(
        "shapes://c/s.ttl", SchemaIndividual("urn:a", "urn:B")
    )
    assert text == (
        "ATTACH_PACK_SCHEMA_INSTANCE_DATA: shapes://c/s.ttl types subject urn:a "
        "with class urn:B; instance data ships as the seed catalog"
    )
