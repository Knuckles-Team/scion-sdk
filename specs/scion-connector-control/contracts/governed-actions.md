# Seam: governed actions

Provider: medulla MEDULLA-ORCH-VOCAB-R821.2
Provider: medulla MEDULLA-ORCH-VOCAB-R821.3
Provider: medulla MEDULLA-ORCH-VOCAB-R821.4
Provider: medulla MEDULLA-ORCH-VOCAB-R821.6
Provider: medulla MEDULLA-ORCH-VOCAB-R821.13
Provider: medulla MEDULLA-IDENTITY-R773
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R955
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R956
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R957
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R958
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R958.1

## Wire shape

The SDK sends two engine methods: `GovernedActionPropose{tenant, kind, params, idempotency_key}` and `GovernedActionRead{tenant, read}` with `Action`. Every answer carries `action_id`, `kind`, `state`, `bound_digest`, `approvals`, `expires_at`, `revision` and the audit events in sequence order. The SDK never sends `GovernedActionTransition`: arbora sends `approve`, `begin`, `finish_ok` and `finish_err`. The SDK declares three kinds in its pack manifest, all with the owner `arbora`: `connector.effect` (`R955`), `connector.destructive` (`R956`) and `connector.payment` (`R957`).

A connector learns of an approval only from a signed proof that its gate redeems (`SCION-CONNECTOR-CONTROL-R944`). The proof names the action id as its approval id. A tool result carries the outcome of the effect in `_meta["arbora/effect_outcome"]` as `{action_id, outcome, result_ref, reason}`, with `outcome` `ok` or `err`. An unknown result is the refusal `GOVERNED_OUTCOME_UNCERTAIN`, and the action then ends as `executor_lost`.

## Refusal codes

Passed through unchanged from the engine: `GOVERNED_KIND_UNKNOWN`, `GOVERNED_PARAMS_INVALID`, `GOVERNED_ACTION_NOT_FOUND`, `TENANT_SCOPE_REQUIRED`, `INVALID_ARGUMENT`. SDK side: `GOVERNED_OUTCOME_UNCERTAIN`, `GOVERNED_CLIENT_UNSUPPORTED` and the codes of the approval gate.

## Authoritative types

The record, the kind declaration and the machine are the engine's (`MEDULLA-ORCH-VOCAB-R821.2` to `R821.4`). The SDK models are `GovernedActionRecord`, `GovernedApproval` and `GovernedAuditEvent` in `scion_sdk/governed/client.py`. The SDK holds no copy of the machine.

## Test vectors

`tests/governed/test_client.py::test_a_proposal_and_a_read_answer_the_engine_record` and `tests/governed/test_destructive_kind.py::test_a_confirmation_without_a_proof_calls_nothing`.
