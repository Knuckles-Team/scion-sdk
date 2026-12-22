"""The link-contract model (SCION-SOURCE-INGEST-R926.1).

Frozen data and the one refusal type. The registry, the lookup and the key
functions are in :mod:`scion_sdk.links.contracts`; the shipped entries are in
:mod:`scion_sdk.links.entries`.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from scion_sdk.links.keys import KeyNormalizer
from scion_sdk.manifest.link_vocabulary import (
    HAS_LINK_KEY,
    PEER_KEY_RELATIONSHIPS,
    LinkRole,
)

__all__ = ["LinkContract", "LinkContractError", "LinkMode"]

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
    ``normalizer`` is a pure function from one raw value to the full key. A join
    that keys more than one kind of thing (a host or a device, a table or a
    topic) names the others in ``alt_key_kinds``; the normalizer may mint any of
    them. ``reference_relationship`` is the relationship every reference edge of
    the contract emits; an ``anchor_reference`` contract names it and a ``peer``
    contract has none. ``key_relationship`` is the relationship every other edge
    of the contract emits: ``hasLinkKey`` from an anchor, and from a peer the
    contract's own sub-property of it, so the engine derives ``derived_property``
    from the keys of this contract alone. A peer contract keeps ``hasLinkKey``
    only when the engine derives nothing between its peers.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(pattern=_NAME)
    key_kind: str = Field(pattern=_NAME)
    key_template: str = Field(min_length=1, max_length=128)
    normalizer: KeyNormalizer
    mode: LinkMode
    derived_property: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    alt_key_kinds: tuple[str, ...] = ()
    reference_relationship: str | None = Field(
        default=None, pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$"
    )
    key_relationship: str = HAS_LINK_KEY
    anchor_classes: tuple[str, ...] = ()
    reference_classes: tuple[str, ...] = ()
    peer_classes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> LinkContract:
        if not self.key_template.startswith(f"{self.key_kind}:"):
            raise ValueError("key_template must start with '<key_kind>:'")
        if (self.mode == "anchor_reference") != (
            self.reference_relationship is not None
        ):
            raise ValueError(
                "an anchor_reference contract names its reference_relationship; a peer has none"
            )
        scoped = PEER_KEY_RELATIONSHIPS if self.mode == "peer" else frozenset()
        if self.key_relationship not in {HAS_LINK_KEY, *scoped}:
            raise ValueError(
                f"mode {self.mode} takes no key_relationship {self.key_relationship}"
            )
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

    def role_problem(
        self, role: LinkRole, record_type: str, relationship: str | None = None
    ) -> str | None:
        """Why ``record_type`` cannot take ``role``, or ``None`` when it can.

        When ``relationship`` is given it must be the one the role emits: the
        ``reference_relationship`` of a reference, else the ``key_relationship``.
        """
        if role not in _MODE_ROLES[self.mode]:
            return f"contract {self.name} has mode {self.mode}; it takes no {role}"
        if record_type not in self.classes_for(role):
            return f"{record_type} is not a {role} class of contract {self.name}"
        emitted = (
            self.reference_relationship
            if role == "reference"
            else self.key_relationship
        )
        if relationship is not None and relationship != emitted:
            return (
                f"{role} edges of contract {self.name} emit {emitted}, "
                f"not {relationship}"
            )
        return None

    @property
    def key_kinds(self) -> tuple[str, ...]:
        """Every key kind the normalizer may mint, primary first."""
        return (self.key_kind, *self.alt_key_kinds)
