# SCION-COMPUTER-USE — Research

## Grounding

- The kept action port is `scion_sdk/ports/native_desktop.py`: `DesktopGrant`, `NativeDesktopProvider` and `GuardedDesktop` (row SCION-CONNECTOR-CONTROL-R060).
- The second port is `scion_sdk/desktop.py` (row SCION-CONNECTOR-CONTROL-R909). Only `tests/test_desktop_port.py` imports it.
- The one destructive guard is `guard_destructive` (`scion_sdk/mcp/destructive.py:77`). Its operator setting lets a call proceed with no live answer.
- The shape of an explicit machine is `transition` (`scion_sdk/mcp/approval.py:110`).

## Assumptions

- A-1: Two or more connectors will serve a screen. Status: resolved-by-fact `scion_sdk/ports/native_desktop.py:1`. Decision: a sandbox provider exists, a host provider and a remote provider are specified, so the contract is shared.
- A-2: A prompt that waits longer than 60 seconds has no person in front of it. Status: decided D-2. Decision: consent expires after 60 seconds.
- A-3: Takeover within 100 ms feels immediate. Status: decided D-3. Decision: the caps are 100 ms for takeover and 250 ms for stop.

## Decisions

- D-1: Consent and approval are two conditions. Approval says that the operator allows the call. Consent says that the person at the screen allows the session.
- D-2: Consent never defaults to granted, and a timeout is a refusal.
- D-3: The person's input always wins, and only the person returns control.
- D-4: A session holds at most 64 state ids, because an agent acts on the newest observations only.

## Gap sweep

- crud: SCION-COMPUTER-USE-R001.1, SCION-COMPUTER-USE-R001.2 (a session is created, moved and ended; nothing is stored).
- consumers: SCION-COMPUTER-USE-R001.5 (each provider runs the suite).
- config: n/a: the contract adds no setting, so no setting can weaken consent.
- docs: SCION-COMPUTER-USE-R001.1 (the module text states the contract).
- observability: SCION-COMPUTER-USE-R001.5 (the suite proves that logs and audit events hold no screen content).
- security-privacy: SCION-COMPUTER-USE-R001.2, SCION-COMPUTER-USE-R001.3, SCION-COMPUTER-USE-R001.4.
- performance: SCION-COMPUTER-USE-R001.5 (takeover and stop caps).
- deploy: n/a: the SDK ships as one package.
- non-goals: n/a: the screen, the prompt window and the approval decision belong to their owners.

## Contradictions

- same-repo: C-1: `SCION-CONNECTOR-CONTROL-R909` and `SCION-CONNECTOR-CONTROL-R060` define two ports for one capability. Resolution: SCION-COMPUTER-USE-R001.6.
- cross-repo-index: none found with the row index of 2026-12-21.
- constitution: none found.
- ecosystem-boundaries: none found; the SDK owns shared connector contracts.

## Alternatives

- Keep the contract in one connector. Rejected: a second provider would copy it, and a connector depends on the SDK only.
- Extend `DesktopGrant` with consent. Rejected: a background sandbox action has no person and no session.
- Let the operator setting stand in for consent. Rejected: the operator is not the person at the screen.

## Review

- Author: spec writer group hosts.
- Reviewer: independent review lane (spec-red-team), review before merge.
- R-1: The first draft let a new request inherit an earlier consent. Closed by: SCION-COMPUTER-USE-R001.3.
