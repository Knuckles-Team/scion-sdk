# Contract — Geospatial live-feed family (SDK boundary)

Provider: scion-sdk `SCION-SOURCE-INGEST-R018` (the family) and
`SCION-SOURCE-INGEST-R018.1` (honesty and ethics).
Consumers: geospatial connector repos (`CONN-SEISMIC-EVENTS`,
`CONN-FLIGHT-SOURCES`, and the future maritime, orbital, fire, camera and
static-infra repos).
Binds: the medulla contract
`specs/geospatial-world-model/contracts/connector-geospatial-mapping.md`
(MEDULLA-GEOSPATIAL-R001 vocabulary, MEDULLA-GEOSPATIAL-R002 shapes) and
the ARBORA-FLEET-R008.2 live-feed ingestion hook.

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

## Refusals the boundary names

| Refusal | Where |
|---|---|
| Unknown estimate kind | record construction (`R018.1`) |
| Out-of-range coordinates or a naive time | record construction (`R018.1`) |
| Missing observed time, occurred-at place or camera | record construction (`R018.1`) |
| A person-shaped field on any record | record construction (`R018.1`) |
| An `ontology_class` hint outside the vocabulary | `resolve_ontology_class` (`R018`) |
| Re-declaring a domain class in the connector's own ontology | the connector gate (pipelines) |
| An estimated geometry served without `estimateKind` | medulla SHACL (`MEDULLA-GEOSPATIAL-R002`) |
