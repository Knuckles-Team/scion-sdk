"""A field the pack does not declare is counted and named, never its value."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from connector_dist import build
from ingest_fakes import SinkBackedEngine, bind
from test_source_sync import ITEMS, _Checkpoints, _Ingest, _runner, _Session, _spec

from scion_sdk.ingest import ChangeSet, Entity, IngestReceipt, KnowledgeIngest
from scion_sdk.ingest import unmapped as unmapped_fields
from scion_sdk.ingest.source_sync import SyncBudget

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R978")
pytest_plugins = ["pytester"]


@pytest.fixture
def connector(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """An installed connector whose pack declares ``size``, ``name``, ``created``."""
    build(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    unmapped_fields._declaration.cache_clear()
    monkeypatch.setattr(unmapped_fields, "_warned", set())
    yield "democonn"
    unmapped_fields._declaration.cache_clear()
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


def _fleet_name(path: str) -> str:
    from scion_sdk.connector_identity import connector_name

    return connector_name(path)


async def test_a_result_counts_the_fields_the_pack_does_not_declare(
    connector: str, caplog: pytest.LogCaptureFixture
) -> None:
    name = _fleet_name(connector)
    assert "size" in unmapped_fields.declared_fields(name)["DemoItem"]
    changes = ChangeSet(
        entities=(
            Entity("1", "DemoItem", {"size": 1, "colour": "private-red"}),
            Entity("2", "DemoItem", {"size": 2, "colour": "private-red"}),
            Entity("3", "Elsewhere", {"colour": "private-red"}),
        )
    )
    service = KnowledgeIngest(SinkBackedEngine())
    with unmapped_fields.recording_unmapped() as found:
        first = await service.submit(bind(name, "items"), changes)
        await service.submit(bind(name, "other"), changes)

    assert isinstance(first, IngestReceipt)
    assert first.unmapped_fields == {"DemoItem.colour": 2}
    assert "unmapped_fields" not in first.model_dump()
    assert found.unmapped == {"DemoItem.colour": 4}
    assert not found.mistyped
    (warning,) = [r for r in caplog.records if r.name == unmapped_fields.__name__]
    assert "colour" in warning.getMessage()
    assert "private-red" not in caplog.text


def test_the_innermost_block_alone_gets_the_count(connector: str) -> None:
    name = _fleet_name(connector)
    with unmapped_fields.recording_unmapped() as outer:
        with unmapped_fields.recording_unmapped() as inner:
            unmapped_fields.count_unmapped(name, [("DemoItem", {"colour": 1})])
        assert inner.unmapped == {"DemoItem.colour": 1} and not outer.unmapped
        unmapped_fields.count_unmapped(name, [("DemoItem", {"shape": 1})])
    assert outer.unmapped == {"DemoItem.shape": 1}


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.27")
async def test_a_value_that_does_not_fit_its_datatype_is_named(connector: str) -> None:
    changes = ChangeSet(
        entities=(
            Entity("1", "DemoItem", {"size": "1", "name": "a"}),
            Entity("2", "DemoItem", {"size": True, "name": None}),
            Entity("3", "DemoItem", {"size": 3, "name": 4}),
        )
    )
    with unmapped_fields.recording_unmapped() as found:
        await KnowledgeIngest(SinkBackedEngine()).submit(
            bind(_fleet_name(connector), "items"), changes
        )
    assert isinstance(found, unmapped_fields.IngestFindings)
    assert found.mistyped == {
        "DemoItem.size: str for xsd:long": 1,
        "DemoItem.size: bool for xsd:long": 1,
        "DemoItem.name: int for xsd:string": 1,
    }
    unmapped_fields.note_mistyped("nobody-mcp", [("DemoItem", {"size": "1"})])


async def test_a_connector_with_no_declaration_counts_nothing() -> None:
    assert unmapped_fields.declared_fields("nobody-mcp") is None
    assert unmapped_fields.count_unmapped("nobody-mcp", [("Item", {"a": 1})]) == {}


async def test_a_sync_report_carries_the_count() -> None:
    class Dropping(_Ingest):
        async def submit(self, binding, changes):
            receipt = await super().submit(binding, changes)
            return SimpleNamespace(
                batch_digest=receipt.batch_digest,
                unmapped_fields={"Item.colour": len(changes.entities)},
            )

    report = await _runner(
        _Session(ITEMS), Dropping(), _Checkpoints(), budget=SyncBudget(batch_size=10)
    ).sync(_spec())

    assert report.unmapped_fields == {"Item.colour": report.submitted}


def test_a_connectors_own_test_fails_on_an_undeclared_field(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    build(pytester.path)
    monkeypatch.setenv("PYTHONPATH", str(pytester.path))
    pytester.makepyfile(
        test_send="""
        from scion_sdk.connector_identity import connector_name
        from scion_sdk.ingest.unmapped import count_unmapped

        def test_sends_an_undeclared_field():
            count_unmapped(connector_name("democonn"), [("DemoItem", {"colour": 1})])

        def test_sends_declared_fields():
            count_unmapped(connector_name("democonn"), [("DemoItem", {"size": 1})])
        """
    )

    result = pytester.runpytest_subprocess(
        "-q", "-p", "no:cacheprovider", "test_send.py"
    )

    # The plugin adds its conformance tests to the two above.
    assert result.parseoutcomes()["errors"] == 1
    assert "failed" not in result.parseoutcomes()
    result.stdout.fnmatch_lines(["*does not declare*DemoItem.colour*"])
