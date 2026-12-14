"""The link-contract model and registry (SCION-SOURCE-INGEST-R926.1).

One contract per cross-connector join. Every connector that names a contract
mints the same shared key node, ``linkkey:<contract>:<key>``, so the engine can
derive the core property over the key with no per-pair mapping code. A contract
is frozen data; the registry is built once at import and never mutates.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from scion_sdk.links.keys import MAX_KEY_LENGTH, KeyNormalizer
from scion_sdk.manifest.link_vocabulary import (
    HAS_LINK_KEY,
    LINK_KEY_NODE_TYPE,
    LinkRole,
)

__all__ = [
    "HAS_LINK_KEY",
    "LINK_CONTRACTS",
    "LINK_KEY_NODE_TYPE",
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

LinkMode = Literal["anchor_reference", "peer"]

_NAME = r"^[a-z][a-z0-9-]{0,63}$"
_MODE_ROLES: Mapping[str, tuple[LinkRole, ...]] = MappingProxyType(
    {"anchor_reference": ("anchor", "reference"), "peer": ("peer",)}
)


class LinkContractError(ValueError):
    """A link contract refusal; ``code`` is the stable machine code.

    Codes: ``LINK_CONTRACT_UNKNOWN``, ``LINK_KEY_INVALID``,
    ``LINK_ROLE_CLASS_MISMATCH``, ``LINK_PROPERTY_UNDECLARED``.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


class LinkContract(BaseModel):
    """One join's shared key contract.

    ``mode`` ``anchor_reference`` takes the roles ``anchor`` and ``reference``;
    ``peer`` takes the role ``peer`` only. ``anchor_classes``,
    ``reference_classes`` and ``peer_classes`` list the record types (a source's
    ``record_type``) allowed to take each role. ``derived_property`` is the
    local name of the core property the engine derives over the key.
    ``normalizer`` is a pure function from one raw value to the full key.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=_NAME)
    key_kind: str = Field(pattern=_NAME)
    key_template: str = Field(min_length=1, max_length=128)
    normalizer: KeyNormalizer
    mode: LinkMode
    derived_property: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    anchor_classes: tuple[str, ...] = ()
    reference_classes: tuple[str, ...] = ()
    peer_classes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> LinkContract:
        if not self.key_template.startswith(f"{self.key_kind}:"):
            raise ValueError("key_template must start with '<key_kind>:'")
        allowed = _MODE_ROLES[self.mode]
        for role in ("anchor", "reference", "peer"):
            if role not in allowed and self.classes_for(role):
                raise ValueError(f"mode {self.mode} takes no {role} classes")
        return self

    def classes_for(self, role: LinkRole) -> tuple[str, ...]:
        """The record types allowed to take ``role`` in this contract."""
        return {
            "anchor": self.anchor_classes,
            "reference": self.reference_classes,
            "peer": self.peer_classes,
        }[role]

    def role_problem(self, role: LinkRole, record_type: str) -> str | None:
        """Why ``record_type`` cannot take ``role``, or ``None`` when it can."""
        if role not in _MODE_ROLES[self.mode]:
            return f"contract {self.name} has mode {self.mode}; it takes no {role}"
        if record_type not in self.classes_for(role):
            return f"{record_type} is not a {role} class of contract {self.name}"
        return None


def build_registry(contracts: Iterable[LinkContract]) -> Mapping[str, LinkContract]:
    """A read-only registry by name; a duplicate name refuses."""
    registry: dict[str, LinkContract] = {}
    for contract in contracts:
        if contract.name in registry:
            raise ValueError(f"duplicate link contract {contract.name!r}")
        registry[contract.name] = contract
    return MappingProxyType(registry)


#: Every shipped contract, by name. Each join adds its entry here.
LINK_CONTRACTS: Mapping[str, LinkContract] = build_registry(())


def get_contract(name: str) -> LinkContract:
    """The contract named ``name``; an unknown name refuses ``LINK_CONTRACT_UNKNOWN``."""
    try:
        return LINK_CONTRACTS[name]
    except KeyError:
        raise LinkContractError(
            "LINK_CONTRACT_UNKNOWN", f"no link contract named {name!r}"
        ) from None


def declaration_problem(
    contract_name: str, role: LinkRole, record_type: str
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
    problem = contract.role_problem(role, record_type)
    if problem is None:
        return None
    return LinkContractError("LINK_ROLE_CLASS_MISMATCH", problem)


def normalize_key(contract: LinkContract, raw: object) -> str:
    """The contract's key for ``raw``; a value that is no key refuses ``LINK_KEY_INVALID``."""
    prefix = f"{contract.key_kind}:"
    try:
        key = contract.normalizer(str(raw))
    except ValueError as exc:
        raise LinkContractError(
            "LINK_KEY_INVALID", f"contract {contract.name}: {exc}"
        ) from None
    if (
        not key.startswith(prefix)
        or len(key) == len(prefix)
        or len(key) > MAX_KEY_LENGTH + len(prefix)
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
