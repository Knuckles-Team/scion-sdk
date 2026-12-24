"""The pack of a connector with link edges declares what the engine asks for."""

from types import SimpleNamespace

import pytest
from rdflib import RDFS, Graph, URIRef

from scion_sdk.ingest import unmapped
from scion_sdk.ingest.source_metadata import META_KEY
from scion_sdk.links.pack_vocabulary import (
    LinkVocabularyConflict,
    class_names,
    link_mapping,
    link_relations,
    links_turtle,
    typed_relations,
)
from scion_sdk.manifest.sources import IngestSourceSpec, SchemaMapping
from scion_sdk.mcp.derived_ontology import derived_ontologies, register_derived_ontology

pytestmark = pytest.mark.spec("SCION-SOURCE-INGEST-R926.24")

CORE = "https://knuckles-team.github.io/ontology/core#"
OWN = """@prefix : <https://knuckles-team.github.io/ontology/connector/demo#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
:Upstream a owl:Class .
"""


def _sources():
    return [
        IngestSourceSpec.model_validate(
            {
                "source_id": "demo-upstreams",
                "record_type": "Upstream",
                "id_field": "address",
                "tools": ("demo_upstreams",),
                "edges": [
                    {
                        "relationship": "hasHostnameKey",
                        "target_field": "address",
                        "contract": "network-edge-link",
                        "role": "peer",
                    }
                ],
            }
        )
    ]


def test_a_declared_edge_gives_the_property_with_its_domain_and_range():

    relations = link_relations(_sources())
    assert relations == [("Upstream", "hasHostnameKey")]
    graph = Graph().parse(
        data=links_turtle("demo", relations, [OWN], {}), format="turtle"
    )
    (prop,) = graph.subjects(RDFS.subPropertyOf, URIRef(f"{CORE}hasHostnameKey"))
    assert str(next(graph.objects(prop, RDFS.domain))).endswith("demo#Upstream")
    assert str(next(graph.objects(prop, RDFS.range))) == f"{CORE}LinkKey"


def test_no_edge_gives_no_ontology():
    assert links_turtle("demo", [], [OWN], {}) is None


def test_an_equal_definition_of_the_connector_is_not_declared_twice():
    own = OWN + (
        ":hasHostnameKey a owl:ObjectProperty ; rdfs:domain :Upstream ; "
        "rdfs:range :LinkKey .\n"
    )
    text = links_turtle("demo", link_relations(_sources()), [own], {})
    assert "hasHostnameKey" not in text


@pytest.mark.parametrize(
    "extra",
    [
        ":LinkKey a owl:Class .\n",
        ":hasHostnameKey a owl:ObjectProperty ; rdfs:domain :Upstream ; "
        "rdfs:range :Upstream .\n",
    ],
)
def test_a_different_definition_refuses(extra):
    with pytest.raises(LinkVocabularyConflict):
        links_turtle("demo", link_relations(_sources()), [OWN + extra], {})


def test_the_key_node_has_a_mapping():
    assert link_mapping().ontology_class == "LinkKey"


async def test_a_connector_without_link_edges_serves_no_link_ontology(tmp_path):
    from fastmcp import Client, FastMCP

    class Content:
        connector = "demo-mcp"
        package_root = tmp_path / "demo_no_sources"

    server = FastMCP("demo")
    register_derived_ontology(server, Content())
    async with Client(server) as client:
        assert await client.list_resources() == []


