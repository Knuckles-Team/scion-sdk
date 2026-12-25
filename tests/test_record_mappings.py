"""Records that the engine would refuse are found in the source of a connector."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from connector_dist import SOURCES, build

from scion_sdk.connector import resolve_connector
from scion_sdk.testing.conformance import ConformanceFailure, run_check
from scion_sdk.testing.record_mappings import (
    carried_record_types,
    record_faults,
    sent_record_types,
)

pytestmark = pytest.mark.spec("SCION-SOURCE-INGEST-R926.27")

_SENDER = """\
from scion_sdk.ingest import Document, Entity, IngestBinding

BINDING = IngestBinding(
    contract_iri="contract:demo", connector="demo", stream="s", document_type="DemoPage"
)


def records(kind):
    page = Document("1", "title", "text")
    return [page, {"node_type": "DemoLeaf"}, Entity("2", node_type="Unknown"), {"node_type": kind}]
"""
Place = Callable[..., Path]


@pytest.fixture
def place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Place]:
    def built(**kwargs: object) -> Path:
        build(tmp_path, **kwargs)
        monkeypatch.syspath_prepend(str(tmp_path))
        return tmp_path / "democonn"

    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    yield built
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


def test_the_sent_types_are_read_from_the_source(place: Place) -> None:
    root = place(extra_files={"sender.py": _SENDER})
    where = "democonn/sender.py"
    assert sent_record_types("democonn", root) == {
        "DemoPage": where,
        "DemoLeaf": where,
        "Unknown": where,
    }
    assert carried_record_types("democonn", root) == {"DemoPage": "document"}


def test_a_type_without_a_mapping_and_a_document_without_a_text_are_named(
    place: Place,
) -> None:
    root = place(extra_files={"sender.py": _SENDER})
    assert record_faults("democonn", root) == [
        "democonn/sender.py sends records of DemoLeaf, a document that maps no field "
        "to body or content_ref",
        "democonn/sender.py sends records of DemoPage, which has no mapping",
        "democonn/sender.py sends records of Unknown, which has no mapping",
    ]
    with pytest.raises(ConformanceFailure, match=r"engine refuses.*Unknown"):
        run_check("record_mappings", resolve_connector("democonn"))


def test_the_records_of_a_declared_source_count_as_sent(place: Place) -> None:
    root = place(sources=SOURCES.replace(', "note": "body"', ""))
    assert record_faults("democonn", root) == [
        "the source demo-items sends records of DemoItem, a document that maps no "
        "field to body or content_ref"
    ]
