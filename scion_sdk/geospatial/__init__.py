"""The geospatial live-feed family: normalized records and hint resolution.

``SCION-SOURCE-INGEST-R018`` extends the SourceAdapter contract for the
real-world motion and event streams geospatial connectors ingest, normalized
to the medulla geospatial-v1 vocabulary; ``SCION-SOURCE-INGEST-R018.1``
holds the family's honesty and ethics rules at the SDK boundary. Vendor
feed parsing belongs to each connector's own repository.
"""

from scion_sdk.geospatial.mappings import (
    GEOSPATIAL_CLASS_IRIS,
    resolve_ontology_class,
)
from scion_sdk.geospatial.records import (
    GEOSPATIAL_SCHEMA_VERSION,
    CameraCoverage,
    GeospatialEvent,
    GeospatialFix,
    TrackedAsset,
)

__all__ = [
    "GEOSPATIAL_CLASS_IRIS",
    "GEOSPATIAL_SCHEMA_VERSION",
    "CameraCoverage",
    "GeospatialEvent",
    "GeospatialFix",
    "TrackedAsset",
    "resolve_ontology_class",
]