@pytest.mark.parametrize(
    ("ontology", "refusal"),
    [
        (OWN, ""),
        (OWN + ":LinkKey a owl:Class .\n", ""),
        (
            OWN + ":hasHostnameKey a owl:ObjectProperty ; rdfs:domain :Upstream ; "
            "rdfs:range :Upstream .\n",
            "declared with range Upstream",
        ),
        ("", ""),
    ],
)
async def test_the_served_connector_gives_the_ontology_or_refuses_the_read(
    tmp_path, ontology, refusal
):
    from fastmcp import Client, FastMCP
    from mcp.shared.exceptions import MCPError

    package = tmp_path / "demo_edges"
    (package / "ontology").mkdir(parents=True)
    (package / "ontology" / "demo.ttl").write_text(ontology)
    edge = _sources()[0]

    class Content:
        connector = "demo"
        package_root = package

    server = FastMCP("demo")

    @server.tool(
        meta={
            META_KEY: [
                {
                    "source_id": edge.source_id,
                    "record_type": edge.record_type,
                    "id_field": edge.id_field,
                    "edges": [
                        {
                            "relationship": "hasHostnameKey",
                            "target_field": "address",
                            "contract": "network-edge-link",
                            "role": "peer",
                        }
                    ],
                }
            ]
        }
    )
    def demo_upstreams() -> list[dict]:
        return []

    register_derived_ontology(server, Content())
    async with Client(server) as client:
        listed = {str(r.uri): r for r in await client.list_resources()}
        if not refusal:
            (body,) = await client.read_resource("ontology://demo/links.ttl")
            assert "hasHostnameKey" in body.text
            assert body.text in derived_ontologies(server, Content()).values()
        else:
            (only,) = listed
            with pytest.raises(MCPError, match=refusal):
                await client.read_resource(only)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.24")
@pytest.mark.parametrize(
    ("record_type", "ontology_class", "domain"),
    [
        ("Issue", "WorkItem", "WorkItem"),
        (
            "clarity-insight",
            "https://example.org/ontology/clarity#ClarityInsight",
            "ClarityInsight",
        ),
    ],
)
def test_a_relationship_hangs_on_the_class_of_the_mapping(
    record_type: str, ontology_class: str, domain: str
) -> None:
    mappings = {record_type: SchemaMapping(ontology_class=ontology_class, fields={})}
    own = (
        f"<https://example.org/ontology/clarity#{domain}> "
        "a <http://www.w3.org/2002/07/owl#Class> ."
    )

    text = links_turtle(
        "demo", [(record_type, "observesService")], [own], class_names(mappings)
    )

    graph = Graph().parse(data=text, format="turtle")
    domains = [str(value) for value in graph.objects(None, RDFS.domain)]
    assert [value.rsplit("#", 1)[-1] for value in domains] == [domain]


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.24")
def test_a_sent_relationship_names_the_class_of_its_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    declaration = SimpleNamespace(
        schema_mappings={"Issue": SchemaMapping(ontology_class="WorkItem", fields={})}
    )
    monkeypatch.setattr(unmapped, "_declaration", lambda _connector: declaration)

    assert unmapped.relation_domain("demo", "Issue") == "WorkItem"
    assert unmapped.relation_domain("demo", "Other") == "Other"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.24")
def test_an_edge_to_a_record_hangs_on_both_mapped_classes() -> None:
    source = IngestSourceSpec.model_validate(
        {
            "source_id": "demo-issues",
            "record_type": "Issue",
            "id_field": "id",
            "tools": ("demo_issues",),
            "edges": [
                {
                    "relationship": "authoredBy",
                    "target_field": "author",
                    "target_type": "Person",
                }
            ],
        }
    )
    classes = {"Issue": "WorkItem"}

    text = links_turtle("demo", [], [OWN], classes, typed_relations([source]))

    graph = Graph().parse(data=text, format="turtle")
    (prop,) = graph.subjects(RDFS.domain, URIRef(f"{CORE}WorkItem"))
    assert str(next(graph.objects(prop, RDFS.range))) == f"{CORE}Person"
    own = f"""@prefix : <{CORE}> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
:authoredBy a owl:ObjectProperty ; rdfs:domain :WorkItem ; rdfs:range :Person .
"""
    assert links_turtle("demo", [], [own], classes, typed_relations([source])) is None


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.24")
def test_an_edge_that_gets_no_property_is_named(
    caplog: pytest.LogCaptureFixture,
) -> None:
    typed = [("Issue", "authoredBy", "Ghost")]
    assert links_turtle("demo", [], [OWN], {}, typed) is None
    assert "demo: no property for the edge Issue.authoredBy" in caplog.text
