# Seam: governed action proof and port

Provider: medulla MEDULLA-ORCH-VOCAB-R821
Provider: medulla MEDULLA-ORCH-VOCAB-R821.2
Provider: medulla MEDULLA-ORCH-VOCAB-R821.3
Provider: medulla MEDULLA-ORCH-VOCAB-R821.4
Provider: medulla MEDULLA-ORCH-VOCAB-R821.6
Provider: arbora ARBORA-OPS-R997
Provider: arbora ARBORA-OPS-R997.4
Provider: arbora ARBORA-OPS-R997.5
Provider: medulla MEDULLA-UNIFIED-DATA-PLANE-R766.1
Provider: arbora ARBORA-OPS-R997.6
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R948
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R948.1
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R948.2
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R948.3

## Wire shape

The proof is the JSON text of `{action_id, tool, digest, caller, expiry}`. The digest is the sha256 of the canonical JSON of the tool name and the call's arguments without `approval_ref`, `confirm` and `dry_run`. The host's port answers three calls: `verify(proof)` returns the approving principal or nothing, `spend(proof)` returns true once, and `finish(proof, outcome)` reports `ok` or `error`. The state a port reports is one of the ten states of the medulla contract `specs/orchestration-vocabulary/contracts/governed-actions.md`. The manifest fields are `governed_kinds` (declarations of `MEDULLA-ORCH-VOCAB-R821.3`) and `work_kinds` (wire strings).

## Refusal codes

`APPROVAL_REQUIRED`, `APPROVAL_UNBOUND`, `APPROVAL_VERIFIER_UNCONFIGURED`, `APPROVAL_CALLER_ANONYMOUS`, `APPROVAL_GATE_REQUIRED`, `GOVERNED_EXPIRED`, `GOVERNED_ALREADY_SPENT`, `GOVERNED_SELF_APPROVAL`, `GOVERNED_KIND_INVALID`, `GOVERNED_DIGEST_MISMATCH`, `TRANSITION_REFUSED`, `EFFECT_ACTION_UNKNOWN`. Map from the codes this change replaces: `approval_expired` to `GOVERNED_EXPIRED`; `approval_spent` to `GOVERNED_ALREADY_SPENT`; `approval_self_approved` to `GOVERNED_SELF_APPROVAL`; `approval_transition_refused` to `TRANSITION_REFUSED`.

## Authoritative types

`ApprovalProof`, `ApprovalVerifier` and `GovernedState` in `scion_sdk/mcp/approval.py`, and `GovernedKindDecl` in `scion_sdk/manifest/governed_kinds.py` (planned).

## Test vectors

The medulla file `conformance/governed-action-machine.json` (planned) pins the states a port may answer. The served tests of `SCION-CONNECTOR-CONTROL-R948.1`.
