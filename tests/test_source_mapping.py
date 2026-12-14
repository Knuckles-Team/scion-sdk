"""A dotted source ID path and one field map per source (SCION-SOURCE-INGEST-R927, SCION-SOURCE-INGEST-R928)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from scion_sdk.ingest.live_declaration import build_declaration, source_meta
from scion_sdk.manifest.resource_derivation import derive_descriptors, scan_ontology
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.mcp._content_descriptors import _merge_descriptor
from tests.test_source_sync import _Checkpoints, _Ingest, _runner, _Session

KG = "https://knuckles-team.github.io/ontology/core#"
ONTOLOGY = """@prefix : <https://knuckles-team.github.io/ontology/core#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
:ParcelRecord a owl:Class .
:parcelNumber a owl:DatatypeProperty .
:landUse a owl:DatatypeProperty .
"""
FEATURES = [
    {"attributes": {"OBJECTID": 11, "APN": "A-1"}, "geometry": None},
    {"attributes": {"OBJECTID": 12, "APN": "A-2"}, "geometry": None},
]


def _arcgis_spec(**overrides: Any) -> IngestSourceSpec:
    values: dict[str, Any] = {
        "source_id": "parcels",
        "record_type": "ParcelRecord",
        "tools": ("arcgis_query",),
        "records_path": "features",
        "id_field": "attributes.OBJECTID",
    }
    values.update(overrides)
    return IngestSourceSpec.model_validate(values)


@pytest.mark.spec("SCION-SOURCE-INGEST-R927")
async def test_a_dotted_id_path_reads_the_id_under_attributes() -> None:
    ingest = _Ingest()

    class _Arcgis(_Session):
        async def call_tool(self, name: str, arguments: Any) -> Any:
            return {"features": FEATURES}

    runner = _runner(_Arcgis([]), ingest, _Checkpoints())
    report = await runner.sync(_arcgis_spec(), mode="full")
    assert report.state == "completed", report.reason
    ids = [e.id for _, changes in ingest.batches for e in changes.entities]
    assert ids == ["11", "12"]


@pytest.mark.spec("SCION-SOURCE-INGEST-R927")
async def test_a_declared_id_path_that_does_not_resolve_fails_the_run() -> None:
    class _Arcgis(_Session):
        async def call_tool(self, name: str, arguments: Any) -> Any:
            return {"features": [*FEATURES, {"attributes": {"APN": "A-3"}}]}

    ingest = _Ingest()
    runner = _runner(_Arcgis([]), ingest, _Checkpoints())
    report = await runner.sync(_arcgis_spec(), mode="full")
    assert report.state == "failed"
    assert report.reason == "malformed_result"
    assert ingest.batches == []


def _parcel_tool(name: str, key: str) -> SimpleNamespace:
    record = {
        "type": "object",
        "properties": {"id": {"type": "integer"}, key: {"type": "string"}},
    }
    return SimpleNamespace(
        name=name,
        parameters={"type": "object", "properties": {}},
        output_schema={
            "type": "object",
            "x-fastmcp-wrap-result": True,
            "properties": {"result": {"type": "array", "items": record}},
        },
        annotations=SimpleNamespace(readOnlyHint=True),
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R928")
def test_two_sources_of_one_class_each_keep_their_own_field_map() -> None:
    tools = [
        _parcel_tool("get_city_parcels", "parcel_no"),
        _parcel_tool("get_county_parcels", "apn"),
    ]
    declared = {
        "SOURCES": [
            source_meta(
                tool="get_city_parcels",
                source_id="city-parcels",
                record_type="ParcelRecord",
                id_field="parcel_no",
                ontology_class=f"{KG}ParcelRecord",
                fields={"parcel_no": f"{KG}parcelNumber"},
            ),
            source_meta(
                tool="get_county_parcels",
                source_id="county-parcels",
                record_type="ParcelRecord",
                id_field="apn",
                ontology_class=f"{KG}ParcelRecord",
                fields={"apn": f"{KG}parcelNumber"},
            ),
        ]
    }
    declaration = build_declaration("deed-mcp", tools, declared=declared)
    assert set(declaration.source_mappings) == {"city-parcels", "county-parcels"}
    assert (
        "ParcelRecord" not in declaration.schema_mappings
    )  # disputed, so no shared one
    terms = scan_ontology([ONTOLOGY])
    bound: dict[str, set[str]] = {}
    for descriptor in derive_descriptors("deed-mcp", tools, terms):
        merged = _merge_descriptor(descriptor, declaration, terms)
        bound[merged["operation"]] = {
            f["name"]
            for f in merged["fields"]
            if f.get("ontology_property") == f"{KG}parcelNumber"
        }
    assert bound == {"get_city_parcels": {"parcel_no"}, "get_county_parcels": {"apn"}}


@pytest.mark.spec("SCION-SOURCE-INGEST-R928")
def test_sources_that_agree_still_share_the_record_type_mapping() -> None:
    tools = [_parcel_tool("a", "apn"), _parcel_tool("b", "apn")]
    entries = [
        source_meta(
            tool=name,
            source_id=f"parcels-{name}",
            record_type="ParcelRecord",
            id_field="apn",
            ontology_class=f"{KG}ParcelRecord",
            fields={"apn": f"{KG}parcelNumber"},
        )
        for name in ("a", "b")
    ]
    declaration = build_declaration("deed-mcp", tools, declared={"SOURCES": entries})
    assert declaration.schema_mappings["ParcelRecord"].fields == {
        "apn": f"{KG}parcelNumber"
    }
    assert set(declaration.source_mappings) == {"parcels-a", "parcels-b"}
