"""The release finds a link edge without a class in the files of a wheel."""

from __future__ import annotations

import base64
import hashlib
import logging
import zipfile
from pathlib import Path

import pytest

from scion_sdk.certify import release_cli
from scion_sdk.links.stated_edges import stated_edge_faults

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.16")

OWN = """@prefix : <https://knuckles-team.github.io/ontology/connector/demo#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
:Upstream a owl:Class .
"""
SOURCES = """
raise RuntimeError("a release runs nothing of a wheel")
SOURCES = (
    source_meta(
        record_type="Host",
        id_field="id",
        edges=[
            {"relationship": "hasHostnameKey", "contract": "c", "role": "peer"},
        ],
    ),
)
SCHEMA_MAPPINGS: dict = {"Host": {"ontology_class": "%s"}}
"""


def _faults(source: str) -> list[str]:
    return stated_edge_faults("demo", {"demo/connector_sources.py": source}, [OWN])


@pytest.mark.parametrize(
    "ontology_class", ["Upstream", "File", "https://example.org/x#Upstream"]
)
def test_an_edge_with_an_own_or_a_core_class_is_no_fault(ontology_class: str) -> None:
    assert _faults(SOURCES % ontology_class) == []


def test_a_missing_class_is_named_with_its_edge() -> None:
    (fault,) = _faults(SOURCES % "NoSuchKind")
    assert fault.startswith("LINK_VOCABULARY_CONFLICT: demo: NoSuchKind.hasHostnameKey")


@pytest.mark.parametrize(
    "source",
    [
        # The SDK derives a class for a record type that states none.
        (SOURCES % "NoSuchKind").replace('"NoSuchKind"', "None"),
        # What has to run is left to the connector's own tests.
        (SOURCES % "NoSuchKind").replace('"Host",', "kind(),"),
        (SOURCES % "NoSuchKind").replace('"contract": "c"', '"contract": name()'),
        # An edge to a record is no link edge.
        (SOURCES % "NoSuchKind").replace('"contract": "c", "role": "peer"', ""),
        "{{ a template }} is no Python",
    ],
)
def test_what_the_files_do_not_show_is_no_finding(source: str) -> None:
    assert _faults(source) == []


def _hash(body: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest())
    return digest.decode().rstrip("=")


def _wheel(path: Path, files: dict[str, bytes]) -> Path:
    info = "demo_mcp-1.0.0.dist-info"
    files = files | {
        f"{info}/METADATA": b"Metadata-Version: 2.1\nName: demo-mcp\nVersion: 1.0.0\n",
        f"{info}/entry_points.txt": b"[scion_sdk.connector]\ndemo-mcp = demo_mcp:c\n",
    }
    record = "".join(f"{name},sha256={_hash(body)},\n" for name, body in files.items())
    with zipfile.ZipFile(path, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
        archive.writestr(f"{info}/RECORD", record)
    return path


def _refusal(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, files: dict[str, bytes]
) -> str:
    wheel = _wheel(tmp_path / "demo_mcp-1.0.0-py3-none-any.whl", files)
    with caplog.at_level(logging.ERROR):
        assert release_cli.main([str(wheel)]) == 2
    return caplog.text


def test_the_release_refuses_an_edge_whose_class_is_missing(tmp_path, caplog) -> None:
    files = {
        "demo_mcp/ontology/demo.ttl": OWN.encode(),
        "demo_mcp/connector_sources.py": (SOURCES % "NoSuchKind").encode(),
    }
    text = _refusal(tmp_path, caplog, files)
    assert "needs a class named NoSuchKind" in text


@pytest.mark.parametrize(
    ("body", "fault"),
    [
        (OWN.encode() + b":a :b", "NOT_TURTLE: broken.ttl"),
        (b"\xff\xfe", "NOT_UTF8: demo_mcp/ontology/broken.ttl"),
    ],
)
def test_the_release_refuses_a_file_that_is_no_turtle(
    tmp_path, caplog, body, fault
) -> None:
    approved = b"<urn:m> <https://knuckles-team.github.io/ontology/virtual-graph#approved> true ."
    files = {
        "demo_mcp/ontology/broken.ttl": body,
        "demo_mcp/ontology/demo.ttl": approved,
    }
    text = _refusal(tmp_path, caplog, files)
    assert fault in text and "APPROVAL_CLAIM: urn:m" in text
