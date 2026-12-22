# SCION-COMPUTER-USE — Implementation tasks

Governing spec: [spec.md](spec.md). Design: [plan.md](plan.md). Rows: [requirements.md](requirements.md).

- [ ] T001 [US1] SCION-COMPUTER-USE-R001 Close the computer-use session contract rollup.
- [ ] T002 [US1] SCION-COMPUTER-USE-R001.1 write the request, grant and target-class types; bind `tests/test_computer_use_contract.py::test_request_and_grant_are_closed_typed_and_bounded` (planned).
- [ ] T003 [US1] SCION-COMPUTER-USE-R001.2 write the session states, the edge table and `transition`; bind `tests/test_computer_use_contract.py::test_every_edge_and_every_refused_pair` (planned).
- [ ] T004 [US1] SCION-COMPUTER-USE-R001.3 write `ConsentPort` and `require_consent`; bind `tests/test_computer_use_contract.py::test_consent_is_required_per_target_class_and_no_setting_bypasses_it` (planned).
- [ ] T005 [US1] SCION-COMPUTER-USE-R001.4 write `StateRegistry`; bind `tests/test_computer_use_contract.py::test_state_ids_are_bounded_session_scoped_and_refused_when_stale` (planned).
- [ ] T006 [US2] SCION-COMPUTER-USE-R001.5 write the conformance suite and the reference provider; bind `tests/test_computer_use_conformance.py::test_the_suite_passes_the_reference_and_fails_each_broken_provider` (planned).
- [ ] T007 [US2] SCION-COMPUTER-USE-R001.6 delete the second desktop port; bind `tests/test_native_desktop_conformance.py::test_one_desktop_port_remains` (planned).
