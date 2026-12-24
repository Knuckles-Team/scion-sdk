"""What a source says about access reaches the engine's gate, and only that.

Four cases for every source family: no access list, a configured list, a public
source, and a list that names nobody.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from ingest_fakes import CONTRACT, AcceptingSink, bind
from test_source_sync import _Checkpoints, _Session

from scion_sdk import access_notice
from scion_sdk.adapters.document_sources import (
    FilesystemDocumentSource,
    access_properties,
    apply_access,
    ingest_documents,
)
from scion_sdk.contracts import CONNECTOR_UNCONFIGURED_MARKING, ExternalAccess
from scion_sdk.ingest import document_from_record, entity_from_record
from scion_sdk.ingest._sync_models import record_digest
from scion_sdk.ingest.errors import IngestError
from scion_sdk.ingest.model import ChangeSet, Document, Entity, NestedMapping
from scion_sdk.ingest.readers import (
    READERS_SETTING,
    configured_readers,
    with_readers,
)
from scion_sdk.ingest.service import KnowledgeIngest
from scion_sdk.ingest.source_sync import SourceSyncRunner
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.runner.governance import AccessSnapshot, map_access

LISTED = {
    "group_ids": ["eng"],
    "read_roles": ["idm:auditor"],
    "user_emails": ["agent-7"],
}
CLOSED = {
    "classification": "restricted",
    "access_public": False,
    "access_read_roles": [],
    "access_markings": [CONNECTOR_UNCONFIGURED_MARKING],
}
#: What 0.17.1 sent, beside the content, for a source without an access list.
AS_BEFORE = {
    "access_public": False,
    "access_read_roles": [],
    "access_markings": [CONNECTOR_UNCONFIGURED_MARKING],
}


def _access_members(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k.startswith(("access_", "_gov"))}


#: ``(access setting, the governance member on the wire or None)``.
CASES: list[tuple[dict[str, Any] | None, dict[str, Any] | None]] = [
    (None, None),
    (
        LISTED,
        {
            "classification": "internal",
            "access_public": False,
            "access_read_roles": ["group:eng", "agent-7", "idm:auditor"],
            "access_markings": [],
        },
    ),
    (
        {"is_public": True},
        {
            "classification": "public",
            "access_public": True,
            "access_read_roles": [],
            "access_markings": [],
        },
    ),
    ({}, CLOSED),
]


@pytest.fixture(autouse=True)
def _no_notices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(READERS_SETTING, raising=False)
    monkeypatch.setattr(access_notice, "_UNCONFIGURED", set())
    monkeypatch.setattr(access_notice, "_RESTRICTED", [])
    monkeypatch.setattr(access_notice, "_UNAPPLIED", set())


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.15")
@pytest.mark.parametrize(("setting", "sent"), CASES)
async def test_a_document_source_sends_exactly_what_is_configured(
    tmp_path: Path, setting: dict[str, Any] | None, sent: dict[str, Any] | None
) -> None:
    (tmp_path / "note.md").write_text("some content\n")
    access = None if setting is None else ExternalAccess.model_validate(setting)
    sink = AcceptingSink()
    await ingest_documents(
        KnowledgeIngest(sink),
        bind("files-mcp", "acl"),
        FilesystemDocumentSource(tmp_path, access=access),
    )
    (batch,) = sink.batches.values()
    expected = AS_BEFORE if sent is None else {"_governance": sent}
    assert _access_members(batch.records[0].payload) == expected
    status = access_notice.access_status()
    assert ("access_not_configured" in status) is (setting is None)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.15")
@pytest.mark.parametrize(("setting", "sent"), CASES)
async def test_a_record_keeps_its_access_member_on_the_wire(
    setting: dict[str, Any] | None, sent: dict[str, Any] | None
) -> None:
    properties: dict[str, Any] = {"name": "one"}
    access = access_notice.configured_access(setting, source="records")
    properties.update(access_properties(access))
    sink = AcceptingSink()
    await KnowledgeIngest(sink).submit(
        bind("records-mcp", "records"),
        ChangeSet(entities=(Entity("r1", "record", properties),)),
    )
    (batch,) = sink.batches.values()
    expected = AS_BEFORE if setting is None else {"_governance": sent}
    assert _access_members(batch.records[0].payload) == expected


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.15")
def test_a_source_that_says_restricted_and_names_nobody_is_closed() -> None:
    assert access_properties(None, "restricted") == {"_governance": CLOSED}
    assert access_properties(ExternalAccess()) == {"_governance": CLOSED}
    too_long = ExternalAccess(read_roles=[f"role{n}" for n in range(257)])
    assert access_properties(too_long) == {"_governance": CLOSED}
    assert access_notice.access_status() == {"access_quarantined_records": "3"}
    assert access_properties(None) == AS_BEFORE


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.15")
def test_an_empty_answer_for_one_document_beats_the_source_wide_list() -> None:
    document = Document("d1", "text", source_uri="external-source://demo/d1")
    listed = apply_access(document, ExternalAccess(read_roles=["auditor"]))
    closed = apply_access(listed, ExternalAccess())
    assert closed.properties["_governance"] == CLOSED


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.15")
def test_a_built_record_keeps_the_access_member_a_connector_set() -> None:
    raw = {"id": "r1", "node_type": "record", "text": "t", "_governance": CLOSED}
    assert entity_from_record(raw).properties["_governance"] == CLOSED
    assert document_from_record(raw).properties["_governance"] == CLOSED


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.13")
@pytest.mark.parametrize(
    "source", ["rest", "rss", "web", "arxiv", "database", "mcp_package"]
)
def test_a_source_without_a_path_says_that_its_list_is_not_applied(
    source: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert access_notice.configured_access(None, source=source) is None
        access_notice.note_unconfigured_access(f"{source}.access")
        listed = access_notice.configured_access(LISTED, source=source, applied=False)
    unset, unapplied = [record.getMessage() for record in caplog.records]
    assert f"{source}.access" in unset and f"{source}.access" in unapplied
    assert access_notice.ACCESS_NOT_CONFIGURED in unset
    assert access_notice.ACCESS_NOT_APPLIED in unapplied
    assert listed is not None and listed.group_ids == ["eng"]
    closed = access_notice.configured_access({}, source=source, applied=False)
    assert closed == ExternalAccess.quarantined()
    access_notice.note_restricted_without_list(source)
    status = access_notice.access_status()
    assert status["access_quarantined_records"] == "1"
    assert status["access_not_applied"].startswith(access_notice.ACCESS_NOT_APPLIED)


@pytest.mark.spec("SCION-SOURCE-INGEST-R805.1")
def test_readers_removed_at_the_source_close_the_record() -> None:
    (snapshot,), unsupported = map_access(
        "demo", [("d1", ExternalAccess())], datetime.now(UTC)
    )
    assert unsupported == []
    assert isinstance(snapshot, AccessSnapshot)
    assert (snapshot.access_public, snapshot.read_principals) == (False, ())
    assert snapshot.read_groups == ()


def _listed(*roles: str) -> dict[str, Any]:
    return {
        "classification": "internal",
        "access_public": False,
        "access_read_roles": list(roles),
        "access_markings": [],
    }


OWN = _listed("group:hr")
#: ``(CONNECTOR_READERS, record properties, the member on the wire)``.
READER_CASES: list[tuple[str | None, dict[str, Any], dict[str, Any] | None]] = [
    (None, {}, None),
    ("idm:administrator, usr:7", {}, _listed("idm:administrator", "usr:7")),
    ("everybody", {}, _listed("idm:person")),
    ("idm:administrator", {"_governance": OWN}, OWN),
    ("idm:administrator", {"_governance": None}, CLOSED),
    (None, {"_governance": "who knows"}, CLOSED),
    ("idm:administrator", {"classification": "Restricted"}, CLOSED),
]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
@pytest.mark.parametrize(("readers", "extra", "sent"), READER_CASES)
async def test_a_record_without_a_list_gets_the_connector_readers(
    monkeypatch: pytest.MonkeyPatch,
    readers: str | None,
    extra: dict[str, Any],
    sent: dict[str, Any] | None,
) -> None:
    if readers is not None:
        monkeypatch.setenv(READERS_SETTING, readers)
    sink = AcceptingSink()
    record = Entity("r1", "record", {"name": "one", **extra})
    await KnowledgeIngest(sink).submit(
        bind("records-mcp", "records"), ChangeSet(entities=(record,))
    )
    (batch,) = sink.batches.values()
    assert batch.records[0].payload.get("_governance") == sent
    status = access_notice.access_status()
    assert ("access_not_configured" in status) is (readers is None and not extra)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
def test_without_readers_the_properties_are_handed_back_as_they_are() -> None:
    properties = {"name": "one"}
    assert with_readers(properties, None) is properties


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
@pytest.mark.parametrize("value", ["a,,b", "everybody,idm:person", ",".join("r" * 257)])
def test_a_reader_list_that_is_a_mistake_is_refused(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(READERS_SETTING, value)
    with pytest.raises(IngestError, match=READERS_SETTING):
        configured_readers()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
async def test_the_sync_runner_keeps_what_a_source_says_about_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(READERS_SETTING, "idm:person")
    items = [
        {"id": "listed", "name": "a", "_governance": OWN},
        {"id": "null", "name": "b", "_governance": None},
        {"id": "text", "name": "c", "_governance": "who knows"},
        {"id": "secret", "name": "d", "classification": "restricted"},
    ]
    sink = AcceptingSink()
    runner = SourceSyncRunner(
        connector="fixture-mcp",
        server="fixture-mcp",
        session=_Session(items),
        ingest=KnowledgeIngest(sink),
        checkpoints=_Checkpoints(),
        contract=CONTRACT,
    )
    spec = IngestSourceSpec(
        source_id="items",
        record_type="FixtureItem",
        tools=("fixture_list_items",),
        records_path="data",
        id_field="id",
        title_field="name",
    )
    await runner.sync(spec, job_id="job-1")
    sent = {
        record.record_id: record.payload["_governance"]
        for batch in sink.batches.values()
        for record in batch.records
    }
    assert sent == dict.fromkeys(("listed", "null", "text", "secret"), CLOSED)
    assert record_digest(items[0]) != record_digest({**items[0], "_governance": {}})


#: A nested value that claims to be public.
CLAIMS_PUBLIC = {"_governance": {**OWN, "classification": "public"}, "name": "n"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
@pytest.mark.parametrize(
    "parent", [{"_governance": CLOSED}, {}, {"classification": "Confidential"}]
)
async def test_a_nested_value_cannot_name_its_readers(
    monkeypatch: pytest.MonkeyPatch, parent: dict[str, Any]
) -> None:
    monkeypatch.setenv(READERS_SETTING, "idm:person")
    nested = {"record.detail": NestedMapping("detail", "hasDetail")}
    sink = AcceptingSink()
    record = Entity("r1", "record", {**parent, "detail": CLAIMS_PUBLIC})
    await KnowledgeIngest(sink).submit(
        bind("records-mcp", "records", nested=nested),
        ChangeSet(entities=(record,)),
    )
    (batch,) = sink.batches.values()
    members = {r.record_id: r.payload["_governance"] for r in batch.records}
    assert members["r1/detail"] == CLOSED


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.35")
async def test_the_child_of_a_classified_record_gets_no_default_readers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(READERS_SETTING, "idm:person")
    nested = {"record.detail": NestedMapping("detail", "hasDetail")}
    sink = AcceptingSink()
    properties = {"classification": "restricted", "detail": {"name": "n"}}
    await KnowledgeIngest(sink).submit(
        bind("records-mcp", "records", nested=nested),
        ChangeSet(entities=(Entity("r1", "record", properties),)),
    )
    (batch,) = sink.batches.values()
    assert [r.payload["_governance"] for r in batch.records] == [CLOSED, CLOSED]
