"""Normalized geospatial live-feed record shapes.

``SCION-SOURCE-INGEST-R018`` calls for adapters that ingest the real-world
motion and event streams geospatial connectors serve — transponder and AIS
fixes, satellite element sets, seismic reports, thermal wildfire alerts,
storm advisories, launch reports and public camera catalogs — normalized to
the medulla geospatial-v1 vocabulary
(``crates/medulla-core/ontology/geospatial-v1.ttl``,
MEDULLA-GEOSPATIAL-R001). ``GeospatialFix``, ``TrackedAsset``,
``GeospatialEvent`` and ``CameraCoverage`` mirror that module's shape
cardinalities (``geospatial-v1.shapes.ttl``, MEDULLA-GEOSPATIAL-R002) at
the SDK boundary: exactly one WGS84 latitude and longitude and one
timezone-aware observed time on a fix, at most one magnitude on an event,
at most one registration mark, operator and base on an asset, and an
``estimate_kind`` that takes exactly the three declared kinds on every
record (``SCION-SOURCE-INGEST-R018.1``).

Parsing one vendor's specific feed shape belongs to that connector's own
repository, not here (the event-feed boundary); the family gives connectors
the normalized records, the ``ontology_class`` hint resolver
(:mod:`scion_sdk.geospatial.mappings`) and the reuse of the existing
bounded-extract lifecycle and durable receipts. Graph-side shape validation,
the served ingestion wiring and the live connector adapters are follow-up
slices, as in the taxonomy family.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import Field, model_validator

from scion_sdk.utc_records import _FrozenRecord

__all__ = [
    "GEOSPATIAL_SCHEMA_VERSION",
    "CameraCoverage",
    "EstimateKind",
    "GeospatialEvent",
    "GeospatialFix",
    "TrackedAsset",
]

#: Version of the SDK-side normalized geospatial record shapes.
GEOSPATIAL_SCHEMA_VERSION = "scion-sdk.geospatial/1"

#: The three kinds the geospatial ``estimateKind`` flag takes
#: (``SCION-SOURCE-INGEST-R018.1``): a source measurement, a coarse-estimate
#: source or derived geometry, or a fact computed from other stored facts.
EstimateKind = Literal["observed", "estimated", "derived"]

#: The asset classes of the geospatial vocabulary a tracked platform maps to.
AssetKind = Literal["Aircraft", "Vessel", "SpaceObject", "GroundStation"]

#: The event classes of the geospatial vocabulary a report maps to.
EventKind = Literal[
    "EarthquakeEvent", "WildfireEvent", "SpaceLaunchEvent", "CycloneAdvisoryEvent"
]


def _require_utc(value: datetime, name: str) -> datetime:
    if value.tzinfo is None:
        raise ValueError(f"{name} must be timezone-aware UTC")
    return value


class GeospatialFix(_FrozenRecord):
    """One observed position of one asset at one time from one source.

    Mirrors ``FixShape``: exactly one WGS84 latitude and longitude, the
    ``observed_at_utc`` time the source reports, and at most one sequence
    place, course and speed. ``estimate_kind`` says how the fact was held;
    a dead-reckoned gap is stored as ``estimated``, never as ``observed``.
    """

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    observed_at_utc: datetime
    altitude_metres: float | None = None
    course_over_ground: float | None = Field(default=None, ge=0.0, le=360.0)
    speed_over_ground: float | None = Field(default=None, ge=0.0)
    fix_sequence: int | None = Field(default=None, ge=0)
    estimate_kind: EstimateKind
    source_ref: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _observed_at_is_utc(self) -> Self:
        _require_utc(self.observed_at_utc, "observed_at_utc")
        return self


class TrackedAsset(_FrozenRecord):
    """A tracked platform: aircraft, vessel, space object or ground station.

    Mirrors ``AssetMarkShape``: at most one registration mark per source, at
    most one operator and one base place. The operator is an organization
    IRI — never a natural person (the ethics boundary of MEDULLA-GEOSPATIAL-
    R001); records forbid unknown fields, so no person-shaped field exists.
    """

    asset_kind: AssetKind
    registered_mark: str | None = Field(default=None, min_length=1)
    operator_iri: str | None = Field(default=None, min_length=1)
    base_place_iri: str | None = Field(default=None, min_length=1)


class GeospatialEvent(_FrozenRecord):
    """A seismic, wildfire, launch or storm-advisory report.

    Mirrors ``GeospatialEventShape``: the place the event occurred at and at
    most one magnitude in the scale its source names. The storm system
    itself belongs to environment-v1; this record is the advisory.
    """

    event_kind: EventKind
    occurred_at_place_iri: str = Field(min_length=1)
    event_time_utc: datetime
    magnitude: float | None = None
    estimate_kind: EstimateKind
    source_ref: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _event_time_is_utc(self) -> Self:
        _require_utc(self.event_time_utc, "event_time_utc")
        return self


class CameraCoverage(_FrozenRecord):
    """A public camera's estimated reach.

    Mirrors ``CoverageVolumeShape``: the camera whose reach it estimates and
    its ``estimate_kind`` — a coarse-estimate geometry is ``estimated`` with
    the method named, never ``observed``.
    """

    camera_iri: str = Field(min_length=1)
    estimate_kind: EstimateKind
    method: str | None = Field(default=None, min_length=1)
