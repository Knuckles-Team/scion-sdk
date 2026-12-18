"""The SDK's own ontology files ship SHACL shapes generated from them (SCION-CONNECTOR-CONTROL-R948)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from live_engine import live_ingest, scoped_client  # noqa: F401
from medulla.client import RdfClient
from medulla.generated.connector_pack import PackEntryKind
from state_machine_fixtures import SUBMIT_AND_CANCEL
from test_access_contract import _FAKE
from test_surface_contracts import _declaration

import scion_sdk
from scion_sdk.access_contract import (
    AccessContractError,
    access_contract_vocabulary,
    parse_access_contracts,
)
from scion_sdk.artifacts.pack import build_connector_content_pack
from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.ontology.shapes import (
    AC,
    ONTOLOGY_RULES,
    SHAPES_DIR,
    ShapeRules,
    main,
    render_shapes,
    shipped_shapes,
)
from scion_sdk.state_machine import (
    render_state_machine_shapes,
    render_state_machine_turtle,
)
from scion_sdk.surface_contracts import render_surface_turtle

pytestmark = [pytest.mark.spec("SCION-CONNECTOR-CONTROL-R948")]

_ONTOLOGY = Path(scion_sdk.__file__).parent / "ontology"


def _shapes(stem: str) -> str:
    return (SHAPES_DIR / f"{stem}.shapes.ttl").read_text(encoding="utf-8")


def test_the_shipped_shapes_are_what_the_ontologies_generate() -> None:
    assert set(shipped_shapes()) == {f"{stem}.shapes.ttl" for stem in ONTOLOGY_RULES}
    for name, text in shipped_shapes().items():
        assert (SHAPES_DIR / name).read_text(encoding="utf-8") == text
    assert main(["--check"]) == 0


def test_a_shape_file_that_differs_from_its_ontology_fails_the_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name, text in shipped_shapes().items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "access_contract.shapes.ttl").write_text("# stale\n", encoding="utf-8")
    monkeypatch.setattr("scion_sdk.ontology.shapes.SHAPES_DIR", tmp_path)
    assert main(["--check"]) == 1


def test_every_required_access_property_is_refused_by_the_parser_when_absent() -> None:
    required = [
        iri.removeprefix(AC)
        for iri in ONTOLOGY_RULES["access_contract"].required
        if iri.removeprefix(AC)
        in {"classIri", "sourceId", "entity", "keyField", "accessKind", "operation"}
    ]
    assert len(required) == 6
    for name in required:
        text = re.sub(rf"^    ac:{name} .*\n", "", _FAKE, flags=re.M)
        assert text != _FAKE
        with pytest.raises(AccessContractError):
            parse_access_contracts(text)


def test_the_built_pack_carries_non_empty_shapes_for_every_ontology() -> None:
    import asyncio

    content = ConnectorContent("scion-sdk", Path(scion_sdk.__file__).parent, "0.0.0")
    pack = asyncio.run(build_connector_content_pack(content))
    shapes = [e for e in pack.archive.entries if e.kind is PackEntryKind.SHAPES]
    assert {e.uri.rsplit("/", 1)[-1] for e in shapes} == {
        f"{stem}.shapes.ttl" for stem in ONTOLOGY_RULES
    }
    assert all(entry.body.length > 0 for entry in shapes)


async def _conforms(client: Any, shapes: str, data: str) -> bool:
    report = await RdfClient(client).validate_shacl(shapes, data)
    return bool(report.conforms)


def _drop(text: str, line: str) -> str:
    assert line in text
    return text.replace(line, "", 1)


def test_the_shapes_validate_example_data_and_reject_malformed_instances(
    live_ingest: Any,  # noqa: F811
) -> None:
    import asyncio

    async def check() -> None:
        client = await scoped_client(["*"])
        try:
            access = _shapes("access_contract")
            assert await _conforms(client, access, _FAKE)
            for broken in (
                _drop(_FAKE, "    ac:classIri ex:Ticket ;\n"),
                _FAKE.replace('ac:sourceId "fake-tracker" ;', 'ac:sourceId "a", "b" ;'),
                _FAKE.replace(
                    "ac:rateLimitPerMinute 120", 'ac:rateLimitPerMinute "fast"'
                ),
                _FAKE.replace("ac:property ex:title ;", ""),
            ):
                assert not await _conforms(client, access, broken)
            # a repeatable property may repeat
            assert await _conforms(
                client,
                access,
                _FAKE.replace('"filter", "limit"', '"filter", "sort", "limit"'),
            )

            surface = _shapes("surface_contract")
            rendered = render_surface_turtle(_declaration())
            assert await _conforms(client, surface, rendered)
            assert not await _conforms(
                client, surface, re.sub(r" ;\n    sc:stepOrder \d+ \.", " .", rendered)
            )

            for stem in ("connector_lifecycle", "stream_transport"):
                text = (_ONTOLOGY / f"{stem}.ttl").read_text(encoding="utf-8")
                assert await _conforms(client, _shapes(stem), text)
                firing = re.search(r"\n    kg:firedBy \S+ \.", text)
                assert firing is not None
                broken = text.replace(firing.group(0), " .", 1)
                assert not await _conforms(client, _shapes(stem), broken)

            machine = render_state_machine_turtle(SUBMIT_AND_CANCEL)
            machine_shapes = render_state_machine_shapes(SUBMIT_AND_CANCEL)
            assert "sh:NodeShape" in machine_shapes
            assert await _conforms(client, machine_shapes, machine)
            lines = machine.splitlines()
            index = next(i for i, ln in enumerate(lines) if "kg:firedBy" in ln)
            del lines[index]
            assert not await _conforms(client, machine_shapes, "\n".join(lines) + "\n")
        finally:
            await client.close()

    asyncio.run(check())


def test_vocabulary_reads_the_shipped_file() -> None:
    assert render_shapes(
        access_contract_vocabulary(), ONTOLOGY_RULES["access_contract"]
    ) == _shapes("access_contract")


def test_the_rules_decide_which_properties_are_required_and_repeatable() -> None:
    ontology = (
        "@prefix e: <urn:e#> .\n"
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n"
        "e:Thing a owl:Class .\n"
        "e:name a owl:DatatypeProperty ; rdfs:domain e:Thing ; rdfs:range xsd:string .\n"
        "e:tag a owl:DatatypeProperty ; rdfs:domain e:Thing ; rdfs:range xsd:string .\n"
    )
    plain = render_shapes(ontology)
    assert "sh:minCount" not in plain and plain.count("sh:maxCount 1") == 2
    ruled = render_shapes(
        ontology,
        ShapeRules(
            required=frozenset({"urn:e#name"}), repeatable=frozenset({"urn:e#tag"})
        ),
    )
    assert ruled.count("sh:minCount 1") == 1 and ruled.count("sh:maxCount 1") == 1
