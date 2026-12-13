# SCION-QUALITY-RELEASE — Research

## Grounding

- Release consumer gate: `scripts/check_release_consumers.py:163` (`main`) runs `check_all` for each consumer in `scripts/release_consumers.toml`. Row SCION-QUALITY-RELEASE-R007.
- Publish ordering: `.github/workflows/release.yml:64` lists `consumer-gate` in the `needs` of `publish-pypi`.
- Wheel check: `scripts/check_wheel_consumer_compatibility.py:76` (`isolated_install_plan`) builds the isolated install plan. Row SCION-QUALITY-RELEASE-R001.
- Graph-client pin: `scripts/check_wheel_consumer_compatibility.py:52` (`pinned_graph_client_requirement`) reads the requirement from `pyproject.toml`.
- Privacy scan: `scripts/check_documentation_privacy.py:79` (`violations`) applies the four named patterns. Row SCION-QUALITY-RELEASE-R002.
- Pinned Python: `tests/gates/test_workflow_contract.py:266` asserts the build job uses the shared setup action. Row SCION-QUALITY-RELEASE-R003.
- Task-first docs: `tests/test_public_docs_structure.py:22` checks the README headings. Row SCION-QUALITY-RELEASE-R004.
- Conformance plugin: `scion_sdk/testing/plugin.py:66` (`pytest_collection_modifyitems`) adds one item per check. Row SCION-QUALITY-RELEASE-R005.1.
- Advisory scanners: `tests/gates/test_workflow_contract.py:356`. Row SCION-QUALITY-RELEASE-R006.
- Store: none; `scripts/check_release_consumers.py:163` writes only a temporary work directory.

## Assumptions

- A-1: A gate script reports failure by exit code and message, not by a refusal code. Status: resolved-by-fact `scripts/check_release_consumers.py:163`. Decision: rows name no refusal code unless the script prints one.
- A-2: The four privacy check names are the refusal codes of the scanner. Status: resolved-by-fact `scripts/check_documentation_privacy.py:79`. Decision: row SCION-QUALITY-RELEASE-R002 uses them.
- A-3: A one-word exit state is not a refusal code. Status: decided D-1. Decision: such rows say `Refuses: none.`.
- A-4: The conformance plugin adds tests only for an unnamed-node run. Status: resolved-by-fact `scion_sdk/testing/plugin.py:69`. Decision: row SCION-QUALITY-RELEASE-R005.1 states it.

## Gap sweep

- crud: n/a: the spec stores no records; every row is a gate or a check
- consumers: SCION-QUALITY-RELEASE-R007
- config: SCION-QUALITY-RELEASE-R007
- docs: SCION-QUALITY-RELEASE-R004
- observability: n/a: the gates print findings and exit codes; they add no trace event
- security-privacy: SCION-QUALITY-RELEASE-R002
- performance: n/a: the gates are bounded by the file and consumer counts
- deploy: SCION-QUALITY-RELEASE-R003
- non-goals: n/a: this spec does not publish the engine; the engine owner does

## Contradictions

- same-repo: C-1
- cross-repo-index: none found; the prefix `SCION-QUALITY-RELEASE-` has no row in another repository
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the SDK owns its own release gates
- C-1: `spec.md` lists the requirement IDs R001 to R005 and omits R006 and R007. Resolution: decided D-2.

## Alternatives

- A refusal code for each gate script. Rejected: the scripts exit non-zero with a message, and a code would be new behaviour.
- A source overlay for the wheel check. Rejected: row SCION-QUALITY-RELEASE-R001 requires an isolated installed consumer.

## Decisions

- D-1: A one-word state such as an exit status is not a refusal code, so the row says `Refuses: none.`.
- D-2: `requirements.md` is the row source. The ID list in `spec.md` is a summary and is not edited here.
- D-3: The failure-mode matrix was rewritten row by row from the code (2026-12-10); each cell names what the cited function does.

## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- All 8 requirement rows passed a full cite sweep. Every file:line cite resolves to the cited symbol in the source. Every upper-snake Refuses code (PRIVATE_IPV4, MACHINE_HOME, ENVIRONMENT_DNS, MACHINE_HOST_ALIAS) is a CHECKS name in `scripts/check_documentation_privacy.py:62` to `:65`. Every named test exists.
- Spot-checked rows against the code: R001 (`pinned_graph_client_requirement` at check_wheel_consumer_compatibility.py:52, `isolated_install_plan` at :76), R002 (`violations` at check_documentation_privacy.py:79 applying the four named patterns), R003 (`test_build_job_pins_the_managed_python_not_the_system_one` at tests/gates/test_workflow_contract.py:266), R004 (`test_readme_follows_the_task_first_section_order` at tests/test_public_docs_structure.py:22), R005.1 (`pytest_collection_modifyitems` at scion_sdk/testing/plugin.py:66, the node-id guard at :69), R006 (`test_advisory_scanners_run_only_in_the_shared_weekly_workflow` at tests/gates/test_workflow_contract.py:356), R007 (`main` at check_release_consumers.py:163, `consumer-gate` in the `needs` of `publish-pypi` at .github/workflows/release.yml:64, and the two consumers in scripts/release_consumers.toml). No finding.
