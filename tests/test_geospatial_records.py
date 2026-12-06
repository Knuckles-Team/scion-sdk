"""Normalized geospatial live-feed records and the family's boundary rules.

Bound to SCION-SOURCE-INGEST-R018 (the family records and hint resolution)
and SCION-SOURCE-INGEST-R018.1 (honesty and ethics). Companion to
tests/test_taxonomy_records.py and tests/test_earth_observation_records.py.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import get_args

import pytest
from pydantic import ValidationError

from scion_sdk.geospatial.mappings import (
    GEOSPATIAL_CLASS_IRIS,
    resolve_ontology_class,
)
from scion_sdk.geospatial.records import (
    GEOSPATIAL_SCHEMA_VERSION,
    CameraCoverage,
    EstimateKind,
    GeospatialEvent,
    GeospatialFix,
    TrackedAsset,
)

_NOW = datetime(2026, 1, 2, tzinfo=UTC)
_CORE = "https://knuckles-team.github.io/ontology/core#"


def _fix_fields(**overrides: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "latitude": 33.43,
        "longitude": -112.01,
        "observed_at_utc": _NOW,
        "estimate_kind": "observed",
    }
    fields.update(overrides)
    return fields


# spec: SCION-SOURCE-INGEST-R018
@pytest.mark.spec("SCION-SOURCE-INGEST-R018")
def test_a_fix_carries_its_wgs84_position_and_observed_time() -> None:
    fix = GeospatialFix(
        **_fix_fields(
            altitude_metres=9500.0,
            course_over_ground=91.5,
            speed_over_ground=102.3,
            fix_sequence=17,
            source_ref="opensky:abc123",
        )
    )

    assert fix.latitude == 33.43
    assert fix.longitude == -112.01
    assert fix.observed_at_utc == _NOW
    assert fix.altitude_metres == 9500.0
    assert fix.course_over_ground == 91.5
    assert fix.speed_over_ground == 102.3
    assert fix.fix_sequence == 17
    assert fix.estimate_kind == "observed"
    assert fix.source_ref == "opensky:abc123"


# spec: SCION-SOURCE-INGEST-R018
@pytest.mark.spec("SCION-SOURCE-INGEST-R018")
def test_a_fix_refuses_out_of_range_coordinates_and_naive_times() -> None:
    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(latitude=91.0))
    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(longitude=-181.0))
    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(observed_at_utc=datetime(2026, 1, 2)))
    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(course_over_ground=400.0))
    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(fix_sequence=-1))


# spec: SCION-SOURCE-INGEST-R018
@pytest.mark.spec("SCION-SOURCE-INGEST-R018")
def test_a_geospatial_event_names_where_it_occurred() -> None:
    event = GeospatialEvent(
        event_kind="EarthquakeEvent",
        occurred_at_place_iri=_CORE + "Place",
        event_time_utc=_NOW,
        magnitude=5.4,
        estimate_kind="observed",
        source_ref="usgs:us7000abcd",
    )

    assert event.event_kind == "EarthquakeEvent"
    assert event.occurred_at_place_iri == _CORE + "Place"
    assert event.magnitude == 5.4
    assert event.estimate_kind == "observed"

    with pytest.raises(ValidationError):
        GeospatialEvent(
            event_kind="WildfireEvent",
            event_time_utc=_NOW,
            estimate_kind="observed",
        )


# spec: SCION-SOURCE-INGEST-R018
@pytest.mark.spec("SCION-SOURCE-INGEST-R018")
def test_an_asset_carries_at_most_one_mark_operator_and_base() -> None:
    asset = TrackedAsset(
        asset_kind="Aircraft",
        registered_mark="N123AB",
        operator_iri="https://example.org/org/aa",
        base_place_iri=_CORE + "Place",
    )

    assert asset.asset_kind == "Aircraft"
    assert asset.registered_mark == "N123AB"
    assert asset.operator_iri == "https://example.org/org/aa"
    assert asset.base_place_iri == _CORE + "Place"

    with pytest.raises(ValidationError):
        TrackedAsset(asset_kind="Vessel", imo_number="9123456")


# spec: SCION-SOURCE-INGEST-R018
@pytest.mark.spec("SCION-SOURCE-INGEST-R018")
def test_a_coverage_record_names_its_camera_and_method() -> None:
    coverage = CameraCoverage(
        camera_iri="https://example.org/cam/phoenix-042",
        estimate_kind="estimated",
        method="declared-pose-viewshed",
    )

    assert coverage.camera_iri == "https://example.org/cam/phoenix-042"
    assert coverage.estimate_kind == "estimated"
    assert coverage.method == "declared-pose-viewshed"

    with pytest.raises(ValidationError):
        CameraCoverage(camera_iri="", estimate_kind="estimated")


# spec: SCION-SOURCE-INGEST-R018
@pytest.mark.spec("SCION-SOURCE-INGEST-R018")
def test_hint_resolution_returns_the_geospatial_class_iris() -> None:
    assert resolve_ontology_class(_CORE + "Fix") == _CORE + "Fix"
    assert (
        resolve_ontology_class(_CORE + "EarthquakeEvent") == _CORE + "EarthquakeEvent"
    )
    assert len(GEOSPATIAL_CLASS_IRIS) == 20
    assert GEOSPATIAL_SCHEMA_VERSION == "scion-sdk.geospatial/1"


# spec: SCION-SOURCE-INGEST-R018.1
@pytest.mark.spec("SCION-SOURCE-INGEST-R018.1")
def test_estimate_kind_takes_exactly_the_three_kinds() -> None:
    # The public alias itself declares exactly the three kinds the records
    # accept and the shapes allow; nothing else is a valid estimate kind.
    assert get_args(EstimateKind) == ("observed", "estimated", "derived")
    for kind in ("observed", "estimated", "derived"):
        fix = GeospatialFix(**_fix_fields(estimate_kind=kind))
        assert fix.estimate_kind == kind

    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(estimate_kind="measured"))
    with pytest.raises(ValidationError):
        GeospatialFix(
            latitude=0.0,
            longitude=0.0,
            observed_at_utc=_NOW,
        )  # missing estimate kind: every record says how it was held


# spec: SCION-SOURCE-INGEST-R018.1
@pytest.mark.spec("SCION-SOURCE-INGEST-R018.1")
def test_no_record_carries_a_person_subject() -> None:
    with pytest.raises(ValidationError):
        GeospatialFix(**_fix_fields(person_id="person-1"))
    with pytest.raises(ValidationError):
        TrackedAsset(asset_kind="Vessel", operator_person_iri="https://x/person/1")
    with pytest.raises(ValidationError):
        GeospatialEvent(
            event_kind="CycloneAdvisoryEvent",
            occurred_at_place_iri=_CORE + "Place",
            event_time_utc=_NOW,
            estimate_kind="observed",
            subject_person_iri="https://x/person/1",
        )
    with pytest.raises(ValidationError):
        CameraCoverage(
            camera_iri="https://x/cam",
            estimate_kind="estimated",
            person_id="person-1",
        )


# spec: SCION-SOURCE-INGEST-R018.1
@pytest.mark.spec("SCION-SOURCE-INGEST-R018.1")
def test_a_hint_outside_the_family_vocabulary_refuses() -> None:
    with pytest.raises(ValueError):
        resolve_ontology_class(
            _CORE + "District"
        )  # the city space stays worldview-v1's
    with pytest.raises(ValueError):
        resolve_ontology_class(_CORE + "WeatherEvent")  # weather stays environment-v1's
    with pytest.raises(ValueError):
        resolve_ontology_class("Fix")  # a hint is a class IRI, never a bare name
    with pytest.raises(ValueError):
        resolve_ontology_class("")
