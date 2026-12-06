"""``ontology_class`` hint resolution for the geospatial live-feed family.

``SCION-SOURCE-INGEST-R018`` follows the world-reference pattern: a
connector declares each ingest stream's target class through an
``ontology_class`` hint, resolved at certification against the packaged core
ontology. This resolver is the family's slice of that contract: it resolves
hints against the twenty geospatial-v1 classes
(``crates/medulla-core/ontology/geospatial-v1.ttl``,
MEDULLA-GEOSPATIAL-R001) and refuses every other hint — including the city
space of worldview-v1 and the weather classes of environment-v1, which keep
their single declaring modules. The runtime resolution against the installed
medulla ontology is the certification-time follow-up slice, as in the
taxonomy family.
"""

from __future__ import annotations

__all__ = ["GEOSPATIAL_CLASS_IRIS", "resolve_ontology_class"]

_CORE = "https://knuckles-team.github.io/ontology/core#"

#: The twenty classes geospatial-v1.ttl declares: assets of movement and
#: observation, places of movement, the WGS84 motion record and the
#: geospatial events. A stream maps onto one of these and nothing else.
GEOSPATIAL_CLASS_IRIS: frozenset[str] = frozenset(
    _CORE + name
    for name in (
        "Aircraft",
        "Vessel",
        "SpaceObject",
        "GroundStation",
        "Camera",
        "Datacenter",
        "Dam",
        "SubmarineCable",
        "Airport",
        "Corridor",
        "Airspace",
        "Fix",
        "Track",
        "Prediction",
        "ForecastCone",
        "CoverageVolume",
        "EarthquakeEvent",
        "WildfireEvent",
        "SpaceLaunchEvent",
        "CycloneAdvisoryEvent",
    )
)


def resolve_ontology_class(hint: str) -> str:
    """Return the geospatial class IRI a stream hint resolves to.

    Refuses a hint that is not one of the twenty geospatial-v1 classes,
    naming the hint: a stream may never map onto the city space, the
    weather classes, or a class no module declares.
    """
    if hint not in GEOSPATIAL_CLASS_IRIS:
        raise ValueError(
            f"ontology_class hint {hint!r} is not a geospatial-v1 class; "
            "the family maps onto its twenty classes only"
        )
    return hint
