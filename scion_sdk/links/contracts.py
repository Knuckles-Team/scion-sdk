"""The link-contract model and registry (SCION-SOURCE-INGEST-R926.1).

One contract per cross-connector join. Every connector that names a contract
mints the same shared key node, ``linkkey:<contract>:<key>``, so the engine can
derive the core property over the key with no per-pair mapping code. A contract
is frozen data; the registry is built once at import and never mutates.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

from scion_sdk.links.entries import builtin_contracts
from scion_sdk.links.keys import MAX_KEY_LENGTH
from scion_sdk.links.model import LinkContract, LinkContractError, LinkMode
from scion_sdk.manifest.link_vocabulary import (
    HAS_LINK_KEY,
    LINK_KEY_NODE_TYPE,
    PEER_KEY_RELATIONSHIPS,
    LinkRole,
)

__all__ = [
    "HAS_LINK_KEY",
    "LINK_CONTRACTS",
    "LINK_KEY_NODE_TYPE",
    "PEER_KEY_RELATIONSHIPS",
    "LinkContract",
    "LinkContractError",
    "LinkMode",
    "LinkRole",
    "build_registry",
    "declaration_problem",
    "get_contract",
    "key_node_id",
    "normalize_key",
]


def build_registry(contracts: Iterable[LinkContract]) -> Mapping[str, LinkContract]:
    """A read-only registry by name; a duplicate name refuses."""
    registry: dict[str, LinkContract] = {}
    for contract in contracts:
        if contract.name in registry:
            raise ValueError(f"duplicate link contract {contract.name!r}")
        registry[contract.name] = contract
    return MappingProxyType(registry)


#: Every shipped contract, by name. Each join adds its entry here.
LINK_CONTRACTS: Mapping[str, LinkContract] = build_registry(builtin_contracts())


def get_contract(name: str) -> LinkContract:
    """The contract named ``name``; an unknown name refuses ``LINK_CONTRACT_UNKNOWN``."""
    try:
        return LINK_CONTRACTS[name]
    except KeyError:
        raise LinkContractError(
            "LINK_CONTRACT_UNKNOWN", f"no link contract named {name!r}"
        ) from None


def declaration_problem(
    contract_name: str,
    role: LinkRole,
    record_type: str,
    relationship: str | None = None,
) -> LinkContractError | None:
    """Why an edge declaration is wrong, or ``None`` when it is right.

    A declaration error of the connector, not of any record: an unknown contract
    (``LINK_CONTRACT_UNKNOWN``) or a role or record type the contract does not
    take (``LINK_ROLE_CLASS_MISMATCH``). Certification and the declaration
    loaders refuse it before any sync starts (SCION-SOURCE-INGEST-R926.3).
    """
    try:
        contract = get_contract(contract_name)
    except LinkContractError as exc:
        return exc
    problem = contract.role_problem(role, record_type, relationship)
    if problem is None:
        return None
    return LinkContractError("LINK_ROLE_CLASS_MISMATCH", problem)


def normalize_key(contract: LinkContract, raw: object) -> str:
    """The contract's key for ``raw``; a value that is no key refuses ``LINK_KEY_INVALID``."""
    try:
        key = contract.normalizer(str(raw))
    except ValueError as exc:
        raise LinkContractError(
            "LINK_KEY_INVALID", f"contract {contract.name}: {exc}"
        ) from None
    kind, _, value = key.partition(":")
    if (
        kind not in contract.key_kinds
        or not value
        or len(value) > MAX_KEY_LENGTH
        or any(ch.isspace() or ord(ch) < 32 for ch in key)
    ):
        raise LinkContractError(
            "LINK_KEY_INVALID",
            f"contract {contract.name}: the normalizer returned no usable {contract.key_kind} key",
        )
    return key


def key_node_id(contract: LinkContract, key: str) -> str:
    """The id of the shared key node: ``linkkey:<contract>:<key>``."""
    return f"linkkey:{contract.name}:{key}"
