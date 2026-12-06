"""Served proof: the portable kinship document converts to Turtle losslessly.

The recording is the fixture the engine commits: the exact Turtle
``from_portable`` produces from ``fixtures/kinship.portable.json``, with
the loss report empty and a second run producing the same bytes.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scion_sdk.ontology.interchange import (
    PortableSchema,
    from_portable,
    to_portable,
)
from scion_sdk.turtle_reader import RDF_TYPE, parse_graph

FIXTURE = Path(__file__).parent / "fixtures" / "kinship.portable.json"
RECORDED = Path(__file__).parent / "recorded" / "kinship.from_portable.ttl"

_OWL = "http://www.w3.org/2002/07/owl#"
_RDFS = "http://www.w3.org/2000/01/rdf-schema#"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.7")
def test_portable_kinship_converts_to_turtle_with_an_empty_loss_report() -> None:
    document = FIXTURE.read_text()
    schema = json.loads(document)
    first = from_portable(document)

    # The loss report is empty and the recording is the exact bytes.
    assert first.loss_report == ()
    assert first.turtle == RECORDED.read_text()

    # The Turtle declares the same classes, properties, domains, ranges
    # and cardinalities as the portable document.
    graph = parse_graph(first.turtle)
    for entry in schema["classes"]:
        assert entry["iri"] in graph
        assert _OWL + "Class" in graph[entry["iri"]][RDF_TYPE]
        if entry.get("label"):
            assert graph[entry["iri"]][_RDFS + "label"] == [entry["label"]]
        if entry.get("comment"):
            assert graph[entry["iri"]][_RDFS + "comment"] == [entry["comment"]]
    for entry in schema["properties"]:
        assert _OWL + "ObjectProperty" in graph[entry["iri"]][RDF_TYPE]
        if entry.get("domain"):
            assert graph[entry["iri"]][_RDFS + "domain"] == [entry["domain"]]
        if entry.get("range"):
            assert graph[entry["iri"]][_RDFS + "range"] == [entry["range"]]
        if entry.get("min_cardinality"):
            assert graph[entry["iri"]][_OWL + "minCardinality"] == [
                entry["min_cardinality"]
            ]
        if entry.get("max_cardinality") is not None:
            assert graph[entry["iri"]][_OWL + "maxCardinality"] == [
                entry["max_cardinality"]
            ]
    for pair in schema["disjoint"]:
        assert pair[1] in graph[pair[0]][_OWL + "disjointWith"]

    # The conversion back through to_portable is equal on the lossless
    # subset, and a second run produces the same bytes.
    back = to_portable(first.turtle)
    assert back.loss_report == ()
    assert back.schema == PortableSchema.model_validate(schema)
    assert from_portable(document).turtle == first.turtle
