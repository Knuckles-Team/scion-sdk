# Contract — the incident source a connector declares

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R075.8
Consumer: arbora ARBORA-OPS-R977

## Wire shape

- A source whose schema mapping has ontology class `Incident` serves `preset.incident = { severity_map: { <source urgency>: "low" | "medium" | "high" }, resolved_states: [<source state>] }` in `connector://resources`.
- The record fields the mapping targets at the core properties `affectsConfigurationItem`, `incidentState` and `priority` are the incident subject, state and urgency; the source `id_field` is the incident id.

## Refusal codes

- `ValueError` at declaration time: a `severity_map` value outside `low`, `medium` and `high`, an empty `severity_map`, or `incident` on a source whose class is not `Incident`.

## Authoritative types

The incident mapping model in `scion_sdk/ingest/live_declaration.py` and `IngestSourceSpec` in `scion_sdk/manifest/sources.py`.

## Test vectors

`tests/test_single_declaration.py` in scion-sdk and `tests/api/test_incidents_ops.py` in arbora.
