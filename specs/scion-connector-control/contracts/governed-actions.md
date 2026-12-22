# Seam: governed actions

Provider: medulla MEDULLA-ORCH-VOCAB-R821.2
Provider: medulla MEDULLA-ORCH-VOCAB-R821.3
Provider: medulla MEDULLA-ORCH-VOCAB-R821.4
Provider: medulla MEDULLA-ORCH-VOCAB-R821.5
Provider: medulla MEDULLA-ORCH-VOCAB-R821.6
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R955
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R956
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R957
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R958
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R958.1

## Wire shape

The engine serves three methods: `GovernedActionPropose{tenant, kind, params, idempotency_key}`, `GovernedActionTransition{tenant, action_id, event, evidence}` with the events `preview`, `approve`, `deny`, `withdraw`, `expire`, `begin`, `finish_ok`, `finish_err` and `revoke`, and `GovernedActionRead{tenant, read}` with `Action`, `List`, `Kind` or `MachineTable`. Every answer carries `action_id`, `kind`, `state`, `bound_digest`, `approvals`, `expires_at`, `revision` and the audit events in sequence order. `MachineTable` answers 10 states, 9 events, 14 edges (`G01` to `G14`) and 10 guard names; the SDK builds its mirror from it at connect (`SCION-CONNECTOR-CONTROL-R958.1`). The SDK declares three kinds in its pack manifest: `connector.effect` (`R955`), `connector.destructive` (`R956`) and `connector.payment` (`R957`), and runs an effect only through the executor (`R958`) after `begin` answers `Executing`.

## Refusal codes

Passed through unchanged from the engine: `TRANSITION_REFUSED`, `GOVERNED_KIND_UNKNOWN`, `GOVERNED_PARAMS_INVALID`, `GOVERNED_ACTION_NOT_FOUND`, `GOVERNED_DIGEST_MISMATCH`, `GOVERNED_ALREADY_SPENT`, `GOVERNED_EXPIRED`, `GOVERNED_EXECUTOR_NOT_PROCESS`, `TENANT_SCOPE_REQUIRED`, `INVALID_ARGUMENT`. SDK side: `GOVERNED_OUTCOME_UNCERTAIN`, `GOVERNED_MIRROR_STALE`, `GOVERNED_CLIENT_UNSUPPORTED`.

## Authoritative types

The record, the kind declaration and the machine are the engine's (`MEDULLA-ORCH-VOCAB-R821.2` to `R821.4`). The SDK models are `GovernedActionRecord`, `GovernedApproval` and `GovernedAuditEvent` in `scion_sdk/governed/client.py`.

## Test vectors

The engine's table vector file `governed-action-machine.json` (every legal edge and every illegal pair) is read by `tests/governed/test_client.py::test_the_mirror_matches_the_engine_table_and_every_vector`; the SDK commits no copy.
