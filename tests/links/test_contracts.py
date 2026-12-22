"""The link-contract model, registry and key normalizers (SCION-SOURCE-INGEST-R926.1)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from scion_sdk.links import (
    HAS_LINK_KEY,
    LINK_CONTRACTS,
    LINK_KEY_NODE_TYPE,
    MAX_KEY_LENGTH,
    PEER_KEY_RELATIONSHIPS,
    KeyNormalizer,
    LinkContract,
    LinkContractError,
    LinkMode,
    LinkRole,
    build_registry,
    declaration_problem,
    get_contract,
    key_node_id,
    lower_trimmed,
    make_normalizer,
    normalize_key,
)
from scion_sdk.links.entries import builtin_contracts
from tests.links.link_support import install, peer_contract, ticket_contract
from tests.links.pair_support import assert_pair_mints_one_key


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
def test_registry_returns_frozen_contracts_and_refuses_unknown_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract(), peer_contract())
    found = get_contract("ticket-link")
    assert found.name == "ticket-link"
    assert get_contract("ticket-link") is found
    mutable: Any = found
    with pytest.raises(ValidationError):
        mutable.name = "renamed"
    with pytest.raises(LinkContractError) as unknown:
        get_contract("no-such-contract")
    assert unknown.value.code == "LINK_CONTRACT_UNKNOWN"
    with pytest.raises(ValueError, match="duplicate link contract"):
        build_registry([ticket_contract(), ticket_contract()])
    registry: Any = LINK_CONTRACTS
    with pytest.raises(TypeError):
        registry["x"] = ticket_contract()


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
def test_a_malformed_key_refuses_and_a_normalized_key_is_pure() -> None:
    contract = ticket_contract()
    assert normalize_key(contract, " inc0012345 ") == "ticket:INC0012345"
    assert normalize_key(contract, "INC0012345") == normalize_key(
        contract, "inc0012345"
    )
    assert key_node_id(contract, "ticket:INC0012345") == (
        "linkkey:ticket-link:ticket:INC0012345"
    )
    for bad in ("", "   ", "not a ticket", "INC1", "INC" + "9" * 600):
        with pytest.raises(LinkContractError) as refused:
            normalize_key(contract, bad)
        assert refused.value.code == "LINK_KEY_INVALID"
    wrong_prefix = ticket_contract(normalizer=lambda raw: f"other:{raw}")
    with pytest.raises(LinkContractError) as drift:
        normalize_key(wrong_prefix, "x")
    assert drift.value.code == "LINK_KEY_INVALID"
    spaced = ticket_contract(normalizer=lambda raw: "ticket:a b")
    with pytest.raises(LinkContractError):
        normalize_key(spaced, "x")
    hostname = make_normalizer("host", lower_trimmed, r"[a-z0-9.-]+")
    assert hostname(" DB01.Example.Test ") == "host:db01.example.test"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
def test_a_contract_checks_its_mode_roles_and_template() -> None:
    contract = ticket_contract()
    assert contract.role_problem("anchor", "Ticket") is None
    assert contract.role_problem("reference", "ChatRoom") is None
    assert "not a anchor class" in (contract.role_problem("anchor", "ChatRoom") or "")
    assert "takes no peer" in (contract.role_problem("peer", "Node") or "")
    assert peer_contract().role_problem("anchor", "Node") is not None
    base = contract.model_dump()
    with pytest.raises(ValidationError, match="key_template"):
        LinkContract.model_validate({**base, "key_template": "other:{x}"})
    with pytest.raises(ValidationError, match="takes no peer classes"):
        LinkContract.model_validate({**base, "peer_classes": ("Node",)})
    with pytest.raises(ValidationError):
        LinkContract.model_validate({**base, "name": "Bad Name"})


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
def test_each_deriving_peer_contract_emits_its_own_key_relationship() -> None:
    peers = {
        name: contract.key_relationship
        for name, contract in LINK_CONTRACTS.items()
        if contract.mode == "peer"
    }
    assert peers == {
        "workload-inventory-link": "hasHostKey",
        "network-edge-link": "hasHostnameKey",
        "identity-alias-links": "hasAliasKey",
        "media-library-link": "hasMediaKey",
        "robot-device-link": "hasDeviceKey",
        "meal-nutrition-link": HAS_LINK_KEY,
    }
    assert set(peers.values()) - {HAS_LINK_KEY} == PEER_KEY_RELATIONSHIPS
    for name, contract in LINK_CONTRACTS.items():
        if contract.mode == "anchor_reference":
            assert contract.key_relationship == HAS_LINK_KEY, name

    host = get_contract("workload-inventory-link")
    assert host.role_problem("peer", "Host", "hasHostKey") is None
    for wrong in (HAS_LINK_KEY, "hasDeviceKey"):
        problem = declaration_problem(host.name, "peer", "Host", wrong)
        assert problem is not None and problem.code == "LINK_ROLE_CLASS_MISMATCH"
        assert "hasHostKey" in str(problem)
    with pytest.raises(ValidationError, match="key_relationship"):
        LinkContract.model_validate(
            {**ticket_contract().model_dump(), "key_relationship": "hasHostKey"}
        )
    with pytest.raises(ValidationError, match="key_relationship"):
        LinkContract.model_validate(
            {**peer_contract().model_dump(), "key_relationship": "refersTo"}
        )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.1")
def test_the_shared_names_are_stable() -> None:
    assert (HAS_LINK_KEY, LINK_KEY_NODE_TYPE) == ("hasLinkKey", "LinkKey")
    assert MAX_KEY_LENGTH == 512
    role: LinkRole = "peer"
    mode: LinkMode = "peer"
    normalizer: KeyNormalizer = peer_contract().normalizer
    assert normalizer("Db01") == "host:db01"
    assert peer_contract().mode == mode and peer_contract().classes_for(role) == (
        "Node",
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.3")
def test_declaration_problem_names_a_connector_error_and_never_a_data_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())
    assert declaration_problem("ticket-link", "anchor", "Ticket") is None
    unknown = declaration_problem("missing", "anchor", "Ticket")
    assert unknown is not None and unknown.code == "LINK_CONTRACT_UNKNOWN"
    wrong = declaration_problem("ticket-link", "anchor", "ChatRoom")
    assert wrong is not None and wrong.code == "LINK_ROLE_CLASS_MISMATCH"


# --- The shipped contracts: both recorded sides reach one key node ---


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.5")
async def test_incident_timeline_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("incident_timeline", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.6")
async def test_service_slo_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("service_slo", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.7")
async def test_workload_inventory_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("workload_inventory", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.8")
async def test_customer_commitment_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("customer_commitment", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.9")
async def test_code_data_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("code_data", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.10")
async def test_network_edge_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("network_edge", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.11")
async def test_process_instance_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("process_instance", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.12")
async def test_control_evidence_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("control_evidence", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.13")
async def test_identity_alias_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("identity_alias", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.14")
async def test_secret_repo_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("secret_repo", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.15")
async def test_media_library_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("media_library", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.16")
async def test_robot_device_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("robot_device", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.17")
async def test_source_citation_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("source_citation", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.18")
async def test_workload_identity_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("workload_identity", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.19")
async def test_cdc_table_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("cdc_table", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.20")
async def test_meal_nutrition_two_sources_mint_one_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await assert_pair_mints_one_key("meal_nutrition", monkeypatch)


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.5")
@pytest.mark.parametrize(
    ("contract", "raw", "key"),
    [
        ("incident-timeline-link", "CHG0030001", "change:CHG0030001"),
        ("workload-inventory-link", "AA:BB:CC:00:11:22", "device:aabbcc001122"),
        ("workload-inventory-link", "device:AA-BB-CC-00-11-22", "device:aabbcc001122"),
        ("customer-commitment-link", "https://www.Acme.com/x", "customer:acme.com"),
        ("code-data-link", "topic:orders.v1", "topic:orders.v1"),
        ("code-data-link", "collection:Main.Docs", "collection:main.docs"),
        ("process-instance-link", "app:Billing App", "app:billing-app"),
        ("network-edge-link", "*.Home.Example", "hostname:*.home.example"),
        ("cdc-table-link", "topic:cdc.orders", "topic:cdc.orders"),
        (
            "secret-repo-reference",
            "ssh://git@Host.example/Acme/Api/",
            "repository:host.example/acme/api",
        ),
    ],
)
def test_a_contract_mints_each_of_its_key_kinds(
    contract: str, raw: str, key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LINK_FORGE_HOSTS", "host.example")
    assert normalize_key(get_contract(contract), raw) == key


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.5")
def test_the_identity_key_refuses_when_no_tenant_key_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scion_sdk import privacy_reference

    monkeypatch.delenv("PERSISTENCE_IDENTITY_HMAC_KEY_REF", raising=False)
    privacy_reference._reference_key.cache_clear()
    with pytest.raises(LinkContractError) as refusal:
        normalize_key(get_contract("identity-alias-links"), "ada@example.com")
    assert refusal.value.code == "LINK_KEY_INVALID"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.5")
def test_a_reference_edge_must_emit_the_contract_relationship() -> None:
    assert (
        declaration_problem(
            "service-slo-link", "reference", "UptimeMonitor", "observesService"
        )
        is None
    )
    problem = declaration_problem(
        "service-slo-link", "reference", "UptimeMonitor", "timelineOf"
    )
    assert problem is not None and problem.code == "LINK_ROLE_CLASS_MISMATCH"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.5")
def test_every_shipped_contract_names_a_complete_entry() -> None:
    assert len(LINK_CONTRACTS) == 16
    assert list(LINK_CONTRACTS.values()) == list(builtin_contracts())
    for contract in LINK_CONTRACTS.values():
        assert (contract.mode == "peer") == (contract.reference_relationship is None)
        assert contract.key_kind in contract.key_kinds
        assert any(contract.classes_for(role) for role in ("anchor", "peer"))
