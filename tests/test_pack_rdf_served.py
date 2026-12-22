"""A declaration reaches the real engine as one contract pack (SCION-CONNECTOR-CONTROL-R067.8).

The product path: declaration, pack, import, then the served SPARQL read.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest
from live_engine import live_ingest  # noqa: F401
from live_pack import enroll, import_pack, importer_client
from medulla import MedullaClient

from scion_sdk.artifacts.declared_contract import with_readable_contract
from scion_sdk.manifest.pack_turtle import (
    CURSOR_KIND,
    PROVENANCE_FIELDS,
    declaration_digest,
    load_pack_declaration,
)
from scion_sdk.manifest.views import (
    MappingViewDrift,
    check_mapping_view,
    read_certification_record,
    write_certification_record,
    write_mapping_view,
)
from scion_sdk.mcp.content import ConnectorContent
from tests.test_pack_turtle import DOC

CP = "https://knuckles-team.github.io/ontology/connector-pack#"
SERIAL_DOC = DOC["sources"][0]


async def _contract(client: MedullaClient) -> set[tuple[str, str]]:
    """Every (predicate, value) of the contract and the nodes below it."""
    found = await client.rdf.sparql(
        f"SELECT ?p ?o WHERE {{ ?s ?p ?o . ?c a <{CP}IngestContract> . "
        "FILTER(STRSTARTS(STR(?s), STR(?c))) }"
    )
    return {
        (predicate.value.removeprefix(CP), value.value)
        for predicate, value in found.rows
        if predicate.value.startswith(CP)
    }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R067")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R067.8")
async def test_declaration_to_engine_pack_end_to_end(live_ingest, tmp_path) -> None:  # noqa: F811
    enroll()
    client = await importer_client()
    try:
        declaration = load_pack_declaration(DOC)
        write_mapping_view(tmp_path, declaration)
        await import_pack(
            client,
            ConnectorContent(declaration.connector, tmp_path, "1.0.0"),
            declaration,
        )
        read = await _contract(client)
        digest = declaration_digest(declaration)
        source = declaration.sources[0]
        promised = {
            ("contractVersion", declaration.contract_version),
            ("contractDigest", digest),
            ("privacyClass", "internal"),
            ("cursorKind", CURSOR_KIND[source.cursor.mode]),
            ("defaultAcl", "quarantine"),
            *(("requiredField", name) for name in PROVENANCE_FIELDS),
            ("objectName", source.name),
            ("ontologyClass", source.class_iri),
            ("keyField", "serial"),
            ("sourceField", "serial"),
            ("mapsPredicate", source.field_mappings[0].property_iri),
        }
        assert promised <= read, promised - read
        write_certification_record(tmp_path, declaration, digest)
        assert read_certification_record(tmp_path)["contract_digest"] == digest

        changed = load_pack_declaration({**DOC, "contract_version": "2"})
        assert declaration_digest(changed) != digest
        write_mapping_view(tmp_path, changed)
        view = tmp_path / "ontology" / "mappings" / "source.yaml"
        view.write_text(view.read_text() + "# hand edit\n")
        with pytest.raises(MappingViewDrift):
            check_mapping_view(tmp_path, changed)
    finally:
        await client.close()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R067.8")
def test_features_are_named_as_not_readable_by_a_query() -> None:
    declaration = load_pack_declaration(DOC)
    assert declaration.unreadable_by_query == ("feature:widgets",)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R067.8")
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"privacy_classes": ["internal", "personal"]}, "one privacy class"),
        ({"name": "gadgets", "cursor": {"mode": "offset"}}, "one cursor kind"),
    ],
)
def test_a_contract_that_could_not_be_read_back_is_refused(
    change: dict[str, Any], reason: str
) -> None:
    document = copy.deepcopy(DOC)
    second = {**copy.deepcopy(SERIAL_DOC), **change}
    if "name" in change:
        document["sources"].append(second)
    else:
        document["sources"] = [second]
    with pytest.raises(ValueError, match=reason):
        load_pack_declaration(document)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R067.8")
def test_a_contract_with_no_privacy_class_loads_and_is_named_as_unreadable() -> None:
    document = copy.deepcopy(DOC)
    document["sources"][0]["privacy_classes"] = []
    declaration = load_pack_declaration(document)
    assert "contract: no privacy class is stated" in declaration.unreadable_by_query
    assert with_readable_contract((), declaration) == ()
