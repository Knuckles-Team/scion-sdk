"""What the engine refuses in an ontology is not served and never released.

SCION-CONNECTOR-CONTROL-R999.15, SCION-CONNECTOR-CONTROL-R999.16.
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import pytest
from connector_dist import build
from fastmcp import Client, FastMCP
from live_engine import live_ingest  # noqa: F401
from live_pack import enroll, import_pack, importer_client
from rdflib import OWL, RDF, RDFS, Graph, URIRef

from scion_sdk.connector import build_server
from scion_sdk.manifest.link_vocabulary import LINK_KEY_NODE_TYPE
from scion_sdk.mcp.content import ConnectorContent, register_ontology_resources
from scion_sdk.ontology.contradictions import (
    _RESTRICTING,
    DroppedParent,
    contradictory_individuals,
    contradictory_parents,
    parents_to_drop,
    says_little,
)
from scion_sdk.ontology.core_catalog import declared_classes
from scion_sdk.ontology.served_ontology import (
    faults_to_choose,
    ontology_faults,
    own_classes,
    read_ontology_files,
    served_ontologies,
)

ROOT = "https://knuckles-team.github.io/ontology/"
CORE = f"{ROOT}core#"
OWN = f"{ROOT}connector/demo#"
PREFIXES = f"""\
@prefix : <{OWN}> .
@prefix kg: <{CORE}> .
@prefix infra: <{ROOT}infrastructure#> .
@prefix cp: <{ROOT}connector-pack#> .
@prefix vg: <{ROOT}virtual-graph#> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix bfo: <http://purl.obolibrary.org/obo/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
"""

served = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.15")
found = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.16")


def _graph(text: str) -> Graph:
    return Graph().parse(data=text, format="turtle")


def _one(text: str) -> str:
    return served_ontologies("demo", {"demo.ttl": PREFIXES + text})["demo.ttl"]


@served
def test_a_text_without_a_fault_keeps_its_bytes() -> None:
    text = PREFIXES + "# a note\n:A a owl:Class ;; rdfs:subClassOf kg:File .\n"
    assert served_ontologies("demo", {"demo.ttl": text}) == {"demo.ttl": text}


@served
@pytest.mark.parametrize(
    ("parents", "kept"),
    [
        ("kg:Concept, kg:Observation", "kg:Observation"),
        ("bfo:BFO_0000015, kg:Activity", "kg:Activity"),
        ("kg:Job, infra:Workload", "infra:Workload"),
        ("kg:File, kg:Blob", "kg:File"),
        ("kg:Blob, kg:File", "kg:Blob"),
        ("kg:Concept, bfo:BFO_0000002, kg:Observation", "kg:Observation"),
    ],
)
def test_the_parent_that_says_the_most_stays(parents: str, kept: str) -> None:
    text = f":A a owl:Class ; # note\n  rdfs:subClassOf {parents} ; rdfs:label 'A' .\n"
    result = _one(text)
    assert contradictory_parents([result]) == []
    left = _graph(result).objects(URIRef(f"{OWN}A"), RDFS.subClassOf)
    assert list(left) == list(
        _graph(PREFIXES + f":x :y {kept} .").objects(predicate=URIRef(f"{OWN}y"))
    )
    assert "# note" in result and "rdfs:label 'A'" in result


@served
def test_parents_in_two_files_are_judged_together_and_where_the_fault_is() -> None:
    files = {
        "a.ttl": PREFIXES + ":Matter a owl:Class ; rdfs:subClassOf kg:Activity .",
        "b.ttl": PREFIXES + ":Matter rdfs:subClassOf bfo:BFO_0000015 .\n"
        ":Labour a owl:Class ; rdfs:subClassOf :Matter .",
    }
    assert parents_to_drop(files.values()) == [
        DroppedParent(
            f"{OWN}Matter",
            "http://purl.obolibrary.org/obo/BFO_0000015",
            (f"{CORE}Activity",),
        )
    ]
    texts = served_ontologies("demo", files)
    assert texts["a.ttl"] == files["a.ttl"]
    assert (URIRef(f"{OWN}Labour"), RDFS.subClassOf, URIRef(f"{OWN}Matter")) in _graph(
        texts["b.ttl"]
    )
    assert contradictory_parents(texts.values()) == []


@served
def test_a_contradiction_that_is_no_plain_parent_stays_a_finding() -> None:
    text = PREFIXES + (
        ":A a owl:Class ; owl:equivalentClass kg:File ; rdfs:subClassOf ["
        " owl:intersectionOf ( kg:Blob :Other ) ] ."
    )
    assert parents_to_drop([text]) == []
    assert served_ontologies("demo", {"demo.ttl": text})["demo.ttl"] == text
    assert any("CONTRADICTORY_PARENTS" in f for f in ontology_faults({"d.ttl": text}))


@served
def test_no_approval_and_no_engine_stamp_is_served() -> None:
    text = (
        ":m a vg:VirtualMapping ; vg:approved true .\n"
        ':n vg:approved true , false ; rdfs:label "n" .\n'
        ":o vg:approved false .\n"
        ':p vg:approved "true"^^<http://www.w3.org/2001/XMLSchema#boolean> .\n'
        ":q :has [ vg:approved true ] , [ rdfs:label 'q' ; vg:approved true ; ] .\n"
        "[ rdfs:label 'r' ] vg:approved true .\n"
        ':c a cp:Connector ; cp:componentId "x" ; cp:entryRevision 1 ; cp:packDigest "d" ;'
        ' cp:lifecycle "published" ; cp:providesFeature :f .\n'
    )
    result = _one(text)
    assert "approved true" not in result and '"true"' not in result
    graph = _graph(result)
    # Of six triples with true and four stamps none is left; every other one is.
    assert len(graph) == len(_graph(PREFIXES + text)) - 6 - 4
    assert (
        len(list(graph.triples((None, URIRef(f"{ROOT}virtual-graph#approved"), None))))
        == 2
    )


@served
def test_an_own_key_class_becomes_the_core_one_in_every_file() -> None:
    files = {
        "demo.ttl": PREFIXES
        + ":LinkKey a owl:Class ; rdfs:subClassOf kg:Resource .\n"
        + ":hasLinkKey a owl:ObjectProperty ; rdfs:domain :A ; rdfs:range :LinkKey .\n"
        + ":A a owl:Class ; rdfs:subClassOf kg:File .\n",
        "shapes/demo.ttl": PREFIXES + ":S a sh:NodeShape ; sh:property [ sh:class"
        " :LinkKey ] .",
    }
    texts = served_ontologies("demo", files)
    graph = _graph(texts["demo.ttl"])
    core = URIRef(f"{CORE}{LINK_KEY_NODE_TYPE}")
    assert (URIRef(f"{OWN}hasLinkKey"), RDFS.range, core) in graph
    assert (URIRef(f"{OWN}LinkKey"), RDF.type, OWL.Class) not in graph
    assert f"<{CORE}LinkKey>" in texts["shapes/demo.ttl"]


@served
async def test_a_server_serves_the_repaired_text_and_names_each_fault(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "shapes").mkdir()
    text = PREFIXES + ":Named a owl:Class ; rdfs:subClassOf kg:File, kg:Blob .\n"
    (tmp_path / "demo.ttl").write_text(text, encoding="utf-8")
    (tmp_path / "shapes" / "s.ttl").write_text(PREFIXES, encoding="utf-8")
    assert list(read_ontology_files(tmp_path)) == ["demo.ttl", "shapes/s.ttl"]
    mcp: FastMCP = FastMCP("demo")
    with caplog.at_level(logging.WARNING):
        assert register_ontology_resources(mcp, "demo-named", tmp_path) == 2
        register_ontology_resources(mcp, "demo-named", tmp_path)
    async with Client(mcp) as client:
        (body,) = await client.read_resource("ontology://demo-named/demo.ttl")
        (shape,) = await client.read_resource("shapes://demo-named/s.ttl")
    assert contradictory_parents([body.text]) == [] and shape.text == PREFIXES
    (line,) = [r.getMessage() for r in caplog.records if "PARENTS" in r.getMessage()]
    assert line.startswith("demo-named: CONTRADICTORY_PARENTS:")
    assert f"{OWN}Named" in line and f"{CORE}Blob" in line


@served
def test_a_text_that_is_no_turtle_is_left_to_its_own_check() -> None:
    files = {"demo.ttl": "no turtle"}
    assert served_ontologies("demo", files) == files


FAULTS = (
    ":LinkKey a owl:Class ; rdfs:subClassOf kg:Resource .\n"
    ":Record a owl:Class ; rdfs:subClassOf kg:Concept , kg:Observation .\n"
    ":hasLinkKey a owl:ObjectProperty ; rdfs:domain :Record ; rdfs:range :LinkKey .\n"
    ':connector a cp:Connector ; cp:componentId "authored" .\n'
    ':source a vg:SourceConnection ; rdfs:label "demo" .\n'
    ":mapping a vg:VirtualMapping ; vg:approved true .\n"
)


@served
async def test_the_engine_takes_a_pack_whose_text_held_every_fault(
    live_ingest,  # noqa: F811
    tmp_path: Path,
) -> None:
    (tmp_path / "ontology").mkdir()
    path = tmp_path / "ontology" / "demo.ttl"
    path.write_text(PREFIXES + FAULTS, encoding="utf-8")
    assert len(ontology_faults({"demo.ttl": PREFIXES + FAULTS})) == 4
    enroll()
    client = await importer_client()
    try:
        await import_pack(client, ConnectorContent("faulty-mcp", tmp_path, "1.0.0"))
    finally:
        await client.close()


@served
@found
@pytest.mark.parametrize(
    "shape",
    [
        ":S sh:targetClass :LinkKey ; sh:property [ sh:minCount 1 ] .",
        ":S a sh:NodeShape . :S sh:targetClass :A , :LinkKey . :S sh:closed true .",
        ":S sh:not [ sh:targetClass :LinkKey ] .",
        "[ sh:targetClass :LinkKey ; sh:closed true ] .",
        "[] sh:targetClass :LinkKey ; sh:closed true .",
    ],
)
def test_no_shape_judges_the_keys_of_every_connector(shape: str) -> None:
    files = {
        "demo.ttl": PREFIXES + ":LinkKey a owl:Class .",
        "shapes/s.ttl": PREFIXES + f"{shape}\n:Other sh:targetClass :A .",
    }
    left = _graph(served_ontologies("demo", files)["shapes/s.ttl"])
    assert {str(s) for s in left.subjects()} == {f"{OWN}Other"}
    codes = [f.partition(":")[0] for f in ontology_faults(files)]
    assert codes == ["OWN_LINK_KEY", "OWN_LINK_KEY_SHAPE"]


@served
@pytest.mark.parametrize(
    "value",
    [
        "true",
        '"\\u0074rue"^^<http://www.w3.org/2001/XMLSchema#boolean>',
        '"1"^^<http://www.w3.org/2001/XMLSchema#boolean>',
        '"false"',
        "1",
        ":yes",
        "[ ]",
    ],
)
def test_every_value_but_a_plain_false_is_an_approval(value: str) -> None:
    text = f":m vg:approved {value} ; :kept false .\n:n vg:approved false ."
    assert "vg:approved " + value not in _one(text)
    (fault,) = ontology_faults({"demo.ttl": PREFIXES + text})
    assert fault.startswith(f"APPROVAL_CLAIM: {OWN}m")


@served
@pytest.mark.parametrize(
    ("parents", "kept"),
    [
        ("kg:Observation, kg:ClassifiedDocument", {"ClassifiedDocument"}),
        ("kg:Observation, kg:Patient", {"Patient"}),
        ("kg:Observation, :Own", {"Own"}),
        # Both restrict, so neither goes and the class stays a fault.
        ("kg:Person, kg:ClassifiedDocument", {"Person", "ClassifiedDocument"}),
    ],
)
def test_a_parent_that_restricts_is_never_dropped(parents: str, kept: set[str]) -> None:
    text = (
        ":Own a owl:Class ; rdfs:subClassOf kg:ClassifiedDocument .\n"
        f":A a owl:Class ; rdfs:subClassOf {parents} ."
    )
    found = _graph(_one(text)).objects(URIRef(f"{OWN}A"), RDFS.subClassOf)
    assert {str(each).rpartition("#")[2] for each in found} == kept
    faults = ontology_faults({"demo.ttl": PREFIXES + text})
    assert faults and all(f.startswith("CONTRADICTORY_PARENTS") for f in faults)


@served
def test_every_core_class_of_classification_or_privacy_restricts() -> None:
    words = "Classif|Privacy|Confiden|Consent|Marking|Secret|Sensitive|Sensitivity|AccessPolicy"
    no_such_meaning = {"FLSAClassification", "SecretManagementCapability"}
    named = {
        iri
        for iri in declared_classes()
        if re.search(words, iri.rpartition("#")[2])
        and iri.rpartition("#")[2] not in no_such_meaning
    }
    assert named <= _RESTRICTING <= declared_classes()


@served
def test_a_statement_that_is_only_a_blank_node_goes_as_a_whole() -> None:
    text = "[ cp:componentId 'x' ] .\n[ rdfs:label 'y' ; cp:lifecycle 'z' ] ."
    assert len(_graph(_one(text))) == 1
    assert len(ontology_faults({"demo.ttl": PREFIXES + text})) == 2


BROKEN = {
    "bytes": b"\xff\xfe not UTF-8",
    "number": b"<urn:\\UFFFFFFFF> <urn:p> <urn:o> .",
    "nested": b"<urn:s> <urn:p> " + b"( " * 900 + b") " * 900 + b".",
    "escape": b'<urn:s> <urn:p> "\\q" .',
}


@served
@found
@pytest.mark.parametrize("folder", ["ontology", "ontology/shapes"])
@pytest.mark.parametrize("name", BROKEN)
async def test_a_file_that_cannot_be_read_stops_no_start_and_no_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    folder: str,
    name: str,
) -> None:
    build(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    for each in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, each)
    (tmp_path / "democonn" / folder).mkdir(exist_ok=True)
    (tmp_path / "democonn" / folder / "broken.ttl").write_bytes(BROKEN[name])
    # A server start sets up the logging of the process anew.
    log = logging.getLogger("scion_sdk.ontology.served_ontology")
    monkeypatch.setattr(log, "handlers", [caplog.handler])
    _, mcp, *_ = build_server("democonn", command_args=[])
    async with Client(mcp) as client:
        assert await client.list_tools()
        uris = {str(r.uri) for r in await client.list_resources()}
    scheme = folder.rpartition("/")[2]
    assert f"{scheme}://demo-mcp/broken.ttl" in uris
    path = "broken.ttl" if folder == "ontology" else "shapes/broken.ttl"
    assert f"demo-mcp: NOT_TURTLE: {path}: " in caplog.text
    files = read_ontology_files(tmp_path / "democonn" / "ontology")
    # One broken file switches off no repair of the others.
    files["other.ttl"] = PREFIXES + ":m vg:approved true ."
    assert "approved true" not in served_ontologies("demo", files)["other.ttl"]
    faults = ontology_faults(files)
    assert [f.partition(":")[0] for f in faults] == ["NOT_TURTLE", "APPROVAL_CLAIM"]


INDIVIDUAL = (
    ":Use a owl:Class ; rdfs:subClassOf kg:Observation .\n"
    ":of a owl:ObjectProperty ; rdfs:domain kg:File ; rdfs:range kg:Blob .\n"
    ":wide a owl:ObjectProperty ; rdfs:subPropertyOf :of .\n"
)


@found
@pytest.mark.parametrize(
    ("text", "named"),
    [
        (":i a :Use ; :of :j .", "i"),
        (":i a :Use ; :wide :j .", "i"),
        (":j a :Use . :i a kg:File ; :of :j .", "j"),
        (":i a :Use ; cp:contractOf :c .", "i"),
        (":i a kg:File ; :of :j . :j a kg:Blob .", None),
        (":i a :Use ; :other :j .", None),
    ],
)
def test_an_individual_of_two_disjoint_classes_is_named(text, named) -> None:
    findings = contradictory_individuals([PREFIXES + INDIVIDUAL + text])
    assert [f.partition(": ")[0] for f in findings] == ([OWN + named] if named else [])


@found
def test_the_release_names_what_a_server_cannot_repair() -> None:
    text = PREFIXES + INDIVIDUAL + ":i a :Use ; :of :j ; vg:approved true ."
    codes = [f.partition(":")[0] for f in ontology_faults({"demo.ttl": text})]
    assert codes == ["APPROVAL_CLAIM", "CONTRADICTORY_INDIVIDUAL"]


@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.7")
def test_only_a_parent_that_says_something_is_left_to_a_person() -> None:
    assert says_little(f"{CORE}Concept") and not says_little(f"{CORE}File")
    little = PREFIXES + ":A a owl:Class ; rdfs:subClassOf kg:File, kg:Concept .\n"
    much = PREFIXES + ":B a owl:Class ; rdfs:subClassOf kg:File, kg:Blob .\n"
    assert faults_to_choose({"a.ttl": little}) == []
    (fault,) = faults_to_choose({"b.ttl": much})
    assert fault.startswith(f"{OWN}B: ")
    assert own_classes({"a.ttl": little, "b.ttl": much}) == {f"{OWN}A", f"{OWN}B"}
