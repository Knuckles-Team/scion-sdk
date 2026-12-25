"""The links that the records of a connector can take (SCION-SOURCE-INGEST-R926.28).

A field name says which shared key a record carries: ``email`` names a person,
``clone_url`` a repository. The contract of that key says whether the record type may
take part. This module proposes; a person or the builder writes the edge, because only a
real value shows that the field holds what its name says.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from scion_sdk.links.contracts import LINK_CONTRACTS, get_contract
from scion_sdk.links.model import LinkContract
from scion_sdk.manifest.link_vocabulary import LinkRole
from scion_sdk.manifest.sources import IngestSourceDeclaration

__all__ = ["LinkProposal", "link_proposals", "no_link_reason"]

#: What a key names, its contract, and the last words of the fields that hold it. An
#: empty contract: the core has no property that joins two records over this key.
_KEYS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("person", "identity-alias-links", ("email", "email address", "mail")),
    (
        "repository",
        "secret-repo-reference",
        ("clone url", "repository url", "repo url", "git url", "ssh url"),
    ),
    (
        "host",
        "workload-inventory-link",
        ("hostname", "host name", "host", "fqdn", "node name", "mac address"),
    ),
    ("hostname", "network-edge-link", ("domain", "domain name", "hostname", "fqdn")),
    ("media", "media-library-link", ("sha256", "content sha256")),
    ("url", "source-citation-link", ("url", "source url", "page url")),
    (
        "company",
        "customer-commitment-link",
        ("website", "company domain", "web domain"),
    ),
    ("document", "", ("doi", "isbn", "document number")),
    ("address", "", ("street", "street address", "postal address", "postcode")),
    ("product", "", ("barcode", "gtin", "ean", "upc", "sku")),
    ("company", "", ("vat number", "company number", "lei")),
)
_WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+[0-9]*|[A-Z]+[0-9]*|[0-9]+")
#: The reasons, from the nearest to a link to the farthest from one.
_REASONS = (
    "LINK_PROPOSED",
    "LINK_FIELD_MISSING",
    "LINK_CLASS_NOT_LISTED",
    "LINK_KEY_WITHOUT_CONTRACT",
)


@dataclass(frozen=True)
class LinkProposal:
    """One record type that carries a shared key, or could carry one.

    ``code`` is ``LINK_PROPOSED``, ``LINK_FIELD_MISSING`` when a contract takes the record
    type and the source declares no field with its key (``field`` is empty),
    ``LINK_CLASS_NOT_LISTED`` when the contract does not take the record type, or
    ``LINK_KEY_WITHOUT_CONTRACT`` when no contract joins the key.
    """

    source_id: str
    record_type: str
    field: str
    key: str
    code: str
    contract: str = ""
    role: LinkRole | str = ""
    relationship: str = ""

    def edge(self) -> dict[str, str]:
        """The edge to declare on the source; a gap has none."""
        if self.code != "LINK_PROPOSED":
            raise ValueError(f"{self.code}: {self.record_type}.{self.field}")
        return {
            "relationship": self.relationship,
            "target_field": self.field,
            "contract": self.contract,
            "role": self.role,
        }


def _words(field: str) -> str:
    """The last part of a dotted field in lower-case words: ``a.emailAddress`` is ``email address``."""
    return " ".join(_WORD.findall(field.rsplit(".", 1)[-1])).lower()


def _role(contract: LinkContract, record_type: str) -> tuple[LinkRole, str] | None:
    """The role that the contract gives the record type, with the relationship it emits."""
    roles: tuple[LinkRole, ...] = ("anchor", "peer", "reference")
    for role in roles:
        if record_type in contract.classes_for(role):
            said = contract.reference_relationship if role == "reference" else None
            return role, said or contract.key_relationship
    return None


def link_proposals(declared: IngestSourceDeclaration) -> tuple[LinkProposal, ...]:
    """Each key field with no declared edge, in the order of the sources and fields.

    A pure read of the declaration. When one field fits two contracts and one of them
    takes the record type, only that one is given.
    """
    found: list[LinkProposal] = []
    for source in declared.sources:
        mapping = declared.mapping_for(source)
        linked = {(edge.contract, edge.target_field) for edge in source.edges}
        joined = {field for contract, field in linked if contract}
        before = len(found)
        for field in mapping.fields if mapping else ():
            words = _words(field)
            fits = [
                _proposal(source.source_id, source.record_type, field, key, name)
                for key, name, names in _KEYS
                if words in names and (name, field) not in linked
            ]
            ready = [each for each in fits if each.code == "LINK_PROPOSED"]
            found += ready or ([] if field in joined else fits)
        if not joined and len(found) == before:
            found += _without_field(source.source_id, source.record_type)
    return tuple(found)


def _without_field(source_id: str, record_type: str) -> list[LinkProposal]:
    """The contracts that take a record type whose source declares none of their keys."""
    return [
        LinkProposal(
            source_id,
            record_type,
            "",
            contract.key_kind,
            "LINK_FIELD_MISSING",
            contract.name,
        )
        for contract in LINK_CONTRACTS.values()
        if _role(contract, record_type)
    ]


def _proposal(
    source_id: str, record_type: str, field: str, key: str, name: str
) -> LinkProposal:
    if not name:
        code = "LINK_KEY_WITHOUT_CONTRACT"
        return LinkProposal(source_id, record_type, field, key, code)
    taken = _role(get_contract(name), record_type)
    if taken is None:
        code = "LINK_CLASS_NOT_LISTED"
        return LinkProposal(source_id, record_type, field, key, code, name)
    role, relationship = taken
    return LinkProposal(
        source_id, record_type, field, key, "LINK_PROPOSED", name, role, relationship
    )


def no_link_reason(declared: IngestSourceDeclaration) -> str:
    """Why the connector declares no link to records of another system; empty when it does."""
    if any(edge.contract for source in declared.sources for edge in source.edges):
        return ""
    if not declared.sources:
        return "NO_RECORD_TYPE"
    codes = {each.code for each in link_proposals(declared)}
    return next((code for code in _REASONS if code in codes), "NO_KEY_FIELD")
