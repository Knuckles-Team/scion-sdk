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
- Approval flag: `scion_sdk/mcp/method_tools.py:118` (`_needs_owner_approval`) and `:222` raise on a merge method without the flag. Row SCION-SCM-R003.3.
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


## Review

- Author: spec-readiness author agent SC-C
- Reviewer: pending
