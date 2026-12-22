"""Declared source edges: owner, steward and assignment references (SCION-SOURCE-INGEST-R004.36)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build
from ingest_fakes import bind
from pydantic import ValidationError

from scion_sdk.ingest import DeclarationError, load_declaration
from scion_sdk.ingest._sync_models import MAX_REFUSAL_SAMPLES
from scion_sdk.ingest.live_declaration import source_meta
from scion_sdk.ingest.model import EntityRef
from scion_sdk.ingest.request import build_request
from scion_sdk.ingest.source_sync import LinkRefusalSample
from scion_sdk.manifest.sources import EdgeSpec, IngestSourceSpec
from tests.links.link_support import install, source, ticket_contract
from tests.test_source_sync import _Checkpoints, _Ingest, _runner, _Session

INCIDENTS = [
    {
        "sys_id": "inc-1",
        "short_description": "db01 down",
        "assignment_group": {"value": "grp-db", "display_value": "Database Ops"},
        "assigned_to": {"value": "usr-ann", "display_value": "Ann"},
        "watch_list": [{"value": "usr-bob"}, {"value": "usr-ann"}],
        "sys_updated_on": "2026-10-01",
    },
    {
        "sys_id": "inc-2",
        "short_description": "unassigned",
        "assignment_group": "",
        "assigned_to": "usr-cat",
        "watch_list": [],
        "sys_updated_on": "2026-10-02",
    },
]

EDGES = (
    {
        "relationship": "assignedToGroup",
        "target_field": "assignment_group",
        "target_type": "AssignmentGroup",
        "target_id_key": "value",
        "target_fields": {"name": "display_value"},
    },
    {
        "relationship": "assignedTo",
        "target_field": "assigned_to",
        "target_type": "Person",
        "target_id_key": "value",
        "target_fields": {"name": "display_value"},
    },
    {
        "relationship": "watchedBy",
        "target_field": "watch_list",
        "target_type": "Person",
        "target_id_key": "value",
    },
)


def _spec(edges: Any = EDGES) -> IngestSourceSpec:
    return IngestSourceSpec.model_validate(
        {
            "source_id": "incidents",
            "record_type": "Incident",
            "tools": ("servicenow_get_incidents",),
            "records_path": "data",
            "id_field": "sys_id",
            "cursor_field": "sys_updated_on",
            "edges": edges,
        }
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.36")
def test_source_meta_declares_edges_and_refuses_bad_ones() -> None:
    meta = source_meta(
        source_id="incidents",
        record_type="Incident",
        id_field="sys_id",
        tool="servicenow_get_incidents",
        edges=list(EDGES[:1]),
    )
    (entry,) = meta["connector_sources"]
    assert entry["edges"][0]["relationship"] == "assignedToGroup"
    assert _spec().edges[0] == EdgeSpec.model_validate(EDGES[0])
    with pytest.raises(ValidationError):
        _spec([{**EDGES[0], "relationship": "has space"}])
    with pytest.raises(ValidationError):
        _spec([{**EDGES[0], "target_id_template": "group"}])
    with pytest.raises(ValidationError):
        _spec([{**EDGES[0], "unknown": 1}])


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.36")
async def test_runner_emits_reference_targets_and_relationships() -> None:
    session, ingest, checkpoints = _Session(INCIDENTS), _Ingest(), _Checkpoints()
    report = await _runner(session, ingest, checkpoints).sync(_spec(), mode="full")
    assert report.state == "completed" and report.submitted == 2
    (_binding, changes) = ingest.batches[0]
    by_id = {entity.id: entity for entity in changes.entities}
    # Records first, then each referenced target once.
    assert [e.id for e in changes.entities[:2]] == ["inc-1", "inc-2"]
    assert by_id["AssignmentGroup:grp-db"].node_type == "AssignmentGroup"
    assert by_id["AssignmentGroup:grp-db"].properties == {"name": "Database Ops"}
    assert by_id["Person:usr-ann"].properties == {"name": "Ann"}
    assert by_id["Person:usr-bob"].properties == {}
    # A scalar reference (sysparm_exclude_reference_link) is the id itself.
    assert by_id["Person:usr-cat"].properties == {}
    edges = {(r.source.id, r.relationship, r.target) for r in changes.relationships}
    assert edges == {
        ("inc-1", "assignedToGroup", "AssignmentGroup:grp-db"),
        ("inc-1", "assignedTo", "Person:usr-ann"),
        ("inc-1", "watchedBy", "Person:usr-bob"),
        ("inc-1", "watchedBy", "Person:usr-ann"),
        ("inc-2", "assignedTo", "Person:usr-cat"),
    }
    assert all(
        isinstance(r.source, EntityRef) and r.source.node_type == "Incident"
        for r in changes.relationships
    )
    # The record digest covers its references: an unchanged record re-sends nothing.
    again = await _runner(session, ingest, checkpoints).sync(_spec())
    assert again.submitted == 0 and len(ingest.batches) == 1


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.36")
async def test_scalar_and_dotted_references_and_the_wire_reference() -> None:
    records = [
        {"sys_id": "ci-1", "owned_by": "usr-ann", "sys_updated_on": "1"},
        {"sys_id": "ci-2", "owner": {"id": 7, "name": "Cat"}, "sys_updated_on": "2"},
    ]
    spec = IngestSourceSpec.model_validate(
        {
            "source_id": "cmdb-cis",
            "record_type": "ConfigurationItem",
            "tools": ("servicenow_get_table",),
            "records_path": "data",
            "id_field": "sys_id",
            "edges": [
                {
                    "relationship": "ownedBy",
                    "target_field": "owned_by",
                    "target_type": "Person",
                },
                {
                    "relationship": "ownedBy",
                    "target_field": "owner.id",
                    "target_type": "Person",
                    "target_id_template": "user/{id}",
                },
            ],
        }
    )
    session, ingest, checkpoints = _Session(records), _Ingest(), _Checkpoints()
    await _runner(session, ingest, checkpoints).sync(spec, mode="full")
    (_binding, changes) = ingest.batches[0]
    assert {(r.source.id, r.target) for r in changes.relationships} == {
        ("ci-1", "Person:usr-ann"),
        ("ci-2", "user/7"),
    }
    binding = bind(
        "servicenow-mcp",
        "cmdb-cis",
        server="servicenow-mcp",
        tool="servicenow_get_table",
    )
    request = build_request(binding, changes, previous=None)
    references = {r.relation_reference for r in request.relationships}
    assert references == {
        "connector:servicenow-mcp#relations/ConfigurationItem/ownedBy"
    }
    assert all(
        r.provenance.tool == "servicenow_get_table" for r in request.relationships
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R004.36")
async def test_target_stream_names_the_other_sources_record_without_a_stub() -> None:
    records = [{"sys_id": "rel-1", "parent": "ci-app", "child": "ci-db"}]
    spec = IngestSourceSpec.model_validate(
        {
            "source_id": "cmdb-ci-relationships",
            "record_type": "CIRelationship",
            "tools": ("servicenow_get_table",),
            "records_path": "data",
            "id_field": "sys_id",
            "edges": [
                {
                    "relationship": "relationshipParent",
                    "target_field": "parent",
                    "target_type": "ConfigurationItem",
                    "target_id_template": "{id}",
                    "target_stream": "cmdb-cis",
                }
            ],
        }
    )
    session, ingest, checkpoints = _Session(records), _Ingest(), _Checkpoints()
    await _runner(session, ingest, checkpoints).sync(spec, mode="full")
    (_binding, changes) = ingest.batches[0]
    assert [e.id for e in changes.entities] == ["rel-1"]
    (edge,) = changes.relationships
    assert edge.target == EntityRef(id="ci-app", stream="cmdb-cis")


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
async def test_contract_edge_mints_the_shared_key_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())
    records = [
        {"id": "t-1", "number": " inc0012345 ", "owner": "usr-ann", "updated": "1"},
        {"id": "t-2", "number": "INC0099999", "owner": "usr-bob", "updated": "2"},
        {"id": "t-3", "number": "INC0012345", "owner": "", "updated": "3"},
    ]
    spec = IngestSourceSpec.model_validate(
        source(
            "Ticket",
            [
                {
                    "relationship": "hasLinkKey",
                    "target_field": "number",
                    "contract": "ticket-link",
                    "role": "anchor",
                },
                EDGES[1] | {"target_field": "owner"},
            ],
            cursor_field="updated",
        )
    )
    session, ingest, checkpoints = _Session(records), _Ingest(), _Checkpoints()
    report = await _runner(session, ingest, checkpoints).sync(spec, mode="full")
    assert report.state == "completed" and report.submitted == 3
    (_binding, changes) = ingest.batches[0]
    keys = {e.id: e for e in changes.entities if e.node_type == "LinkKey"}
    assert sorted(keys) == [
        "linkkey:ticket-link:ticket:INC0012345",
        "linkkey:ticket-link:ticket:INC0099999",
    ]
    assert keys["linkkey:ticket-link:ticket:INC0012345"].properties == {
        "contract": "ticket-link",
        "key": "ticket:INC0012345",
    }
    links = {
        (r.source.id, r.target)
        for r in changes.relationships
        if r.relationship == "hasLinkKey"
    }
    assert links == {
        ("t-1", "linkkey:ticket-link:ticket:INC0012345"),
        ("t-2", "linkkey:ticket-link:ticket:INC0099999"),
        ("t-3", "linkkey:ticket-link:ticket:INC0012345"),
    }
    # An edge with no contract keeps the declared target template.
    assert {
        r.target for r in changes.relationships if r.relationship == "assignedTo"
    } == {
        "Person:usr-ann",
        "Person:usr-bob",
    }


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
async def test_a_declaration_error_fails_the_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())

    async def refusal(
        edge: dict[str, Any], number: str, record_type: str = "Ticket"
    ) -> str:
        spec = IngestSourceSpec.model_validate(
            source(record_type, [edge], cursor_field="updated")
        )
        records = [{"id": "t-1", "number": number, "updated": "1"}]
        ingest = _Ingest()
        report = await _runner(_Session(records), ingest, _Checkpoints()).sync(
            spec, mode="full"
        )
        assert report.state == "failed" and report.submitted == 0
        assert ingest.batches == []
        return str(report.reason)

    anchor = {
        "relationship": "hasLinkKey",
        "target_field": "number",
        "contract": "ticket-link",
        "role": "anchor",
    }
    assert await refusal(anchor | {"contract": "missing"}, "INC0012345") == (
        "LINK_CONTRACT_UNKNOWN"
    )
    assert await refusal(anchor, "INC0012345", "ChatRoom") == "LINK_ROLE_CLASS_MISMATCH"
    peer = anchor | {"role": "peer"}
    assert await refusal(peer, "INC0012345") == "LINK_ROLE_CLASS_MISMATCH"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
async def test_a_reference_edge_emits_its_own_relationship_and_replays_to_the_same_node(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())
    spec = IngestSourceSpec.model_validate(
        source(
            "ChatRoom",
            [
                {
                    "relationship": "timelineOf",
                    "target_field": "incident",
                    "contract": "ticket-link",
                    "role": "reference",
                }
            ],
        )
    )
    records = [{"id": "room-9", "incident": "inc0012345"}]
    nodes = []
    for _ in range(2):
        ingest = _Ingest()
        await _runner(_Session(records), ingest, _Checkpoints()).sync(spec, mode="full")
        (_binding, changes) = ingest.batches[0]
        (edge,) = changes.relationships
        assert (edge.source.id, edge.relationship) == ("room-9", "timelineOf")
        nodes.append(edge.target)
    assert nodes == ["linkkey:ticket-link:ticket:INC0012345"] * 2


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
def test_edge_spec_validates_the_contract_declaration() -> None:
    base = {"relationship": "hasLinkKey", "target_field": "number"}
    assert (
        EdgeSpec.model_validate(
            base | {"contract": "ticket-link", "role": "anchor"}
        ).target_type
        == "LinkKey"
    )
    for bad in (
        base | {"contract": "ticket-link"},
        base | {"role": "anchor"},
        {
            "relationship": "refersTo",
            "target_field": "n",
            "contract": "c",
            "role": "peer",
        },
        base | {"contract": "c", "role": "anchor", "relationship": "hasHostKey"},
        base | {"contract": "c", "role": "anchor", "target_type": "Thing"},
        base | {"contract": "c", "role": "anchor", "target_stream": "other"},
        base | {"contract": "Bad Name", "role": "anchor"},
        base | {"contract": "c", "role": "owner"},
        {"relationship": "refersTo", "target_field": "n"},
    ):
        with pytest.raises(ValidationError):
            EdgeSpec.model_validate(bad)
    for emitted in ("hasLinkKey", "hasHostKey"):
        EdgeSpec.model_validate(
            base | {"contract": "c", "role": "peer", "relationship": emitted}
        )
    EdgeSpec.model_validate(
        {
            "relationship": "timelineOf",
            "target_field": "n",
            "contract": "c",
            "role": "reference",
        }
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
async def test_a_malformed_key_refuses_one_edge_and_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())
    spec = IngestSourceSpec.model_validate(
        source(
            "Ticket",
            [
                {
                    "relationship": "hasLinkKey",
                    "target_field": "number",
                    "contract": "ticket-link",
                    "role": "anchor",
                },
                EDGES[1] | {"target_field": "owner"},
            ],
            cursor_field="updated",
        )
    )
    records = [
        {"id": "t-1", "number": "INC0012345", "owner": "usr-ann", "updated": "1"},
        {"id": "t-2", "number": "not a ticket", "owner": "usr-bob", "updated": "2"},
    ] + [
        {
            "id": f"bad-{i}",
            "number": "??",
            "owner": "usr-cat",
            "updated": f"{i + 3:03d}",
        }
        for i in range(MAX_REFUSAL_SAMPLES + 5)
    ]
    ingest = _Ingest()
    report = await _runner(_Session(records), ingest, _Checkpoints()).sync(
        spec, mode="full"
    )
    assert report.state == "completed"
    assert report.submitted == len(records)
    (_binding, changes) = ingest.batches[0]
    assert {e.id for e in changes.entities if e.node_type == "Ticket"} >= {"t-1", "t-2"}
    edges = {(r.source.id, r.relationship) for r in changes.relationships}
    # The record keeps its other edges; the refused key emits no edge and no key node.
    assert ("t-2", "assignedTo") in edges and ("t-2", "hasLinkKey") not in edges
    assert ("t-1", "hasLinkKey") in edges
    assert [e.id for e in changes.entities if e.node_type == "LinkKey"] == [
        "linkkey:ticket-link:ticket:INC0012345"
    ]
    # Never silent: an exact count and a bounded sample, in the report the runner returns.
    assert report.link_refusals == MAX_REFUSAL_SAMPLES + 6
    assert len(report.link_refusal_samples) == MAX_REFUSAL_SAMPLES
    first = report.link_refusal_samples[0]
    assert isinstance(first, LinkRefusalSample)
    assert (first.record_id, first.code, first.contract) == (
        "t-2",
        "LINK_KEY_INVALID",
        "ticket-link",
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
def test_the_manifest_loader_refuses_a_connector_error_before_any_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(monkeypatch, ticket_contract())

    def sources(record_type: str, contract: str) -> str:
        return (
            "from scion_sdk.ingest.live_declaration import source_meta\n"
            f"SOURCES = (source_meta(tool='demo_list_items', source_id='tickets',"
            f" record_type='{record_type}', id_field='id', edges=[{{'relationship':"
            f" 'hasLinkKey', 'target_field': 'number', 'contract': '{contract}',"
            " 'role': 'anchor'}]),)\n"
            "SCHEMA_MAPPINGS = {}\nRESOURCES = ()\n"
        )

    def load(record_type: str, contract: str) -> Any:
        build(tmp_path, sources=sources(record_type, contract))
        monkeypatch.syspath_prepend(str(tmp_path))
        for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
            monkeypatch.delitem(sys.modules, name)
        try:
            return load_declaration("democonn")
        finally:
            for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
                sys.modules.pop(name)

    assert load("Ticket", "ticket-link").sources[0].edges[0].contract == "ticket-link"
    with pytest.raises(DeclarationError, match="LINK_CONTRACT_UNKNOWN"):
        load("Ticket", "missing")
    with pytest.raises(DeclarationError, match="LINK_ROLE_CLASS_MISMATCH"):
        load("ChatRoom", "ticket-link")
