# SCION-SCM — Implementation tasks

Governing spec: [spec.md](spec.md). Design: [plan.md](plan.md). Rows: [requirements.md](requirements.md).

Each task line reads `- [ ] T001 [P] [US1] <ID>-R012.4 description`. The task number and the row ID are required.
`[P]` marks a task that may run in parallel. `[US1]` names the user story. Tasks are ordered producer first.

- [x] T001 [US1] SCION-SCM-R001.1 Model.
- [x] T002 [US1] SCION-SCM-R001.2 Behavior.
- [x] T003 [US1] SCION-SCM-R001.3 Wiring.
- [x] T004 [US1] SCION-SCM-R001.4 Refusal.
- [x] T005 [US1] SCION-SCM-R001.5 Evidence.
- [x] T006 [US1] SCION-SCM-R001.6 Hot-path proof.
- [x] T007 [US1] SCION-SCM-R002.1 Model.
- [x] T008 [US1] SCION-SCM-R002.2 Behavior.
- [x] T009 [US1] SCION-SCM-R002.3 Wiring and backend selection.
- [x] T010 [US1] SCION-SCM-R002.4 Refusal.
- [x] T011 [US1] SCION-SCM-R002.5 Evidence.
- [x] T012 [US1] SCION-SCM-R002.6 Hot-path proof.
- [x] T013 [US2] SCION-SCM-R003 Change-proposal contract (rollup).
- [x] T014 [US2] SCION-SCM-R003.1 Model: change-proposal records.
- [x] T015 [US2] SCION-SCM-R003.2 Behavior: event normalizer protocol and shared signature verifier.
- [x] T016 [US2] SCION-SCM-R003.3 Behavior: owner-approval flag on merge tools.
- [x] T017 [US2] SCION-SCM-R003.4 Wiring: connectors register their normalizer.
- [x] T018 [US2] SCION-SCM-R003.5 Hot-path proof: two fixture connectors.
- [ ] T019 [US1] SCION-SCM-R003.6 Add the event listing.
  - Files: new: `scion_sdk/scm/events.py`, new: `tests/test_scm_event_listing.py`.
  - Outcome: The test must read two pages from a fixture host and send a made-up cursor.
  - Refusal triggers: INVALID_CURSOR.
  - Accept: `pytest tests/test_scm_event_listing.py::test_two_pages_are_ordered_and_disjoint -q`.
