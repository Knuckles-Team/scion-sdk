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
from tests.links.link_support import install, peer_contract, ticket_contract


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
