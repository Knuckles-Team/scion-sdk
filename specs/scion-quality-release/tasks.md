# SCION-QUALITY-RELEASE — Implementation tasks

Governing spec: [spec.md](spec.md). Design: [plan.md](plan.md). Rows: [requirements.md](requirements.md).

Each task line reads `- [ ] T001 [P] [US1] <ID>-R012.4 description`. The task number and the row ID are required.
`[P]` marks a task that may run in parallel. `[US1]` names the user story. Tasks are ordered producer first.

- [x] T001 [US1] SCION-QUALITY-RELEASE-R001 SDK release builds against a published compatible graph-client wheel.
- [x] T002 [US1] SCION-QUALITY-RELEASE-R002 Public-documentation scanner catches private addresses and hosts.
- [x] T003 [US1] SCION-QUALITY-RELEASE-R003 Release workflow builds with the pinned managed Python, not the system one.
- [x] T004 [US1] SCION-QUALITY-RELEASE-R004 Public documentation follows a task-first README and site structure.
- [x] T005 [US1] SCION-QUALITY-RELEASE-R005.1 The SDK ships connector conformance as a test plugin.
- [x] T006 [US1] SCION-QUALITY-RELEASE-R006 Metric scanners report weekly and never gate CI.
- [ ] T007 [US1] SCION-QUALITY-RELEASE-R007 A candidate SDK wheel imports and collects in pinned consumers before it is uploaded.
- [x] T008 [US1] SCION-QUALITY-RELEASE-R008 The release build exports one commit and refuses a file the commit does not track.
- [x] T010 [US1] SCION-QUALITY-RELEASE-R009 A built distribution names the commit it was built from.
- [x] T014 [US1] SCION-QUALITY-RELEASE-R010 A release publishes only the bytes that were tested.
- [ ] T009 [US1] SCION-QUALITY-RELEASE-R019 Compare the served tools of all connectors before an SDK upload; bind `tests/test_release_fleet_gate.py::test_a_difference_from_the_sdk_stops_until_it_is_listed` (planned).
- [ ] T011 [US1] SCION-QUALITY-RELEASE-R020 One script names the engine release everywhere.
- [x] T012 [US1] SCION-QUALITY-RELEASE-R022 The HTTP client dependency stays below the next major.
- [ ] T013 [US1] SCION-QUALITY-RELEASE-R023 The SDK supports httpx 1.x once it is final.
- [ ] T015 [US1] SCION-QUALITY-RELEASE-R024 Each connector states the MCP revisions it serves, and they are proven.
  - Files: `scion_sdk/certify/certification.py`, `scion_sdk/certify/evidence.py`, `docs/`, `tests/test_certified_revisions.py`.
  - Outcome: A stated revision must have been spoken.
  - Refusal triggers: MCP_REVISION_UNPROVEN.
  - Accept: `pytest tests/test_certified_revisions.py -q`.
- [ ] T016 [US1] SCION-QUALITY-RELEASE-R005.2 End the child with its caller and isolate a hanging check.
- [ ] T017 [US1] SCION-QUALITY-RELEASE-R021 Remove every suppression comment, then switch lint-type on.
