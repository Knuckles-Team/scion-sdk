"""Instance data ships as the seed catalog (SCION-CONNECTOR-CONTROL-R999)."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Iterable
from pathlib import Path

import pyoxigraph
import pytest
from fastmcp import Client, FastMCP
from live_pack import enroll, import_pack, importer_client
from medulla.generated.connector_pack import PackEntry

from scion_sdk.artifacts.pack import (
    MAX_PACK_BODY_BYTES,
    build_connector_content_pack,
    build_content_pack,
)
from scion_sdk.artifacts.resources import ResourceArtifactKind
from scion_sdk.artifacts.seed_shape import check_seed_tools
from scion_sdk.contracts import CapturedArtifact, ServerIdentity
from scion_sdk.manifest.seed_graph import (
    SeedGraphDeclaration,
    SeedGraphError,
    SeedTriple,
)
from scion_sdk.mcp._content_seed_files import (
    ADMITTED_PART,
    check_seed_predicates,
    seed_file_triples,
)
from scion_sdk.mcp.content import SEED_SUB_PART_URI, ConnectorContent
from scion_sdk.mcp.server import create_mcp_server
from scion_sdk.ports.errors import MalformedArtifactError
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.surface_contracts.reading import (
    CONTRACT_STEPS_QUERY,
    ContractStep,
    read_surface_contracts,
)
from scion_sdk.transports.mcp import McpTransport

NS = "https://example.invalid/pack#"
VOCAB = f"""\
@prefix : <https://knuckles-team.github.io/ontology/core#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix x: <{NS}> .
@prefix seed: <https://knuckles-team.github.io/ontology/connector-seed#> .
<https://example.invalid/pack> a owl:Ontology .
x:Flow a owl:Class ; rdfs:subClassOf :Task .
x:usesStep a owl:ObjectProperty ; seed:admittedPart "catalog" .
x:private a owl:DatatypeProperty .
"""
CATALOG = f"""\
@prefix x: <{NS}> .
x:flow1 a x:Flow ; x:usesStep x:step1 .
x:step1 a x:Flow .
"""


def _package(root: Path, *, vocab: str = VOCAB, catalog: str | None = CATALOG) -> Path:
    (root / "ontology").mkdir(parents=True)
    (root / "ontology" / "pack.ttl").write_text(vocab, encoding="utf-8")
    if catalog is not None:
        (root / "seed" / "catalog").mkdir(parents=True)
        (root / "seed" / "catalog" / "flows.ttl").write_text(catalog, encoding="utf-8")
    return root


def _content(root: Path) -> ConnectorContent:
    return ConnectorContent("pack-mcp", root, "1.0.0")


def _server(root: Path) -> FastMCP[object]:
    return create_mcp_server(
        "pack-mcp", version="1.0.0", command_args=[], content=_content(root)
    )[1]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.2")
def test_connector_catalog_files_join_their_part(tmp_path: Path) -> None:
    root = _package(tmp_path / "pkg")
    triples = seed_file_triples(root, "catalog")
    assert {t.subject for t in triples} == {NS + "flow1", NS + "step1"}
    assert list(triples) == sorted(
        triples, key=lambda t: (t.subject, t.predicate, t.literal, t.object)
    )
    assert seed_file_triples(root, "references") == ()
    (root / "seed" / "catalog" / "bad.ttl").write_text(
        f"@prefix x: <{NS}> .\nx:a x:p [ x:q 1 ] .\n", encoding="utf-8"
    )
    with pytest.raises(SeedGraphError) as blank:
        seed_file_triples(root, "catalog")
    assert blank.value.code == "seed_blank_node"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.2")
def test_surface_contracts_render_as_catalog_triples(tmp_path: Path) -> None:
    from scion_sdk.surface_contracts import (
        SurfaceDeclaration,
        ToolStep,
        ToolUseContract,
        surface_seed_triples,
    )

    decl = SurfaceDeclaration(
        connector="pack-mcp",
        contracts=[
            ToolUseContract(task="go", steps=[ToolStep("pack_get", ["id"], ["id"])])
        ],
    )
    triples = surface_seed_triples(decl)
    assert triples
    assert all(not t.subject.startswith("_:") for t in triples)
    assert any(t.predicate.endswith("#callsTool") for t in triples)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.2")
def test_domain_predicates_need_the_part_annotation(tmp_path: Path) -> None:
    root = _package(tmp_path / "pkg")
    assert str(ADMITTED_PART).endswith("connector-seed#admittedPart")
    admitted = SeedGraphDeclaration(
        NS + "i", catalog=(SeedTriple(NS + "a", NS + "usesStep", NS + "b"),)
    )
    check_seed_predicates(root, admitted)
    refused = SeedGraphDeclaration(
        NS + "i", catalog=(SeedTriple(NS + "a", NS + "private", "v", literal=True),)
    )
    with pytest.raises(SeedGraphError) as error:
        check_seed_predicates(root, refused)
    assert error.value.code == "seed_domain_predicate"
    wrong_part = SeedGraphDeclaration(
        NS + "i", references=(SeedTriple(NS + "a", NS + "usesStep", NS + "b"),)
    )
    with pytest.raises(SeedGraphError):
        check_seed_predicates(root, wrong_part)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.3")
def test_server_serves_one_resource_per_non_empty_part(tmp_path: Path) -> None:
    server = _server(_package(tmp_path / "pkg"))

    async def listed() -> tuple[set[str], str]:
        async with Client(server) as client:
            uris = {str(r.uri) for r in await client.list_resources()}
            body = (await client.read_resource("seed://pack-mcp/catalog.ttl"))[0].text
            return uris, body

    uris, body = asyncio.run(listed())
    assert "seed://pack-mcp/identity.ttl" in uris
    assert "seed://pack-mcp/catalog.ttl" in uris
    assert "seed://pack-mcp/references.ttl" not in uris
    assert "flow1" in body and "usesStep" in body


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.3")
def test_no_contracts_ontology_resource_is_served(tmp_path: Path) -> None:
    server = _server(_package(tmp_path / "pkg"))

    async def uris() -> set[str]:
        async with Client(server) as client:
            return {str(r.uri) for r in await client.list_resources()}

    assert not any(u.endswith("/contracts.ttl") for u in asyncio.run(uris()))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.3")
def test_pack_captures_each_part_as_a_seed_entry(tmp_path: Path) -> None:
    pack = asyncio.run(
        build_connector_content_pack(_content(_package(tmp_path / "pkg")))
    )
    uris = {entry.uri for entry in pack.archive.entries}
    assert {"seed://identity", "seed://catalog"} <= uris
    assert not any(u.startswith("seed://pack-mcp/") for u in uris)
    assert "ontology://pack-mcp/pack.ttl" in uris


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.4")
def test_a_schema_member_with_an_individual_is_built_and_named(
    tmp_path: Path,
) -> None:
    root = _package(tmp_path / "pkg", vocab=VOCAB + "x:leak a x:Flow .\n", catalog=None)
    pack = asyncio.run(build_connector_content_pack(_content(root)))
    assert "ontology://pack-mcp/pack.ttl" in {e.uri for e in pack.archive.entries}
    (finding,) = pack.schema_individuals
    assert "ontology://pack-mcp/pack.ttl" in finding
    assert NS + "leak" in finding and NS + "Flow" in finding


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.6")
def test_contracts_and_catalog_files_ship_as_seed_catalog_and_the_pack_ontology_holds_vocabulary_only(
    tmp_path: Path,
) -> None:
    from scion_sdk.artifacts.schema_individuals import schema_member_findings

    pack = asyncio.run(
        build_connector_content_pack(_content(_package(tmp_path / "pkg")))
    )

    def body(entry: PackEntry) -> bytes:
        return pack.archive.data[
            entry.body.offset : entry.body.offset + entry.body.length
        ]

    schema = [
        (e.uri, body(e).decode())
        for e in pack.archive.entries
        if e.uri.startswith(("ontology://", "shapes://"))
    ]
    assert schema and schema_member_findings(schema) == []
    catalog = next(e for e in pack.archive.entries if e.uri == "seed://catalog")
    assert b"flow1" in body(catalog)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.2")
def test_authored_structured_literals_are_values_but_long_ones_stay_refused(
    tmp_path: Path,
) -> None:
    from scion_sdk.manifest.seed_graph import emit_seed_turtle

    root = _package(
        tmp_path / "pkg",
        catalog=f'@prefix x: <{NS}> .\nx:a x:usesStep "[{{\\"t\\": 0}}]" .\n',
    )
    triples = seed_file_triples(root, "catalog")
    emit_seed_turtle(SeedGraphDeclaration(NS + "i", catalog=triples))
    long_value = "x" * 1025
    (root / "seed" / "catalog" / "long.ttl").write_text(
        f'@prefix x: <{NS}> .\nx:b x:usesStep "{long_value}" .\n', encoding="utf-8"
    )
    with pytest.raises(SeedGraphError) as error:
        emit_seed_turtle(
            SeedGraphDeclaration(NS + "i", catalog=seed_file_triples(root, "catalog"))
        )
    assert error.value.code == "seed_bulk_data"


def _parsed(body: str) -> list[pyoxigraph.Triple]:
    return [
        q.triple for q in pyoxigraph.parse(body, format=pyoxigraph.RdfFormat.TURTLE)
    ]


def _triples(count: int, prefix: str = "s") -> tuple[SeedTriple, ...]:
    return tuple(
        SeedTriple(f"{NS}{prefix}{i}", NS + "usesStep", "v" * 90, literal=True)
        for i in range(count)
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.7")
def test_split_part_is_deterministic_and_stable_by_subject() -> None:
    from scion_sdk.manifest.seed_graph import MAX_SEED_TRIPLES, split_part

    assert len(split_part(_triples(10))) == 1
    assert split_part(()) == ("",)
    triples = _triples(MAX_SEED_TRIPLES * 2 + 1)
    bodies = split_part(triples)
    assert len(bodies) == 4  # the smallest power of two that fits every body
    assert bodies == split_part(tuple(reversed(triples)))
    assert sum(len(_parsed(body)) for body in bodies) == len(triples)
    more = split_part(triples + _triples(1, "new"))
    unchanged = [a == b for a, b in zip(bodies, more, strict=True)]
    assert unchanged.count(False) == 1  # only the sub-part of the new subject differs


def _big_catalog(root: Path, count: int) -> Path:
    (root / "ontology").mkdir(parents=True)
    (root / "ontology" / "pack.ttl").write_text(VOCAB, encoding="utf-8")
    seed = root / "seed" / "catalog"
    seed.mkdir(parents=True)
    value = "v" * 110
    lines = "".join(f'x:s{i} x:usesStep "{value}{i}" .\n' for i in range(count))
    (seed / "big.ttl").write_text(f"@prefix x: <{NS}> .\n" + lines, encoding="utf-8")
    return root


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.7")
def test_catalog_over_eight_mib_round_trips_in_numbered_sub_parts(
    tmp_path: Path,
) -> None:
    from scion_sdk.manifest.seed_graph import MAX_SEED_BYTES, MAX_SEED_TRIPLES

    root = _big_catalog(tmp_path / "pkg", 80_000)
    declared = {t.subject for t in seed_file_triples(root, "catalog")}
    server = _server(root)

    async def served() -> dict[str, str]:
        async with Client(server) as client:
            uris = sorted(
                str(r.uri)
                for r in await client.list_resources()
                if str(r.uri).startswith("seed://pack-mcp/catalog/")
            )
            return {u: (await client.read_resource(u))[0].text for u in uris}

    bodies = asyncio.run(served())
    assert len(bodies) >= 2
    assert sorted(bodies) == [
        SEED_SUB_PART_URI.format(connector="pack-mcp", part="catalog", n=n)
        for n in range(len(bodies))
    ]
    assert all(len(b.encode()) <= MAX_SEED_BYTES for b in bodies.values())
    assert all(len(_parsed(b)) <= MAX_SEED_TRIPLES for b in bodies.values())
    assert sum(len(b.encode()) for b in bodies.values()) > MAX_SEED_BYTES
    assert "seed://pack-mcp/catalog.ttl" not in asyncio.run(_uris(server))

    held = [{str(t.subject) for t in _parsed(body)} for body in bodies.values()]
    subjects = {subject.strip("<>") for part in held for subject in part}
    assert sum(len(part) for part in held) == len(subjects)  # one body for each subject
    assert declared <= subjects


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.10")
@pytest.mark.parametrize("count", [20_000, 80_000])
def test_a_document_over_the_engine_bound_stops_the_own_pack(
    tmp_path: Path, count: int
) -> None:
    root = _big_catalog(tmp_path / "pkg", count)
    with pytest.raises(MalformedArtifactError) as refused:
        asyncio.run(build_connector_content_pack(_content(root)))
    message = str(refused.value)
    size = re.search(r"seed://catalog has (\d+) bytes", message)
    assert message.startswith("PACK_TOO_LARGE: ") and size
    assert int(size[1]) > MAX_PACK_BODY_BYTES
    assert str(MAX_PACK_BODY_BYTES) in message


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.10")
def test_a_released_connector_with_a_large_document_is_still_captured(
    tmp_path: Path,
) -> None:
    server = _server(_big_catalog(tmp_path / "pkg", 20_000))

    async def captured() -> CapturedConnectorPack:
        endpoint = TransportEndpoint(in_process=server)
        async with McpTransport().session(endpoint) as session:
            return await build_content_pack(
                session, connector="pack-mcp", kinds=(ResourceArtifactKind(),)
            )

    entries = {e.uri: e for e in asyncio.run(captured()).archive.entries}
    assert entries["seed://catalog"].body.length > MAX_PACK_BODY_BYTES


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.4")
def test_a_schema_over_the_engine_bound_stops_the_own_pack(tmp_path: Path) -> None:
    root = _big_catalog(tmp_path / "pkg", 10)
    classes = "".join(
        f"<https://example.org/big#C{n}> a <http://www.w3.org/2002/07/owl#Class> .\n"
        for n in range(24_000)
    )
    (root / "ontology" / "big.ttl").write_text(classes, encoding="utf-8")
    with pytest.raises(MalformedArtifactError) as refused:
        asyncio.run(build_connector_content_pack(_content(root)))
    message = str(refused.value)
    size = re.search(r"ontology: (\d+) bytes composed", message)
    assert message.startswith("PACK_SCHEMA_TOO_LARGE: pack-mcp") and size
    assert int(size[1]) > MAX_PACK_BODY_BYTES


async def _uris(server: FastMCP[object]) -> set[str]:
    async with Client(server) as client:
        return {str(r.uri) for r in await client.list_resources()}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.7")
def test_seed_total_over_the_knob_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scion_sdk.manifest.seed_graph import (
        SEED_MAX_TOTAL_BYTES_ENV,
        emit_seed_turtle,
        seed_max_total_bytes,
    )

    assert seed_max_total_bytes() == 256 * 1024 * 1024
    monkeypatch.setenv(SEED_MAX_TOTAL_BYTES_ENV, str(8 * 1024 * 1024))
    assert seed_max_total_bytes() == 8 * 1024 * 1024
    declaration = SeedGraphDeclaration(NS + "i", catalog=_triples(90_000))
    with pytest.raises(SeedGraphError) as error:
        emit_seed_turtle(declaration)
    assert error.value.code == "seed_too_large"
    for bad in ("abc", "1", str(5 * 1024**3)):
        monkeypatch.setenv(SEED_MAX_TOTAL_BYTES_ENV, bad)
        with pytest.raises(SeedGraphError) as invalid:
            seed_max_total_bytes()
        assert invalid.value.code == "seed_total_knob_invalid"
    monkeypatch.setenv(SEED_MAX_TOTAL_BYTES_ENV, str(64 * 1024 * 1024))
    assert len(emit_seed_turtle(declaration).sub_parts["catalog"]) >= 2


_CONTRACTS = """\
from scion_sdk.surface_contracts import ToolStep, ToolUseContract

