"""What a source says about access reaches the engine's gate, and only that.

Four cases for every source family: no access list, a configured list, a public
source, and a list that names nobody.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from ingest_fakes import AcceptingSink, bind

from scion_sdk import access_notice
from scion_sdk.adapters.document_sources import (
    FilesystemDocumentSource,
    access_properties,
    ingest_documents,
)
from scion_sdk.contracts import CONNECTOR_UNCONFIGURED_MARKING, ExternalAccess
from scion_sdk.ingest.model import ChangeSet, Entity
from scion_sdk.ingest.service import KnowledgeIngest
from scion_sdk.runner.governance import map_access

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
    governed = access_properties(ExternalAccess(), "restricted")
    assert governed == {"_governance": CLOSED}
    too_long = ExternalAccess(read_roles=[f"role{n}" for n in range(257)])
    assert access_properties(too_long) == {"_governance": CLOSED}
    assert access_notice.access_status() == {"access_quarantined_records": "2"}
    assert access_properties(ExternalAccess()) == AS_BEFORE


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.13")
@pytest.mark.parametrize(
    "source", ["rest", "rss", "web", "arxiv", "database", "mcp_package"]
)
def test_each_source_takes_the_access_setting(
    source: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert access_notice.configured_access(None, source=source) == ExternalAccess()
        access_notice.note_unconfigured_access(source)
    (warning,) = caplog.records
    assert f"{source}.access" in warning.getMessage()
    assert access_notice.ACCESS_NOT_CONFIGURED in warning.getMessage()
    access_notice.note_restricted_without_list(source)
    assert access_notice.access_status()["access_quarantined_records"] == "1"
    assert access_notice.configured_access(LISTED, source=source).group_ids == ["eng"]
    closed = access_notice.configured_access({}, source=source)
    assert closed == ExternalAccess.quarantined()
    assert access_notice.configured_access({"is_public": True}, source=source).is_public


@pytest.mark.spec("SCION-SOURCE-INGEST-R805.1")
def test_an_access_batch_leaves_an_unconfigured_record_alone() -> None:
    from datetime import UTC, datetime

    snapshots, unsupported = map_access(
        "demo", [("d1", ExternalAccess())], datetime.now(UTC)
    )
    assert (snapshots, unsupported) == ([], [])
