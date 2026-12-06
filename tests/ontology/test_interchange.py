"""The portable schema is frozen and every codec refusal names its code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scion_sdk.ontology.interchange import (
    ONTOLOGY_CODEC_INVALID,
    ONTOLOGY_CODEC_LOSSY,
    ONTOLOGY_CODEC_UNSUPPORTED,
    OntologyCodecError,
    PortableClass,
    PortableConversion,
    PortableProperty,
    PortableSchema,
    TurtleConversion,
    from_portable,
    to_portable,
)

FIXTURE = Path(__file__).parent / "fixtures" / "kinship.portable.json"
CLASS_IRI = "https://example.org/kinship#Person"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R936.1")
def test_portable_schema_is_frozen_and_each_codec_refusal_names_its_code() -> None:
    schema = PortableSchema()
    assert schema.classes == ()
    assert schema.properties == ()
    assert schema.disjoint == ()
    with pytest.raises(ValidationError):
        schema.classes = (PortableClass(iri=CLASS_IRI),)
    with pytest.raises(ValidationError):
        PortableProperty(iri=CLASS_IRI, min_cardinality=-1)
    with pytest.raises(ValidationError):
        PortableProperty(iri=CLASS_IRI, min_cardinality=3, max_cardinality=2)

    # INVALID: a document that does not parse or breaks a bound.
    for bad in (
        "{not json at all",
        "",
        json.dumps({"classes": [{"iri": CLASS_IRI, "extra": 1}]}),
        json.dumps({"classes": [{"iri": ""}]}),
        json.dumps(
            {
                "classes": [
                    {"iri": CLASS_IRI},
                    {"iri": CLASS_IRI},
                ]
            }
        ),
        json.dumps(
            {"disjoint": [["https://example.org/x#A", "https://example.org/x#B"]]}
        ),
    ):
        with pytest.raises(OntologyCodecError) as refused:
            from_portable(bad)
        assert refused.value.code == ONTOLOGY_CODEC_INVALID

    # UNSUPPORTED: a construct the flat Turtle format does not know.
    with pytest.raises(OntologyCodecError) as refused:
        from_portable({"classes": [{"iri": "Person"}]})
    assert refused.value.code == ONTOLOGY_CODEC_UNSUPPORTED
    with pytest.raises(OntologyCodecError) as refused:
        to_portable('_:b1 <http://www.w3.org/2000/01/rdf-schema#label> "x" .')
    assert refused.value.code == ONTOLOGY_CODEC_UNSUPPORTED

    # LOSSY: a lossless conversion of a document whose report is not empty.
    multiline = json.dumps(
        {"classes": [{"iri": "https://example.org/x#A", "comment": "one\ntwo"}]}
    )
    reported = from_portable(multiline)
    assert reported.loss_report
    with pytest.raises(OntologyCodecError) as refused:
        from_portable(multiline, lossless=True)
    assert refused.value.code == ONTOLOGY_CODEC_LOSSY
    with pytest.raises(OntologyCodecError) as refused:
        to_portable(
            "<https://example.org/x#A> "
            "<http://www.w3.org/2000/01/rdf-schema#seeAlso> "
            "<https://example.org/x#B> .",
            lossless=True,
        )
    assert refused.value.code == ONTOLOGY_CODEC_LOSSY

    # A YAML document loads through the same entry point.
    yaml_document = from_portable(
        "classes:\n  - iri: https://example.org/y#B\n    label: B\n"
    )
    assert yaml_document.loss_report == ()
    assert "https://example.org/y#B" in yaml_document.turtle
    assert 'rdfs:label "B"' in yaml_document.turtle
    assert isinstance(yaml_document, TurtleConversion)
    assert isinstance(to_portable(yaml_document.turtle), PortableConversion)
