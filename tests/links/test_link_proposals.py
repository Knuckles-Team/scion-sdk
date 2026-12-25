"""The builder proposes the links that the records of a connector can take (R926.28)."""

from __future__ import annotations

import pytest

from scion_sdk.links.proposals import LinkProposal, link_proposals, no_link_reason
from scion_sdk.manifest.sources import IngestSourceDeclaration

pytestmark = pytest.mark.spec("SCION-SOURCE-INGEST-R926.28")


def _declared(record_type="User", fields=("id", "email"), edges=()):
    return IngestSourceDeclaration.model_validate(
        {
            "connector": "demo-mcp",
            "sources": [
                {
                    "source_id": "demo-records",
                    "record_type": record_type,
                    "tools": ["demo_list"],
                    "id_field": "id",
                    "edges": list(edges),
                }
            ],
            "schema_mappings": {
                record_type: {
                    "ontology_class": record_type,
                    "fields": {name: name for name in fields},
                }
            },
        }
    )


@pytest.mark.parametrize(
    ("record_type", "field", "contract", "role", "relationship"),
    [
        ("User", "email", "identity-alias-links", "peer", "hasAliasKey"),
        ("User", "profile.emailAddress", "identity-alias-links", "peer", "hasAliasKey"),
        ("Host", "fqdn", "workload-inventory-link", "peer", "hasHostKey"),
        ("DnsRecord", "domain", "network-edge-link", "peer", "hasHostnameKey"),
        ("Repository", "clone_url", "secret-repo-reference", "anchor", "hasLinkKey"),
        ("File", "sha256", "media-library-link", "peer", "hasMediaKey"),
        ("WebCapture", "url", "source-citation-link", "anchor", "hasLinkKey"),
        ("SearchResult", "url", "source-citation-link", "reference", "citesCapture"),
        (
            "Company",
            "website",
            "customer-commitment-link",
            "reference",
            "commitsService",
        ),
    ],
)
def test_a_known_key_field_gives_an_edge_that_loads(
    record_type, field, contract, role, relationship
):
    declared = _declared(record_type, ("id", field))
    (found,) = [p for p in link_proposals(declared) if p.contract == contract]
    assert found.code == "LINK_PROPOSED"
    assert found.edge() == {
        "relationship": relationship,
        "target_field": field,
        "contract": contract,
        "role": role,
    }
    linked = _declared(record_type, ("id", field), [found.edge()])
    assert [p for p in link_proposals(linked) if p.contract == contract] == []
    assert no_link_reason(linked) == ""


def test_a_class_that_the_contract_does_not_list_is_named_and_not_proposed():
    declared = _declared("Contributor", ("id", "email"))
    (found,) = link_proposals(declared)
    assert (found.code, found.role) == ("LINK_CLASS_NOT_LISTED", "")
    with pytest.raises(ValueError, match="LINK_CLASS_NOT_LISTED"):
        found.edge()
    assert no_link_reason(declared) == "LINK_CLASS_NOT_LISTED"


@pytest.mark.parametrize("field", ["doi", "barcode", "street_address", "vat_number"])
def test_a_key_that_no_contract_joins_is_named_as_a_gap(field):
    declared = _declared("Thing", ("id", field))
    (found,) = link_proposals(declared)
    assert isinstance(found, LinkProposal)
    assert (found.code, found.contract) == ("LINK_KEY_WITHOUT_CONTRACT", "")
    assert no_link_reason(declared) == "LINK_KEY_WITHOUT_CONTRACT"


def test_each_connector_without_a_link_has_one_reason():
    assert no_link_reason(_declared()) == "LINK_PROPOSED"
    assert no_link_reason(_declared("Thing", ("id", "colour"))) == "NO_KEY_FIELD"
    empty = IngestSourceDeclaration(connector="demo-mcp")
    assert no_link_reason(empty) == "NO_RECORD_TYPE"


@pytest.mark.parametrize(
    "field", ["email_verified", "ip_address", "host_count", "ghost"]
)
def test_a_field_that_only_sounds_like_a_key_is_no_proposal(field):
    assert link_proposals(_declared("Thing", ("id", field))) == ()


def test_a_record_type_that_a_contract_takes_and_that_shows_no_key_is_named():
    declared = _declared("Repository", ("id", "state"))
    (found,) = link_proposals(declared)
    assert (found.code, found.field) == ("LINK_FIELD_MISSING", "")
    assert found.contract == "secret-repo-reference"
    assert no_link_reason(declared) == "LINK_FIELD_MISSING"
