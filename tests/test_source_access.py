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
from ingest_fakes import AcceptingSink, bind

from scion_sdk import access_notice
from scion_sdk.adapters.document_sources import (
    FilesystemDocumentSource,
    access_properties,
    apply_access,
    ingest_documents,
)
from scion_sdk.contracts import CONNECTOR_UNCONFIGURED_MARKING, ExternalAccess
from scion_sdk.ingest import document_from_record, entity_from_record
from scion_sdk.ingest.model import ChangeSet, Document, Entity
from scion_sdk.ingest.service import KnowledgeIngest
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
    monkeypatch.setattr(access_notice, "_UNCONFIGURED", set())
    monkeypatch.setattr(access_notice, "_RESTRICTED", [])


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
def test_record_data_cannot_name_its_own_readers() -> None:
    raw = {"id": "r1", "node_type": "record", "text": "t", "_governance": CLOSED}
    assert "_governance" not in entity_from_record(raw).properties
    assert "_governance" not in document_from_record(raw).properties


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.13")
@pytest.mark.parametrize(
    "source", ["rest", "rss", "web", "arxiv", "database", "mcp_package"]
)
def test_a_source_without_a_path_says_that_its_list_is_not_applied(
    source: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert access_notice.configured_access(None, source=source) is None
        access_notice.note_unconfigured_access(source)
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
