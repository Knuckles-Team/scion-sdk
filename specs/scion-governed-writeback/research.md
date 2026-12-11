# SCION-GOVERNED-WRITEBACK — Research

## Grounding

- Apply order: `scion_sdk/writeback/service.py:108` (`GovernedWriteBack.apply`) checks the prior effect before the wallet proof and the audit reservation. Rows SCION-GOVERNED-WRITEBACK-R001.2 and SCION-GOVERNED-WRITEBACK-R004.3.
- Proof gate: `scion_sdk/writeback/service.py:171` (`_require_wallet_proof`) raises `WalletProofRefusedError` with the closed reason. Row SCION-GOVERNED-WRITEBACK-R001.4.
- Envelope gate: `scion_sdk/writeback/wallet_gate.py:76` (`verify`) binds the plan digest, change set and tenant. Row SCION-GOVERNED-WRITEBACK-R001.2.
- Plan digest: `scion_sdk/writeback/wallet_intent.py:88` (`wallet_plan_digest`). Row SCION-GOVERNED-WRITEBACK-R001.1.
- Scope resolution: `scion_sdk/writeback/repository_transport.py:351` (`resolve_scope`). Row SCION-GOVERNED-WRITEBACK-R004.6.
- Repository transport: `scion_sdk/writeback/repository_transport.py:387` (`RepositoryEffectTransport`) with `prior_effect` at `:433` and `_readback` at `:664`. Rows SCION-GOVERNED-WRITEBACK-R004.8 to SCION-GOVERNED-WRITEBACK-R004.11.
- Refusal codes: `scion_sdk/writeback/repository_transport.py:119` to `:212` hold the repository effect codes. Rows SCION-GOVERNED-WRITEBACK-R004.4 to SCION-GOVERNED-WRITEBACK-R004.11.
- Release: `scion_sdk/writeback_sinks/release.py:80` (`fetch_release`) and the four release codes at `:30`. Row SCION-GOVERNED-WRITEBACK-R006.
- State machine: `scion_sdk/state_machine.py:166` (`next_state`) and `:42` (`StateTransitionRefused`). Rows SCION-GOVERNED-WRITEBACK-R007.1 and SCION-GOVERNED-WRITEBACK-R007.2.
- Governed guard: `scion_sdk/writeback_sinks/governed.py:269` (`execute_governed`) refuses before the external call. Row SCION-GOVERNED-WRITEBACK-R007.3.
- Store: none in the SDK; the durable ledger lives in the engine and `scion_sdk/writeback/memory.py:13` is the in-memory test double.


## Assumptions

- A-1: Wallet proof refusals are closed lowercase reasons on `WalletProofRefusedError`. Status: resolved-by-fact `scion_sdk/writeback/errors.py:60`. Decision: rows SCION-GOVERNED-WRITEBACK-R001.2 to SCION-GOVERNED-WRITEBACK-R001.5 say `Refuses: none.` and name the error in the Outcome.
- A-2: The repository effect codes are upper-snake class constants. Status: resolved-by-fact `scion_sdk/writeback/repository_transport.py:122`. Decision: rows SCION-GOVERNED-WRITEBACK-R004.4 to SCION-GOVERNED-WRITEBACK-R004.11 name them in Refuses.
- A-3: A lowercase or exception-name refusal is not a gate code. Status: decided D-1. Decision: such a row says `Refuses: none.`.
- A-4: The row text names OPERATION_UNAVAILABLE for row SCION-GOVERNED-WRITEBACK-R004.12 but the code does not raise it. Status: decided D-2. Decision: the row keeps the code as specified behaviour and the disagreement is reported.


## Gap sweep

- crud: SCION-GOVERNED-WRITEBACK-R002
- consumers: SCION-GOVERNED-WRITEBACK-R001.3
- config: SCION-GOVERNED-WRITEBACK-R004.6
- docs: n/a: the rows and the quickstart are the documentation
- observability: SCION-GOVERNED-WRITEBACK-R001.5
- security-privacy: SCION-GOVERNED-WRITEBACK-R001.5
- performance: SCION-GOVERNED-WRITEBACK-R004.17
- deploy: n/a: the write-back code ships in the SDK wheel
- non-goals: n/a: the SDK never grants authorization; the engine owns it


## Contradictions

- same-repo: C-1
- cross-repo-index: none found beyond the cited MEDULLA and ARBORA rows, which the index lists
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the engine owns authorization and the SDK owns the transports
- C-1: row SCION-GOVERNED-WRITEBACK-R004.12 names OPERATION_UNAVAILABLE but no file in `scion_sdk` raises it. Resolution: decided D-2.


## Alternatives

- A client-supplied verification flag for wallet proof. Rejected: row SCION-GOVERNED-WRITEBACK-R001.4 forbids it.
- An unconditional provider write as a fallback. Rejected: row SCION-GOVERNED-WRITEBACK-R004.8 requires a conditional commit with no force path.


## Decisions

- D-1: A row whose refusals are lowercase reasons or typed exceptions says `Refuses: none.` and names the error in its Outcome.
- D-2: Row SCION-GOVERNED-WRITEBACK-R004.12 keeps OPERATION_UNAVAILABLE as specified behaviour until the connector composition lands.
- D-3: The failure-mode matrix was rewritten row by row from the code (2026-12-10); each cell names what the cited function does.
- D-4: Grounding and row cites are verified line by line against the source during review; a cite that lands on a blank or wrong line is corrected in place without changing the row text.


## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- All 36 requirement rows passed a full cite sweep: every file:line cite resolves to the cited symbol in the source, and every upper-snake Refuses code appears in the source or the tests.
- R-1: row SCION-GOVERNED-WRITEBACK-R007 named a root test `tests/test_state_machine_descriptor.py::test_guard_refuses_illegal_transition_before_the_api_call` that exists nowhere in `tests/`. The rollup behaviour (the governed writeback refuses an illegal transition before the external API call) is proven by `tests/test_state_machine_writeback.py::test_illegal_transition_and_stale_record_refuse_with_zero_api_calls`, so the requirements row and the test-spec row both cite it now. Closed by: SCION-GOVERNED-WRITEBACK-R007.
- R-2: the grounding cite for the four release codes said `scion_sdk/writeback_sinks/release.py:29`, a blank line; the codes are at `:30` to `:33`. Fixed. Closed by: decided D-4.
- Spot-checked rows against the code: R001 (`propose_writeback` defaults `NO_WRITE` at consumers.py:48–51), R001.1 (the four intent models and `wallet_plan_digest` at wallet_intent.py:38–88), R001.2 (`GovernedWriteBack.apply` checks `prior_effect` at service.py:115 before `_require_wallet_proof` at :130), R001.3 (`ops["wallet_envelope"]` and `requires_wallet_proof` in governed.py:132–135, `prepare_wallet_operation` and `WalletPreparationMismatch` in wallet_prepare.py), R001.4 (`WalletProofRefusedError` at errors.py:60; `replay_conflict` mapping at service.py:122, `verification_unavailable` at :180), R001.5 (`proof_evidence` at wallet_gate.py:23, the evidence file at governed.py:196), R004.4 to R004.11 (`RepositoryEffectTransport` at repository_transport.py:387, `resolve_scope` at :351, `ConditionalCommit` and the port at repository_provider.py:89–171, `_durable_attempt` at repository_transport.py:731), R006 (`ReleasedChangeSet`, `fetch_release`, `release_audit` and `run_released_writeback`), R007.1 to R007.5 (the descriptor models, `next_state`, the renderer and the governed guard at governed.py:216–269). The plan.md cross-repo cites into arbora resolve against arbora origin/main. No other finding.
