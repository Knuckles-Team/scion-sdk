"""Certification of the link edges a connector declares (SCION-SOURCE-INGEST-R926.4)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from scion_sdk.links.contracts import LinkContractError, get_contract
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.ontology.core_catalog import resolve_property

__all__ = ["LinkEdgeVerdict", "check_link_edges"]


@dataclass(frozen=True)
class LinkEdgeVerdict:
    """The verdict on one declared edge that names a link contract.

    ``code`` is empty when the edge is certified, otherwise one of
    ``LINK_CONTRACT_UNKNOWN``, ``LINK_ROLE_CLASS_MISMATCH`` or
    ``LINK_PROPERTY_UNDECLARED``.
    """

    source_id: str
    record_type: str
    relationship: str
    contract: str
    role: str
    code: str = ""
    detail: str = ""

    @property
    def certified(self) -> bool:
        """Whether the edge passed every check."""
        return not self.code

    def document(self) -> dict[str, Any]:
        """A JSON-compatible rendering."""
        return {
            "source_id": self.source_id,
            "record_type": self.record_type,
            "relationship": self.relationship,
            "contract": self.contract,
            "role": self.role,
            "certified": self.certified,
            "code": self.code,
            "detail": self.detail,
        }


def check_link_edges(
    sources: Iterable[IngestSourceSpec],
) -> tuple[LinkEdgeVerdict, ...]:
    """One verdict per declared edge that names a contract, in declaration order.

    The contract must exist, the role must fit its mode, the source's record
    type must be a class the contract lists for that role, and the contract's
    derived core property must resolve in the pinned core catalog. A pure read
    of the declaration: no call leaves the process.
    """
    verdicts: list[LinkEdgeVerdict] = []
    for source in sources:
        for edge in source.edges:
            if edge.contract is None or edge.role is None:
                continue
            code, detail = "", ""
            try:
                contract = get_contract(edge.contract)
            except LinkContractError as exc:
                code, detail = exc.code, str(exc)
            else:
                problem = contract.role_problem(edge.role, source.record_type)
                if problem is not None:
                    code, detail = "LINK_ROLE_CLASS_MISMATCH", problem
                elif not resolve_property(contract.derived_property):
                    code = "LINK_PROPERTY_UNDECLARED"
                    detail = (
                        f"the core catalog does not declare {contract.derived_property}"
                    )
            verdicts.append(
                LinkEdgeVerdict(
                    source_id=source.source_id,
                    record_type=source.record_type,
                    relationship=edge.relationship,
                    contract=edge.contract,
                    role=edge.role,
                    code=code,
                    detail=detail,
                )
            )
    return tuple(verdicts)
