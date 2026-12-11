# SCION-OBSERVABILITY-FEEDS — Research

## Grounding

- Extraction: `scion_sdk/adapters/event_feed.py:137` (`extract`) stages one page and its identity candidate. Rows SCION-OBSERVABILITY-FEEDS-R001.1 and SCION-OBSERVABILITY-FEEDS-R001.6.
- Page acceptance: `scion_sdk/adapters/event_feed.py:232` (`finish_page`) commits staged identities only for an accepted page. Row SCION-OBSERVABILITY-FEEDS-R001.2.
- Replay digest: `scion_sdk/adapters/event_feed.py:191` (`_checkpoint_page`) suppresses an exact replayed page. Row SCION-OBSERVABILITY-FEEDS-R001.6.
- Serialization: `scion_sdk/adapters/event_pending.py:18` (`begin`) refuses a second unfinished page.
- Identity bounds: `scion_sdk/adapters/event_identity.py:114` (`_require_capacity`) refuses a new identity past the limits. Row SCION-OBSERVABILITY-FEEDS-R001.8.
- Conflict rule: `scion_sdk/adapters/event_identity.py:74` (`classify`) raises on a changed digest for a known id.
- Tenant binding: `scion_sdk/adapters/event_feed_records.py:76` (`_check_expected_tenant`). Row SCION-OBSERVABILITY-FEEDS-R001.7.
- Feed status: `scion_sdk/adapters/event_feed_records.py:93` (`_check_feed_status`) raises the backpressure and retention errors.
- Entry points: `pyproject.toml:249` declares `rum`, `security_audit` and `ci_cd`. Row SCION-OBSERVABILITY-FEEDS-R001.5.
- Activation: `scion_sdk/discovery.py:146` (`load_extension`) refuses an identity the policy does not certify. Row SCION-OBSERVABILITY-FEEDS-R001.4.
- Host profile feed: `tests/test_host_profile_feed.py:136`. Row SCION-OBSERVABILITY-FEEDS-R002.
- Store: none; `scion_sdk/adapters/event_identity.py:50` keeps the identity index in memory and the checkpoint belongs to the runner.


## Assumptions

- A-1: Event feed failures are typed exceptions, not coded refusals. Status: resolved-by-fact `scion_sdk/adapters/event_errors.py:33`. Decision: the rows name the exception in the Outcome and say `Refuses: none.`.
- A-2: The identity index is not persisted. Status: resolved-by-fact `scion_sdk/adapters/event_identity.py:50`. Decision: restart safety comes from the checkpoint and the sink receipt, as row SCION-OBSERVABILITY-FEEDS-R001.3 states.
- A-3: One-word or exception-name refusals are not gate codes. Status: decided D-1. Decision: a Refuses clause needs an upper-snake code with an underscore, so these rows say none.
- A-4: Medulla owns the placement vocabulary for the host profile feed. Status: decided D-2. Decision: row SCION-OBSERVABILITY-FEEDS-R002 keeps its existing Depends on the medulla row.


## Gap sweep

- crud: SCION-OBSERVABILITY-FEEDS-R001.2
- consumers: SCION-OBSERVABILITY-FEEDS-R001.4
- config: SCION-OBSERVABILITY-FEEDS-R001.7
- docs: n/a: the rows are the contract and the quickstart lists no extra step
- observability: n/a: the feeds add no trace event; the sink receipt is the evidence
- security-privacy: SCION-OBSERVABILITY-FEEDS-R001.7
- performance: SCION-OBSERVABILITY-FEEDS-R001.8
- deploy: SCION-OBSERVABILITY-FEEDS-R001.5
- non-goals: n/a: the SDK does not judge an event as an incident or a release; graph policy owns that


## Contradictions

- same-repo: none found; the rows agree with `spec.md` and `test-spec.md`
- cross-repo-index: none found; `SCION-OBSERVABILITY-FEEDS-` has no row in another repository
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the SDK owns the adapter contract and medulla owns the vocabulary


## Alternatives

- A coded refusal for each feed failure. Rejected: the code raises typed exceptions, and a code would be new behaviour.
- Persist the identity index in the SDK. Rejected: the sink receipt and checkpoint already give restart safety (row SCION-OBSERVABILITY-FEEDS-R001.3).


## Decisions

- D-1: A row whose failures are typed exceptions says `Refuses: none.` and names the exception in its Outcome.
- D-2: The host profile row keeps its Depends on `MEDULLA-PLACEMENT-R700.3`.
- D-3: The failure-mode matrix was rewritten row by row from the code (2026-12-10); each cell names what the cited function does.


## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- All 10 requirement rows passed a full cite sweep: every file:line cite resolves to the cited symbol or code in the source, and every upper-snake Refuses code appears in the source or the tests.
- Spot-checked rows against the code: R001.1 and R001.2 (`extract` stages at event_feed.py:137, `finish_page` commits only accepted pages at :232), R001.6 (`_checkpoint_page` suppresses an exact replayed digest at :191), R001.7 (`_check_expected_tenant` raises `SourceContractError` at event_feed_records.py:76), R001.8 (`_require_capacity` raises `FeedBackpressureError` at event_identity.py:114 and bounds entries and UTF-8 bytes), R001.5 (the three feed-kind entry points at pyproject.toml:249–251), R001.4 (`load_extension` at discovery.py:146), R002 (`test_host_profile_feed_ingests_observations` at tests/test_host_profile_feed.py:136). Every named test exists. No finding.
