"""Every declared record type gets a class and a mapping the engine takes."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest
from fastmcp import Client, FastMCP
from rdflib import Graph

from scion_sdk.ingest.live_declaration import build_declaration
from scion_sdk.ingest.record_classes import (
    GENERAL_CLASS,
    RecordClassConflict,
    _document_classes,
    complete_mappings,
    documents_without_text,
    general_record_types,
    records_turtle,
)
from scion_sdk.ingest.source_metadata import META_KEY
from scion_sdk.manifest.model import SchemaMapping
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.mcp.derived_ontology import register_derived_ontology

pytestmark = pytest.mark.spec("SCION-SOURCE-INGEST-R926.25")

NS = "https://knuckles-team.github.io/ontology/connector/demo#"


class Tool:
    meta: ClassVar[dict] = {"secretFields": ["token"]}
    output_schema: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "size": {"type": "integer"},
                        "seen": {"type": "string", "format": "date-time"},
                        "token": {"type": "string"},
                        "email": {"type": "string"},
                        "key": {"type": "string", "x-secret-bearing": True},
                    },
                },
            }
        },
    }

    def __init__(self, name):
        self.name = name


def declare(*record_types, mappings=None, own=None):
    declared = {
        "SOURCES": [
            {
                META_KEY: [
                    {
                        "tool": f"demo_{i}",
                        "source_id": f"demo-{i}",
                        "record_type": record_type,
                        "id_field": "id",
                        "records_path": "items",
                    }
                ]
            }
            for i, record_type in enumerate(record_types)
        ],
        "SCHEMA_MAPPINGS": mappings or {},
        "ONTOLOGY_CLASSES": own or {},
    }
    tools = [Tool(f"demo_{i}") for i, _ in enumerate(record_types)]
    return build_declaration("demo", tools, declared=declared)


def test_an_unnamed_type_gets_a_class_and_public_properties_only():
    declaration = declare("Box")
    mapping = declaration.schema_mappings["Box"]
    assert mapping.ontology_class == f"{NS}Box"
    assert sorted(mapping.fields) == ["id", "seen", "size"]
    assert mapping.datatypes == {"seen": "xsd:dateTime", "size": "xsd:integer"}
    assert f"<{GENERAL_CLASS}>" in records_turtle(declaration, {})
    assert general_record_types(declaration, {}) == ["Box"]


def test_what_the_connector_declares_stays():
    declaration = declare(
        "Box",
        "Lid",
        mappings={"Box": {"ontology_class": "Document", "fields": {"id": "id"}}},
        own={"Lid": f"{NS}Lid"},
    )
    assert declaration.schema_mappings["Box"].ontology_class == "Document"
    assert declaration.schema_mappings["Box"].fields == {"id": "id"}
    assert declaration.schema_mappings["Lid"].ontology_class == f"{NS}Lid"
    assert records_turtle(declaration, {"Lid": f"{NS}Lid"}) is None


def test_a_mapping_without_a_class_keeps_its_fields():
    declaration = declare("Box", mappings={"Box": {"fields": {"id": "name"}}})
    mapping = declaration.schema_mappings["Box"]
    assert (mapping.ontology_class, mapping.fields) == (f"{NS}Box", {"id": "name"})


def test_a_shared_sdk_type_sits_under_its_core_class():
    declaration = declare("Taxon")
    assert "core#Taxon>" in records_turtle(declaration, {})
    assert general_record_types(declaration, {}) == []


def test_two_types_with_one_class_stop_the_build():
    with pytest.raises(RecordClassConflict, match="'Box A' and 'Box_A'"):
        declare("Box A", "Box_A")


def test_a_disputed_type_keeps_no_record_type_mapping():
    spec = IngestSourceSpec(
        source_id="one", record_type="Box", id_field="id", tools=("demo_0",)
    )
    two = spec.model_copy(update={"source_id": "two"})
    own = {
        "one": SchemaMapping(fields={"id": "a"}),
        "two": SchemaMapping(fields={"id": "b"}),
    }
    mappings: dict[str, SchemaMapping] = {}
    complete_mappings(
        "demo", {"one": spec, "two": two}, mappings, own, own_classes={}, tools={}
    )
    assert mappings == {}
    assert [own[k].ontology_class for k in ("one", "two")] == [f"{NS}Box"] * 2


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.25")
def test_a_document_kind_without_text_is_named() -> None:
    def mapping(ontology_class: str, *targets: str) -> SchemaMapping:
        return SchemaMapping(
            ontology_class=ontology_class, fields={name: name for name in targets}
        )

    declaration = SimpleNamespace(
        connector="demo",
        sources=[],
        source_mappings={},
        schema_mappings={
            "Paper": mapping("Document", "abstract"),
            "Page": mapping("Document", "body"),
            "Scan": mapping("Document", "content_ref"),
            "Hit": mapping("Finding", "url"),
            "Asset": mapping("Asset", "url"),
        },
    )
    core = "https://knuckles-team.github.io/ontology/core#"
    own = (
        f"<{core}Finding> "
        f"<http://www.w3.org/2000/01/rdf-schema#subClassOf> <{core}Document> ."
    )

    assert documents_without_text(declaration, [own]) == ["Hit", "Paper"]
    # Another ontology is read, also when the first one is remembered.
    assert documents_without_text(declaration, []) == ["Paper"]
    assert documents_without_text(declaration, [own]) == ["Hit", "Paper"]


async def test_many_lists_and_reads_parse_an_ontology_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The provider runs at every list and read; only another text is parsed again."""
    parsed: list[str] = []
    parse = Graph.parse

    def counted(self: Graph, *args: Any, **kwargs: Any) -> Any:
        parsed.append(kwargs["data"])
        return parse(self, *args, **kwargs)

    monkeypatch.setattr(Graph, "parse", counted)
    ontology = tmp_path / "ontology" / "demo.ttl"
    ontology.parent.mkdir()
    server = FastMCP("demo")

    @server.resource("text://demo/one")
    def one() -> str:
        return "one"

    register_derived_ontology(
        server, SimpleNamespace(connector="demo", package_root=tmp_path)
    )
    texts = [
        f"<urn:demo:{name}> a <http://www.w3.org/2002/07/owl#Class> ."
        for name in ("First", "Second")
    ]
    for text in texts:
        ontology.write_text(text)
        async with Client(server) as client:
            for _ in range(3):
                await client.list_resources()
                await client.read_resource("text://demo/one")
    assert parsed == texts


def test_nobody_can_change_what_is_remembered() -> None:
    assert isinstance(_document_classes(()), frozenset)
