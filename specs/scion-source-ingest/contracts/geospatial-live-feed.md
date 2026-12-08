# Contract — Geospatial live-feed family (SDK boundary)

Provider: scion-sdk SCION-SOURCE-INGEST-R018
Provider: scion-sdk SCION-SOURCE-INGEST-R018.1
Consumer: medulla MEDULLA-GEOSPATIAL-R001
Consumer: medulla MEDULLA-GEOSPATIAL-R002

The family's consumers are the geospatial connector repos (`CONN-SEISMIC-EVENTS`,
`CONN-FLIGHT-SOURCES`, and the future maritime, orbital, fire, camera and
static-infra repos): each parses its vendor feed into the family's records
instead of hand-building graph facts. The contract binds the medulla contract
`specs/geospatial-world-model/contracts/connector-geospatial-mapping.md`
(MEDULLA-GEOSPATIAL-R001 vocabulary, MEDULLA-GEOSPATIAL-R002 shapes) and the
ARBORA-FLEET-R008.2 live-feed ingestion hook.

## What the family gives a connector

1. **Normalized records** (`scion_sdk.geospatial.records`): `GeospatialFix`,
   `TrackedAsset`, `GeospatialEvent`, `CameraCoverage` — frozen,
   extra-forbid, mirroring the geospatial-v1 shape cardinalities. A connector
   parses its vendor feed into these records; it never hand-builds the graph
   facts.
2. **Hint resolution** (`scion_sdk.geospatial.mappings`):
   `resolve_ontology_class` resolves a stream's `ontology_class` hint against
   the twenty geospatial-v1 classes and refuses every other hint, including
   the city space (worldview-v1) and the weather classes (environment-v1),
   which keep their single declaring modules.
3. **Lifecycle reuse**: bounded-extract pages, durable receipts, checkpoint
   advance on an accepted receipt, and drift quarantine are the existing
   R001/R002 machinery. The family adds no second cursor, store or scheduler.

## What a connector must do

- Declare each ingest stream's target class through its `ontology_class`
  hint, resolved at certification against the packaged core ontology.
- Keep licence terms and provenance on the evidence spine (`:sourceRef` /
  artifacts) as facts; a dataset whose terms refuse the deployment's use
  class refuses the stream, naming the terms.
- State `estimate_kind` on every record: a source measurement is
  `observed`, a coarse-estimate source `estimated` with the method named on
  its coverage record, a computed geometry `derived`.
- Keep people out of the query: no stream maps onto a person class and no
  record names a natural person as its subject.

## Wire shape

A connector parses one vendor feed into the family's frozen records and hands
them to the existing `SourceIngest` channel of R001/R002: a fix carries
exactly one WGS84 latitude and longitude and one timezone-aware
`observed_at_utc`; an event names the place it occurred at and carries at most
one magnitude; a tracked asset carries at most one registration mark, operator
and base; every record says `estimate_kind` — `observed`, `estimated` or
`derived`. A stream declares its target class through its `ontology_class`
hint and `resolve_ontology_class` returns one of the twenty geospatial-v1
class IRIs or refuses. Records forbid unknown fields, so a person-shaped field
refuses at construction. Bounded-extract pages, durable receipts, checkpoint
advance and drift quarantine stay the existing machinery; the family adds no
second cursor, store or scheduler.

## Refusal codes

Record construction refuses with pydantic's `ValidationError` — the range and
timezone constraints, the unknown-field rule and the `EstimateKind` literal
all refuse at construction. `resolve_ontology_class` refuses a hint outside
the twenty geospatial-v1 classes with a `ValueError` naming the hint. The
family declares no custom code registry; the graph-side enforcement is the
medulla SHACL of MEDULLA-GEOSPATIAL-R002.

| Refusal | Where |
|---|---|
| Unknown estimate kind | record construction (`R018.1`) |
| Out-of-range coordinates or a naive time | record construction (`R018.1`) |
| Missing observed time, occurred-at place or camera | record construction (`R018.1`) |
| A person-shaped field on any record | record construction (`R018.1`) |
| An `ontology_class` hint outside the vocabulary | `resolve_ontology_class` (`R018`) |
| Redeclaring a domain class in the connector's own ontology | the connector gate (pipelines) |
| An estimated geometry served without `estimateKind` | medulla SHACL (`MEDULLA-GEOSPATIAL-R002`) |

## Authoritative types

`GeospatialFix`, `TrackedAsset`, `GeospatialEvent`, `CameraCoverage` and the
`EstimateKind` literal in `scion_sdk/geospatial/records.py`;
`resolve_ontology_class` and `GEOSPATIAL_CLASS_IRIS` in
`scion_sdk/geospatial/mappings.py`; the shared frozen-record base in
`scion_sdk/utc_records.py`; the class and shape vocabulary in medulla's
`crates/medulla-core/ontology/geospatial-v1.ttl` (MEDULLA-GEOSPATIAL-R001 and
MEDULLA-GEOSPATIAL-R002).

## Test vectors

`tests/test_geospatial_records.py` is the module bound to both rows: the fix's
WGS84 position and observed time, the event's occurred-at place, the asset's
single mark, operator and base, the coverage record's camera and method, the
hint resolution over the twenty class IRIs, the three estimate kinds, the
person-free records and the out-of-vocabulary hint refusal (test-spec entries
SI-21 to SI-23).
