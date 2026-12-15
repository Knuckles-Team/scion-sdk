# SCION-SCM — Research

## Grounding

- Source client: `scion_sdk/source/client.py:84` (`SourceClient`) holds one typed method per operation. Rows SCION-SCM-R001.1 and SCION-SCM-R001.2.
- Blob read: `scion_sdk/source/client.py:114` (`blob`) serves a digest-checked cache hit or reads through. Row SCION-SCM-R001.2.
- Cache: `scion_sdk/source/_blob_cache.py:38` (`get`) drops an entry whose digest no longer matches. Row SCION-SCM-R001.4.
- Refusal and replay: `scion_sdk/source/_client_channel.py:41` (`write`) returns the stored receipt for a repeated operation. Row SCION-SCM-R001.2.
- Refusal mapping: `scion_sdk/source/_client_channel.py:74` (`invoke`) maps a failed call to one closed reason. Row SCION-SCM-R001.4.
- Mount start: `scion_sdk/source/mount.py:79` (`start`) selects the backend and refuses an unknown prefix. Rows SCION-SCM-R002.3 and SCION-SCM-R002.4.
- Backend choice: `scion_sdk/source/_mount_models.py:110` (`select_backend`). Row SCION-SCM-R002.3.
- Flush: `scion_sdk/source/mount.py:232` (`flush`) submits one commit and keeps the changeset on failure. Row SCION-SCM-R002.2.
- Records: `scion_sdk/scm/records.py:106` (`ScmFeedbackEvent`) and its closed sets. Row SCION-SCM-R003.1.
- Verifier: `scion_sdk/scm/events.py:82` (`verify_webhook`) compares in constant time. Row SCION-SCM-R003.2.
- Registration: `scion_sdk/scm/events.py:137` (`register_scm_normalizer`) adds the normalize tool. Row SCION-SCM-R003.4.
- Approval flag: `scion_sdk/mcp/condensed_surface.py:187` (`needs_owner_approval`); the registration refusal at `:212` raises TOOL_APPROVAL_FLAG_MISSING on a merge method without the flag. Row SCION-SCM-R003.3.
- Store: none; the cache and the pending changeset live in memory (`scion_sdk/source/_blob_cache.py:27`).


## Assumptions

- A-1: The source client and mount refusals are lowercase reason strings on typed errors. Status: resolved-by-fact `scion_sdk/source/_mount_models.py:40`. Decision: rows name them in the Outcome and say `Refuses: none.`.
- A-2: The webhook and approval refusals are upper-snake codes. Status: resolved-by-fact `scion_sdk/scm/events.py:42`. Decision: rows SCION-SCM-R003.2 to SCION-SCM-R003.5 name them in Refuses.
- A-3: A one-word or lowercase reason is not a gate code. Status: decided D-1. Decision: such a row says `Refuses: none.` and names the reason in its Outcome.
- A-4: The consumer rows of other repositories exist. Status: decided D-2. Decision: the existing contracts in this spec name them and no new seam is added.


## Gap sweep

- crud: SCION-SCM-R002.2
- consumers: SCION-SCM-R003.4
- config: SCION-SCM-R002.3
- docs: n/a: the rows and the data model are the documentation
- observability: SCION-SCM-R002.5
- security-privacy: SCION-SCM-R003.2
- performance: SCION-SCM-R001.2
- deploy: n/a: the client and the mount ship in the SDK wheel
- non-goals: n/a: the SDK serves nothing itself; connectors and hosts compose the client


## Contradictions

- same-repo: none found between the rows and the code
- cross-repo-index: none found; the cited rows of other repositories are listed in the existing contracts
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the SDK owns the client and the contract and connectors own provider calls


## Alternatives

- A full clone for the mount. Rejected: row SCION-SCM-R002 requires a sparse mount with no clone.
- A coded refusal set for the source client. Rejected: the code uses a closed lowercase reason set on a typed error.


## Decisions

- D-1: A row whose refusals are lowercase reasons or typed exceptions says `Refuses: none.` and names the reason in its Outcome.
- D-2: The seam contracts in this spec stay as they are.
- D-3: The failure-mode matrix was rewritten row by row from the code (2026-12-10); each cell names what the cited function does.
- D-4: Grounding and row cites are verified line by line against the source during review; a cite that lands on a blank or wrong line is corrected in place, and a stale authoring marker on a landed module is removed without changing the behavioural claim.


## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- All 20 requirement rows passed a full cite sweep: every upper-snake Refuses code (TOOL_APPROVAL_FLAG_MISSING, SCM_SIGNATURE_INVALID, SCM_EVENT_UNSUPPORTED, SCM_SECRET_UNSET) appears in the source.
- R-1: row SCION-SCM-R001.3 and its test-spec and quickstart entries named `tests/test_source_client_served.py::test_connector_tool_composes_the_client`, which exists nowhere in `tests/`. The served test `test_served_client_pages_and_conflict_refusal` carries the `SCION-SCM-R001.3` and `SCION-SCM-R001.6` spec marks and covers the composition, so all three entries cite it now. Closed by: SCION-SCM-R001.3.
- R-2: drifted line cites fixed in place: `register_tool_surface` is at `scion_sdk/mcp/tool_surface.py:164` (the rows said 305 and 176), `dispatch_async` at `scion_sdk/mcp/action_dispatch.py:218` (the row said 196), `_register_operation` at `scion_sdk/mcp/method_tools.py:203` (the row said 163), `operation_annotations` at `scion_sdk/mcp/method_tools.py:84` (the row said 83), `Connector.extra_registrations` at `scion_sdk/connector/_decl.py:84` (the row said 80), `RegistrationContext` at `scion_sdk/connector_hooks.py:75` (the row said 73), and `operation_prefix` is defined in `scion_sdk/connector_identity/__init__.py:231` (the row said tool_surface.py:129). Closed by: decided D-4.
- R-3: rows SCION-SCM-R001.3, R002.3, R003.1, R003.2 and R003.4 carried stale authoring markers ("planned", "Add new") for modules that now exist (`scion_sdk/source/client.py`, `scion_sdk/source/_fuse_backend.py`, `scion_sdk/scm/records.py`, `scion_sdk/scm/events.py`, `scion_sdk/scm/__init__.py`). The markers are gone; the behavioural claims were verified true of the code. Closed by: decided D-4.
- Spot-checked rows against the code: R001.1 to R001.6 (`SourceClient` at source/client.py:84, `blob` at :114, the digest-checked cache at _blob_cache.py:38, replay at _client_channel.py:41, refusal mapping at :74), R002.1 to R002.6 (`start` at mount.py:79 with `SOURCE_MOUNT_BACKEND` read at :93, `select_backend` at _mount_models.py:110, `flush` at :232, `FuseBackend` at _fuse_backend.py:22, the `fuse` extra at pyproject.toml:42), R003.1 to R003.5 (the record models at scm/records.py:57–106, `verify_webhook` at scm/events.py:82, `register_scm_normalizer` at :137, the approval flag at mcp/condensed_surface.py:187 with the registration refusal at :212). Every named test exists. No other finding.
