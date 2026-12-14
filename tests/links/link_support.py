"""Shared fixtures of the link-contract tests: one synthetic contract and its registry."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from scion_sdk.links import (
    LinkContract,
    build_registry,
    make_normalizer,
    upper_trimmed,
)

#: A property the pinned core catalog declares, so a contract naming it certifies.
DECLARED_PROPERTY = "affectsService"
#: A property no release declares yet, so a contract naming it refuses.
UNDECLARED_PROPERTY = "notYetDeclaredLink"


def ticket_contract(
    *,
    name: str = "ticket-link",
    derived_property: str = DECLARED_PROPERTY,
    normalizer: Callable[[str], str] | None = None,
) -> LinkContract:
    """An anchor-and-reference contract over ``ticket:{number}``."""
    return LinkContract(
        name=name,
        key_kind="ticket",
        key_template="ticket:{number}",
        normalizer=normalizer
        or make_normalizer("ticket", upper_trimmed, r"[A-Z]{2,5}[0-9]{3,10}"),
        mode="anchor_reference",
        derived_property=derived_property,
        reference_relationship="timelineOf",
        anchor_classes=("Ticket",),
        reference_classes=("ChatRoom",),
    )


def peer_contract() -> LinkContract:
    """A peer contract over ``host:{name}``."""
    return LinkContract(
        name="host-link",
        key_kind="host",
        key_template="host:{name}",
        normalizer=make_normalizer("host", str.lower, r"[a-z0-9.-]+"),
        mode="peer",
        derived_property=DECLARED_PROPERTY,
        peer_classes=("Node",),
    )


def install(monkeypatch: pytest.MonkeyPatch, *contracts: LinkContract) -> None:
    """Make ``contracts`` the shipped registry for the duration of one test."""
    monkeypatch.setattr(
        "scion_sdk.links.contracts.LINK_CONTRACTS", build_registry(contracts)
    )


def source(
    record_type: str, edges: list[dict[str, Any]], **extra: Any
) -> dict[str, Any]:
    """One declared source over ``record_type`` with the given edges."""
    return {
        "source_id": record_type.lower(),
        "record_type": record_type,
        "tools": (f"list_{record_type.lower()}",),
        "records_path": "data",
        "id_field": "id",
        "edges": edges,
        **extra,
    }
