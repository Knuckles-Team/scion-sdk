# Seam: the engine's capability brief feeds the connector builder

Governing spec: [spec.md](../spec.md).
Provider: medulla MEDULLA-DECISION-ENGINE-R817.9
Consumer: scion-sdk SCION-CONNECTOR-BUILDER-R049

## Wire shape

`{schema_version: 1, connector?, system, operations: [{name, effect: "read" | "write", purpose}], record_classes: [], use_cases: [], gap_ids: []}`, at most 32 KiB and 20 operations. The field `connector` is present for `connector_extend` only.

## Refusal codes

`PROPOSAL_BRIEF_INVALID` for a document outside this shape. `BRIEF_INVALID` for a draft with an open mark.

## Authoritative types

medulla `CapabilityBrief` in `crates/medulla-decision-outcome-types/src/decision/evolution.rs`; the mirror is `scion_sdk/connector_builder/capability_brief_schema.json`.

## Test vectors

`tests/connector_builder/test_connector_builder_brief.py::test_a_gap_proposal_drafts_a_brief_with_open_marks_and_extends_an_existing_connector`.