CONTRACTS = (
    ToolUseContract(
        task="go",
        steps=(ToolStep("pack_find", ("name",)), ToolStep("pack_get", ("id",))),
    ),
)
"""


def _contract_package(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "__init__.py").write_text("", encoding="utf-8")
    (root / "connector_contracts.py").write_text(_CONTRACTS, encoding="utf-8")
    return root


def _old_form_package(root: Path, connector: str) -> Path:
    """The same contracts as individuals in an ontology member, as before R999."""
    from scion_sdk.surface_contracts import load_surface, render_surface_turtle

    declaration = load_surface("pack_contracts", connector=connector)
    assert declaration is not None
    (root / "ontology").mkdir(parents=True)
    (root / "ontology" / "contracts.ttl").write_text(
        render_surface_turtle(declaration), encoding="utf-8"
    )
    return root


def _answer(
    rows: Iterable[tuple[str, str, str, str]], connector: str
) -> list[tuple[str, str, int, str]]:
    """The rows of one connector, without its name in the node addresses."""
    return [
        (
            *(v.replace(connector, "*") for v in (c, t)),
            int(order),
            tool.replace(connector, "*"),
        )
        for c, t, order, tool in rows
        if connector in c
    ]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.8")
async def test_contracts_have_one_answer_in_both_pack_forms(
    live_ingest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = _contract_package(tmp_path / "pack_contracts")
    monkeypatch.syspath_prepend(str(tmp_path))
    enroll()
    client = await importer_client()
    try:
        await import_pack(client, ConnectorContent("after-mcp", package, "1.0.0"))
        old = _old_form_package(tmp_path / "old", "before-mcp")
        await import_pack(client, ConnectorContent("before-mcp", old, "1.0.0"))
        found = await client.rdf.sparql(CONTRACT_STEPS_QUERY)
        rows = [[term.value for term in row] for row in found.rows]
    finally:
        await client.close()
    after = _answer(rows, "after-mcp")
    assert [order for _, _, order, _ in after] == [1, 2], rows
    assert after == _answer(rows, "before-mcp")

    async with Client(_server(package)) as connector:
        served = await read_surface_contracts(connector)
    assert all(isinstance(row, ContractStep) for row in served)
    assert served == tuple(sorted(served, key=lambda r: (r.contract, r.order)))
    assert [(r.order, r.tool.rsplit(":", 1)[-1]) for r in served] == [
        (1, "pack_find"),
        (2, "pack_get"),
    ]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.8")
async def test_a_connector_that_does_not_answer_is_an_error_and_not_no_contracts(
    tmp_path: Path,
) -> None:
    client = Client(_server(_package(tmp_path / "pkg")))
    with pytest.raises(RuntimeError):
        await read_surface_contracts(client)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.2")
def test_a_tool_the_engine_would_refuse_fails_the_build_naming_it(
    tmp_path: Path,
) -> None:
    bare = (
        "@prefix x: <https://example.invalid/pack#> .\n"
        "x:search a <https://knuckles-team.github.io/ontology/core#Tool> .\n"
    )
    entry = CapturedArtifact(
        kind="resource",
        uri="seed://pack-mcp/catalog.ttl",
        name="catalog",
        media_type="text/turtle",
        body=bare,
        server=ServerIdentity(name="pack-mcp", version="1.0.0"),
    )
    with pytest.raises(SeedGraphError):
        check_seed_tools([entry])
    with pytest.raises(SeedGraphError) as refused:
        asyncio.run(
            build_connector_content_pack(
                _content(_package(tmp_path / "pkg", catalog=bare))
            )
        )
    assert refused.value.code == "SEED_SHACL_VIOLATION"
    assert NS + "search" in str(refused.value)
