"""Classes whose parents exclude each other (SCION-CONNECTOR-CONTROL-R993)."""

from __future__ import annotations

import base64
import hashlib
import zipfile
from pathlib import Path

import pytest

from scion_sdk.certify import release_cli
from scion_sdk.connector_builder.check_connector_contract import _ontology_violations
from scion_sdk.ontology.contradictions import contradictory_parents
from scion_sdk.ontology.core_catalog import disjoint_classes

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R993")

CORE = "https://knuckles-team.github.io/ontology/core#"
PREFIXES = f"""\
@prefix : <urn:demo#> .
@prefix kg: <{CORE}> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
"""
#: A thing and a piece of information exclude each other in the core.
BAD = PREFIXES + ":Object a owl:Class ; rdfs:subClassOf kg:File, kg:Blob .\n"
GOOD = PREFIXES + ":Object a owl:Class ; rdfs:subClassOf kg:File .\n"


def test_a_class_with_disjoint_parents_refuses_naming_both() -> None:
    (finding,) = contradictory_parents([BAD])
    assert "urn:demo#Object" in finding
    assert CORE + "File" in finding and CORE + "Blob" in finding
    assert contradictory_parents([GOOD]) == []


def test_the_parents_are_followed_through_other_classes_and_files() -> None:
    middle = PREFIXES + ":Kept a owl:Class ; rdfs:subClassOf kg:Blob .\n"
    child = PREFIXES + ":Both a owl:Class ; rdfs:subClassOf kg:File, :Kept .\n"
    (finding,) = contradictory_parents([middle, child])
    assert finding.startswith("urn:demo#Both:") and "urn:demo#Kept" in finding


def test_the_catalog_names_the_disjoint_classes() -> None:
    found = disjoint_classes()
    assert found.groups and set(found.under) >= {CORE + "File", CORE + "Blob"}


def _wheel(path: Path, turtle: str, name: str = "ontology/demo.ttl") -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(f"demo_mcp/{name}", turtle)
        archive.writestr(
            "demo_mcp-1.0.0.dist-info/METADATA", "Name: demo\nVersion: 1.0.0\n"
        )
        digest = base64.urlsafe_b64encode(hashlib.sha256(turtle.encode()).digest())
        archive.writestr(
            "demo_mcp-1.0.0.dist-info/RECORD",
            f"demo_mcp/{name},sha256={digest.decode().rstrip('=')},\n",
        )
    return path


def test_the_connector_check_reports_the_class(tmp_path: Path) -> None:
    (tmp_path / "ontology").mkdir()
    (tmp_path / "ontology" / "demo.ttl").write_text(BAD, encoding="utf-8")
    assert any("R993" in found for found in _ontology_violations(tmp_path))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.16")
def test_the_release_names_every_fault_and_reads_the_shapes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    approved = PREFIXES + (
        "@prefix vg: <https://knuckles-team.github.io/ontology/virtual-graph#> .\n"
        ":m vg:approved true .\n"
    )
    wheel = _wheel(tmp_path / "bad.whl", approved, "ontology/shapes/demo.ttl")
    assert release_cli.main([str(wheel)]) == 2
    assert "APPROVAL_CLAIM: urn:demo#m" in caplog.text


def test_a_release_of_such_a_wheel_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert release_cli.main([str(_wheel(tmp_path / "bad.whl", BAD))]) == 2
    assert capsys.readouterr().out == ""
    assert release_cli.main([str(_wheel(tmp_path / "good.whl", GOOD))]) == 0
