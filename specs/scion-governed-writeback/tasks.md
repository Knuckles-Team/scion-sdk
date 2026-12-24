# SCION-GOVERNED-WRITEBACK — Implementation tasks

Governing spec: [spec.md](spec.md). Design: [plan.md](plan.md). Rows: [requirements.md](requirements.md).

Each task line reads `- [ ] T001 [P] [US1] <ID>-R012.4 description`. The task number and the row ID are required.
`[P]` marks a task that may run in parallel. `[US1]` names the user story. Tasks are ordered producer first.

- [ ] T001 [US1] SCION-GOVERNED-WRITEBACK-R001.1 Model.
- [x] T002 [US1] SCION-GOVERNED-WRITEBACK-R001.2 Behavior.
- [ ] T003 [US1] SCION-GOVERNED-WRITEBACK-R001.3 Wiring.
- [x] T004 [US1] SCION-GOVERNED-WRITEBACK-R001.4 Refusal.
- [x] T005 [US1] SCION-GOVERNED-WRITEBACK-R001.5 Evidence.
- [ ] T006 [US1] SCION-GOVERNED-WRITEBACK-R001.6 Hot-path proof.
- [x] T007 [US1] SCION-GOVERNED-WRITEBACK-R002 Source-side WriteBackPort composes a durable graph write-back adapter.
- [x] T008 [US1] SCION-GOVERNED-WRITEBACK-R003 Full write-back requires an authorization resolver and restart recovery.
- [ ] T009 [US1] SCION-GOVERNED-WRITEBACK-R004.1 Generic approval residual.
- [ ] T010 [US1] SCION-GOVERNED-WRITEBACK-R004.2 Generic deterministic replay residual.
- [ ] T011 [US1] SCION-GOVERNED-WRITEBACK-R004.3 Generic audit reservation residual.
- [ ] T012 [US1] SCION-GOVERNED-WRITEBACK-R004.4 Business-rule API residual.
- [ ] T013 [US1] SCION-GOVERNED-WRITEBACK-R004.5 Typed repository effect request.
- [ ] T014 [US1] SCION-GOVERNED-WRITEBACK-R004.6 Repository path and scope resolution.
- [ ] T015 [US1] SCION-GOVERNED-WRITEBACK-R004.7 Approval binds the complete source effect.
- [ ] T016 [US1] SCION-GOVERNED-WRITEBACK-R004.8 Conditional provider mutation.
- [ ] T017 [US1] SCION-GOVERNED-WRITEBACK-R004.9 Actual immutable effect receipt.
- [ ] T018 [US1] SCION-GOVERNED-WRITEBACK-R004.10 Independent revision readback.
- [ ] T019 [US1] SCION-GOVERNED-WRITEBACK-R004.11 Repository restart reconciliation.
- [ ] T020 [US1] SCION-GOVERNED-WRITEBACK-R004.12 Served repository producer composition.
- [x] T021 [US1] SCION-GOVERNED-WRITEBACK-R004.13 Reject invalid audit reservation identifiers.
- [x] T022 [US1] SCION-GOVERNED-WRITEBACK-R004.14 Uncertain reconciliation cannot authorize retry.
- [x] T023 [US1] SCION-GOVERNED-WRITEBACK-R004.15 Exact dry-run display.
- [x] T024 [US1] SCION-GOVERNED-WRITEBACK-R004.16 Recheck the approved change before apply.
- [x] T025 [US1] SCION-GOVERNED-WRITEBACK-R004.17 Refuse overlapping effects in one connector.
- [x] T029 [US1] SCION-GOVERNED-WRITEBACK-R004.18 Durable dry-run receipts are preview evidence.
- [x] T026 [US1] SCION-GOVERNED-WRITEBACK-R005 Write-back implementation passes its full durable test suite together.
- [ ] T027 [US1] SCION-GOVERNED-WRITEBACK-R006 Execute a released governed change set.
- [ ] T028 [US1] SCION-GOVERNED-WRITEBACK-R007 State machine descriptor and governed writeback guard (rollup).
- [x] T029 [US1] SCION-GOVERNED-WRITEBACK-R007.1 Model: the descriptor contract.
- [x] T030 [US1] SCION-GOVERNED-WRITEBACK-R007.2 Behavior: one transition function decides legality.
- [ ] T031 [US1] SCION-GOVERNED-WRITEBACK-R007.3 Refusal and wiring: the governed writeback refuses before the call.
- [x] T032 [US1] SCION-GOVERNED-WRITEBACK-R007.4 Ontology: the generator emits descriptor classes that extend the core.
- [ ] T033 [US1] SCION-GOVERNED-WRITEBACK-R007.5 Hot-path proof: a fixture connector blocks an illegal external transition.
- [ ] T036 [US1] SCION-GOVERNED-WRITEBACK-R007.6 Require the machine and the read state from the connector (0.19.0).
- [ ] T034 [US1] SCION-GOVERNED-WRITEBACK-R008.1 model the subsystem in the planned model file, prove `wb/exactly_once_write_back` under the pinned toolchain, and wire the bound test. Bound test: `tests/formal/test_writeback_exactly_once.py::test_one_effect_per_approval` (planned).
- [ ] T035 [US1] SCION-GOVERNED-WRITEBACK-R009 The actuator port applies an approved robot action sequence once.
  - Files: new: `scion_sdk/writeback/actuation.py`, `scion_sdk/writeback/__init__.py`, `scion_sdk/ports/writeback_ledger.py`, `scion_sdk/writeback/inflight.py`, new: `tests/test_actuation_port.py`.
  - Types: in `scion_sdk/writeback/actuation.py`. `class ActuationRequest(BaseModel)` frozen, `extra=forbid`: `proposal_id: str`, `action_digest: str` (64 lowercase hex), `actions_blob_ref: str`, `envelope: Mapping[str, object]` (per-axis bounds, maximum rate, workspace limits, maximum duration), `approval_identity: str`, `decision_digest: str`. `class ActuationReceipt(BaseModel)` frozen: `proposal_id: str`, `action_digest: str`, `approval_identity: str`, `decision_digest: str`, `effect_status: Literal['applied', 'partial', 'refused', 'uncertain', 'aborted']`, `interval_applied: tuple[int, int] | None` (start and end in nanoseconds), `observed_steps_ref: str | None`, `envelope_breaches: tuple[str, ...]`. `class ActuatorPort(Protocol)`: `async def apply(self, request: ActuationRequest) -> ActuationReceipt`. `class ActuationPortUnavailable(RefusalError)` reason `ACTUATION_PORT_UNAVAILABLE`; `class ActuationOutcomeUncertain(RefusalError)` reason `ACTUATION_OUTCOME_UNCERTAIN`. `class ActuationLedger`: `record(key: tuple[str, str], receipt: ActuationReceipt) -> None`, `lookup(key: tuple[str, str]) -> ActuationReceipt | None`.
  - Wire: the proposal handed to the door and the receipt returned by the door are the records of the engine contract `contracts/governed-robot-actuation.md` (proposal id, action digest, envelope, receipt fields as listed in Types). The port is a Python Protocol and adds no network method. Wire change: no.
  - Refusal triggers: ACTUATION_PORT_UNAVAILABLE: the robot transport is not connected or refuses the connection before any command is sent (declared in `scion_sdk/writeback/actuation.py`); ACTUATION_OUTCOME_UNCERTAIN: the transport times out or breaks after a command was sent and the effect cannot be proven, in which case the ledger records an `uncertain` receipt and further automatic applies for the key refuse (declared in `scion_sdk/writeback/actuation.py`).
  - Machine: n/a: the proposal machine belongs to the engine (`MEDULLA-ROBOTICS-MODALITIES-R022`); the port holds one record per key and defines no states.
  - Storage: the receipt is stored through the existing `WriteBackLedger` under the key `actuation:<proposal_id>:<action_digest>`; no new store. Migration: none, a new key prefix.
  - Flags: n/a: the port is part of the base package; no feature flag.
  - Semantics: Concurrency: two calls with one key resolve at the ledger's claim (`scion_sdk/writeback/inflight.py`), the second waits for the first receipt and drives the robot zero times. Idempotency: the key is `(proposal_id, action_digest)` and a repeat returns the stored receipt. Durability: the receipt is written to the ledger before the call returns, and an `uncertain` receipt survives a restart and blocks automatic retry.
  - Limits: at most 4096 steps and 64 axes per sequence (the engine's proposal bounds); `actions_blob_ref` at most 512 bytes; the transport call deadline is the envelope's maximum duration plus 1000 ms.
  - Observability: log line `actuation.apply` with `proposal_id`, `effect_status` and `elapsed_ms` (no tensors); counter `scion_actuation_total{effect_status}`.
  - Security: the port acts only for the tenant of the verified request and the ledger key carries it; the door's delivery identity is the verified tenant's service principal; the port holds no approval rule and never approves.
  - Out of scope: approval, the envelope check, the simulation and the emergency stop (the door, `ARBORA-OPS-R942`), recording the proposal (`MEDULLA-ROBOTICS-MODALITIES-R022`) and the robot vendor transport.
  - Accept: `uv run --frozen python -m pytest -q tests/test_actuation_port.py`.
  - Docs: `specs/scion-governed-writeback/plan.md` (actuation section and the seam line).
