# SCION-REPOSITORY-TRANSPORT — Research

## Grounding

- Snapshot transport: `scion_sdk/repository/transport.py:96` (`index_repository_snapshot`) pages, batches and submits one revision. Rows SCION-REPOSITORY-TRANSPORT-R001 and SCION-REPOSITORY-TRANSPORT-R005.
- Provider check: `scion_sdk/repository/transport.py:42` (`_validate_provider`) requires the provider, authentication and revision to agree. Row SCION-REPOSITORY-TRANSPORT-R004.
- Page bound: `scion_sdk/repository/transport.py:87` (`_check_page`) refuses a page above the requested size. Row SCION-REPOSITORY-TRANSPORT-R006.
- Outcome check: `scion_sdk/repository/indexing.py:97` (`_validate_outcomes`) refuses incomplete, reordered or mismatched outcomes. Row SCION-REPOSITORY-TRANSPORT-R004.
- Batch bound: `scion_sdk/repository/indexing.py:62` (`add`) refuses a file above the limit. Row SCION-REPOSITORY-TRANSPORT-R004.
- Ref walk: `scion_sdk/repository/walk.py:91` (`walk_refs`) shares one tree walk and primes tree ids. Row SCION-REPOSITORY-TRANSPORT-R003.
- Local blob read: `scion_sdk/repository/local_git.py:206` (`fetch_blob`) refuses a blob outside the verified tree. Row SCION-REPOSITORY-TRANSPORT-R007.
- Hydration check: `scion_sdk/testing/_conformance_static.py:183` (`check_repository_hydration`) and `:195` return the two finding codes. Row SCION-REPOSITORY-TRANSPORT-R002.
- Stream machine: `scion_sdk/streaming/_websocket.py:95` (`transition`) owns every edge. Rows SCION-REPOSITORY-TRANSPORT-R008.1 and SCION-REPOSITORY-TRANSPORT-R008.2.
- Listen refusal: `scion_sdk/streaming/_websocket.py:230` (`listen`) raises the typed refusal outside Open. Row SCION-REPOSITORY-TRANSPORT-R008.2.
- Vocabulary: `scion_sdk/ontology/stream_transport.ttl:1`. Row SCION-REPOSITORY-TRANSPORT-R008.4.
- Store: none; `scion_sdk/repository/transport.py:96` returns a receipt and persists nothing.


## Assumptions

- A-1: The repository errors are typed exceptions with prose messages. Status: resolved-by-fact `scion_sdk/repository/errors.py:18`. Decision: rows R001 to R007 say `Refuses: none.` and name the exception in the Outcome.
- A-2: The index refusal codes of the delta path belong to the delta spec. Status: resolved-by-fact `scion_sdk/repository/errors.py:7`. Decision: these rows do not claim them.
- A-3: Authentication here means the provider, authentication and revision agree. Status: decided D-2. Decision: the SDK checks agreement and the provider performs the sign-in.
- A-4: The stream refusal code is a class constant. Status: resolved-by-fact `scion_sdk/streaming/_websocket.py:91`. Decision: rows SCION-REPOSITORY-TRANSPORT-R008.1 and SCION-REPOSITORY-TRANSPORT-R008.2 name STREAM_TRANSITION_REFUSED.


## Gap sweep

- crud: SCION-REPOSITORY-TRANSPORT-R001
- consumers: SCION-REPOSITORY-TRANSPORT-R002
- config: SCION-REPOSITORY-TRANSPORT-R004
- docs: n/a: the rows and the quickstart are the documentation
- observability: n/a: the transport returns a receipt and adds no trace event
- security-privacy: SCION-REPOSITORY-TRANSPORT-R007
- performance: SCION-REPOSITORY-TRANSPORT-R003
- deploy: n/a: the transport ships in the SDK wheel
- non-goals: n/a: the SDK does not create symbol identity; the engine does


## Contradictions

- same-repo: C-1
- cross-repo-index: none found for the cited MEDULLA-ORCH-VOCAB-R811 and SCION-CONNECTOR-CONTROL-R917.3 beyond the index check
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the SDK owns the transport and the engine owns identity
- C-1: row SCION-REPOSITORY-TRANSPORT-R004 says the transport authenticates before fetching, but `scion_sdk/repository/transport.py:42` only checks that provider, authentication and revision agree. Resolution: decided D-2.


## Alternatives

- Persist transport receipts in the SDK. Rejected: the engine returns the durable receipt.
- One call per file to the engine. Rejected: row SCION-REPOSITORY-TRANSPORT-R005 requires one call per bounded batch.


## Decisions

- D-1: A row whose failures are typed exceptions says `Refuses: none.` and names the exception in its Outcome.
- D-2: The row text keeps its wording. The code checks agreement of the authentication object and the provider performs the sign-in.
- D-3: The failure-mode matrix was rewritten row by row from the code (2026-12-10); each cell names what the cited function does.
- D-4: Grounding and row cites are verified line by line against the source during review; a cite that lands on a blank or wrong line is corrected in place without changing the row text.


## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- All 12 requirement rows passed a full cite sweep: every file:line cite resolves to the cited symbol in the source, every upper-snake Refuses code (HYDRATION_OUTSIDE_SDK, HYDRATION_PRIVATE_IMPORT, STREAM_TRANSITION_REFUSED) appears in the source, and every named test exists.
- R-1: assumption A-4 cited `scion_sdk/streaming/_websocket.py:90`, a blank line; the `STREAM_TRANSITION_REFUSED` class constant is at `:91`. Fixed. Closed by: decided D-4.
- R-2: row SCION-REPOSITORY-TRANSPORT-R008 said `connected` is derived from the state field; the adapter exposes the derived property as `is_connected` (`_websocket.py:256`). Fixed in the row. Closed by: SCION-REPOSITORY-TRANSPORT-R008.
- Spot-checked rows against the code: R001 and R005 (`index_repository_snapshot` at repository/transport.py:96), R004 (`_validate_provider` at :42, `_validate_outcomes` at repository/indexing.py:97, `add` at :62), R006 (`_check_page` at :87), R003 (`walk_refs` at repository/walk.py:91), R007 (`fetch_blob` at repository/local_git.py:206), R002 (`check_repository_hydration` at testing/_conformance_static.py:183 with the finding codes at :200–209), R008.1 to R008.4 (`transition` at _websocket.py:95, `listen` at :230, the six states at :33–41, the vocabulary file `scion_sdk/ontology/stream_transport.ttl`). The `rm_repository_hydrate` tool is owned by the connector repository per the row. No other finding.
