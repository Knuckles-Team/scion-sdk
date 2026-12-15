"""Class lists against the gap ledger, keys with no real host, entry selection, namespaced ids and the keyed person pass-through (SCION-SOURCE-INGEST-R926.1, .3, .5, .7, .13, .13.1, .14)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from scion_sdk.ingest._sync_records import _resolve
from scion_sdk.links import (
    LINK_CONTRACTS,
    LinkContractError,
    declaration_problem,
    get_contract,
    normalize_key,
)
from scion_sdk.manifest.edge_path import (
    PathSegment,
    check_path,
    parse_path_segment,
    split_path,
)
from scion_sdk.manifest.sources import EdgeSpec
from tests.links.pair_support import FIXTURES, assert_pair_mints_one_key

LEDGER: list[dict[str, Any]] = json.loads(
    (FIXTURES / "ledger_packets.json").read_text(encoding="utf-8")
)
KEY_PAIRS: dict[str, Any] = json.loads(
    (FIXTURES / "key_pairs.json").read_text(encoding="utf-8")
)
_TENANT_KEY = "link-fixes-tenant-key-0123456789abcdef"


@pytest.fixture
def tenant(monkeypatch: pytest.MonkeyPatch) -> None:
    """A tenant with an identity key and one configured code forge."""
    from scion_sdk import privacy_reference

    monkeypatch.setenv("LINK_FIXES_KEY", _TENANT_KEY)
    monkeypatch.setenv("PERSISTENCE_IDENTITY_HMAC_KEY_REF", "env://LINK_FIXES_KEY")
    monkeypatch.setenv("LINK_FORGE_HOSTS", KEY_PAIRS["forge_hosts"])
    privacy_reference._reference_key.cache_clear()
    yield
    privacy_reference._reference_key.cache_clear()


def _pairs() -> list[tuple[str, str, str, str]]:
    return [
        (row["connector"], row["contract"], row["role"], record_type)
        for row in LEDGER
        for record_type in row["record_types"]
    ]


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
@pytest.mark.parametrize(("connector", "contract", "role", "record_type"), _pairs())
def test_every_ledger_packet_class_is_accepted_in_its_role(
    connector: str, contract: str, role: str, record_type: str
) -> None:
    relationship = (
        get_contract(contract).reference_relationship if role == "reference" else None
    )
    assert declaration_problem(contract, role, record_type, relationship) is None, (
        connector
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
def test_the_ledger_table_covers_every_packet_and_matches_by_exact_record_type() -> (
    None
):
    assert len(LEDGER) == 79
    assert {row["contract"] for row in LEDGER} <= set(LINK_CONTRACTS)
    # one rule: the declared record type, exact and case-sensitive
    assert declaration_problem("secret-repo-reference", "anchor", "repository") is None
    assert declaration_problem("secret-repo-reference", "anchor", "Repository") is None
    for wrong in ("REPOSITORY", "Repositories", "repository ", "frigatecamera"):
        assert declaration_problem("secret-repo-reference", "anchor", wrong)
    assert declaration_problem("workload-inventory-link", "peer", "frigatecamera")
    assert declaration_problem("workload-inventory-link", "anchor", "FrigateCamera")


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.7")
@pytest.mark.parametrize(
    "case", KEY_PAIRS["refused"], ids=lambda c: f"{c['contract']}:{c['raw']!r}"
)
def test_a_value_that_is_no_real_key_refuses_that_edge(
    case: dict[str, str], tenant: None
) -> None:
    with pytest.raises(LinkContractError) as refusal:
        normalize_key(get_contract(case["contract"]), case["raw"])
    assert refusal.value.code == "LINK_KEY_INVALID"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.7")
@pytest.mark.parametrize(
    "case", KEY_PAIRS["accepted"], ids=lambda c: f"{c['contract']}:{c['raw']!r}"
)
def test_a_real_value_still_mints_its_key(case: dict[str, str], tenant: None) -> None:
    contract = get_contract(case["contract"])
    key = case["key"]
    if key.startswith("same-as:"):
        assert normalize_key(contract, case["raw"]) == normalize_key(
            contract, key.removeprefix("same-as:")
        )
    else:
        assert normalize_key(contract, case["raw"]) == key


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.13.1")
def test_an_already_keyed_person_value_passes_through_unchanged() -> None:
    """A zero-PII projection emits the alias from the keyed value alone."""
    contract = get_contract("identity-alias-links")
    keyed = "person:" + "0123456789abcdef" * 4
    assert normalize_key(contract, keyed) == keyed
    assert normalize_key(contract, f"  {keyed}  ") == keyed
    for other in (
        "person:",
        "person:ada@example.com",
        "person:not-a-digest",
        "person:" + "0123456789ABCDEF" * 4,
        "person:" + ("0123456789abcdef" * 4)[:-1],
    ):
        with pytest.raises(LinkContractError) as refusal:
            normalize_key(contract, other)
        assert refusal.value.code == "LINK_KEY_INVALID"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
def test_a_path_selects_one_list_entry_by_a_field() -> None:
    record = {
        "Env": [
            {"name": "TZ", "value": "UTC"},
            {"name": "CLIENT_ID", "value": "app-1"},
            {"name": "CLIENT_ID", "value": "app-2"},
            {"name": "a.b", "value": "dotted"},
            "not-a-mapping",
        ],
        "one": {"kind": "x", "v": "single"},
        "n": {"Env": [{"name": "CLIENT_ID", "value": "nested"}]},
    }
    assert _resolve(record, "Env[name=CLIENT_ID].value") == ["app-1", "app-2"]
    assert _resolve(record, "Env[name=TZ].value") == ["UTC"]
    assert _resolve(record, 'Env[name="a.b"].value') == ["dotted"]
    assert _resolve(record, "Env[name=client_id].value") == []
    assert _resolve(record, "Env[name=MISSING].value") == []
    assert _resolve(record, "one[kind=x].v") == ["single"]
    assert _resolve(record, "n.Env[name=CLIENT_ID].value") == ["nested"]
    assert _resolve(record, "Env[name=TZ]") == [{"name": "TZ", "value": "UTC"}]
    assert _resolve(record, "n.Env.0") == []
    assert split_path('a[x="b.c"].d') == ['a[x="b.c"]', "d"]
    assert parse_path_segment("a.b") == PathSegment("a.b")
    assert parse_path_segment('Env[name="x y"]') == PathSegment("Env", "name", "x y")
    check_path("Env[name=A].value")
    with pytest.raises(ValueError, match="field"):
        check_path("Env[name]")


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
@pytest.mark.parametrize(
    "bad",
    ["Env[name]", "Env[=x]", "Env[name=x", "Env]name=x[", "[name=x]", "Env[a=b][c=d]"],
)
def test_a_malformed_selector_refuses_the_declaration(bad: str) -> None:
    with pytest.raises(ValidationError):
        EdgeSpec(relationship="r", target_field=bad, target_type="T")


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
def test_a_key_namespace_needs_a_contract() -> None:
    with pytest.raises(ValidationError):
        EdgeSpec(
            relationship="r", target_field="f", target_type="T", key_namespace="sys"
        )
    edge = EdgeSpec(
        relationship="hasLinkKey",
        target_field="id",
        contract="incident-timeline-link",
        role="anchor",
        key_namespace="sys",
    )
    assert edge.key_namespace == "sys"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
@pytest.mark.parametrize(
    "stem",
    ["workload_identity_env_entry", "identity_alias_url_entry", "incident_namespaced"],
)
async def test_recorded_pairs_read_entries_and_namespaces(
    stem: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    await assert_pair_mints_one_key(stem, monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.5")
def test_an_incident_id_of_another_system_is_namespaced_by_that_system() -> None:
    contract = get_contract("incident-timeline-link")
    assert normalize_key(contract, "ms:4711") == "incident:ms:4711"
    assert normalize_key(contract, "ms:4711") != normalize_key(contract, "other:4711")
    assert normalize_key(contract, "ms:INC0010001") == normalize_key(
        contract, "INC0010001"
    )


def _edge_sources() -> list[dict[str, Any]]:
    edges = {
        "Client": ("hasLinkKey", "clientId", "workload-identity-link", "anchor"),
        "Host": ("hasLinkKey", "name", "workload-inventory-link", "peer"),
        "Stack": (
            "protectedByApp",
            "Env[name=CLIENT_ID].value",
            "workload-identity-link",
            "reference",
        ),
    }
    return [
        {
            "source_id": record_type.lower(),
            "record_type": record_type,
            "tools": (f"list_{record_type.lower()}",),
            "records_path": "data",
            "id_field": "id",
            "edges": [
                {
                    "relationship": relationship,
                    "target_field": field,
                    "contract": contract,
                    "role": role,
                }
            ],
        }
        for record_type, (relationship, field, contract, role) in edges.items()
    ]


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
def test_a_declaration_with_contract_edges_round_trips_through_its_dump() -> None:
    from scion_sdk.manifest.sources import IngestSourceDeclaration

    declaration = IngestSourceDeclaration.model_validate(
        {"connector": "demo", "sources": _edge_sources()}
    )
    again = IngestSourceDeclaration.model_validate(
        declaration.model_dump(exclude_unset=True)
    )
    assert again == declaration
    assert {e.role for s in again.sources for e in s.edges} == {
        "anchor",
        "peer",
        "reference",
    }
    # a target_type the connector supplies stays refused
    supplied = _edge_sources()
    supplied[0]["edges"][0]["target_type"] = "LinkKey"
    with pytest.raises(ValidationError, match="target_type"):
        IngestSourceDeclaration.model_validate(
            {"connector": "demo", "sources": supplied}
        )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
async def test_the_served_declaration_resource_carries_contract_edges() -> None:
    from fastmcp import Client, FastMCP
    from mcp_types import ToolAnnotations

    from scion_sdk.ingest.live_declaration import source_meta
    from scion_sdk.manifest.resource_descriptor import RESOURCES_URI
    from scion_sdk.manifest.sources import IngestSourceDeclaration
    from scion_sdk.mcp.declaration_resource import register_live_declaration

    server = FastMCP("demo")
    for spec in _edge_sources():

        def read() -> dict:
            return {"data": []}

        server.tool(
            read,
            name=spec["tools"][0],
            annotations=ToolAnnotations(readOnlyHint=True),
            meta=source_meta(
                source_id=spec["source_id"],
                record_type=spec["record_type"],
                id_field="id",
                preset={"params_style": "args"},
                edges=spec["edges"],
            ),
        )

    async def surfaces(_: list[dict[str, Any]]) -> dict[str, Any]:
        return {}

    register_live_declaration(server, "demo", surface_summary=surfaces)
    async with Client(server) as client:
        contents = await client.read_resource(RESOURCES_URI)
    body = json.loads(contents[0].text)
    served = IngestSourceDeclaration.model_validate(body)
    edges = {s.record_type: s.edges[0] for s in served.sources}
    assert {k: e.role for k, e in edges.items()} == {
        "Client": "anchor",
        "Host": "peer",
        "Stack": "reference",
    }
    assert edges["Stack"].target_field == "Env[name=CLIENT_ID].value"
    assert all("target_type" not in e for s in body["sources"] for e in s["edges"])
