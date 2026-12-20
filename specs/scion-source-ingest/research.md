# SCION-SOURCE-INGEST research

This file records what the source-ingest rows rely on in the SDK code and in the engine rows they cite.

## Competitive techniques for extraction context and verification

A specialist memory layer resolves pronouns and aliases inside an episode before it extracts edges, so the extractor reads a full name where the text says "she", and it lets a model verify a candidate contradiction before an edge is invalidated. Our extraction worker sent the atoms unchanged and the engine's contradiction and entity checks were lexical, with no verifier path.

The rows go further in three ways. The resolved mention rides beside the original text, so evidence spans keep pointing at the original bytes and the engine's grounding contract is untouched. Each fact carries a flag, so an unresolved mention is visible downstream and never silent. The verifier helpers keep the engine in charge of the question catalog, the candidates and the uncertain band, and the SDK only carries the question to the caller's model with a fallback and a timeout.

Target derivation, stated as starting defaults. A window of 2,000 tokens is about one and a half pages and fits a small model's prompt beside the ontology slice. The 0.90 accuracy with a stub resolver is the in-window share of the fixture: 270 of 300 passages place their chain inside the window and 30 place it beyond, so an exact resolver scores 0.90 and the target equals that bound. The 0.85 target for the rule resolver is 5 points lower for the ambiguous pronouns the rules flag and do not guess. The 5-second verifier timeout is about twice a small model's answer for a 16 KiB question. A measurement on this platform replaces each number.

## Grounding

- Runner cycle: `scion_sdk/runner/worker.py:151` (`run_once`) calls `_cycle` at `scion_sdk/runner/worker.py:239`, which calls `_govern` at `scion_sdk/runner/worker.py:354`.
- Stream sync: `scion_sdk/runner/syncing.py:226` (`sync_stream`) advances the `SourceCheckpoint` only after an accepted page.
- Drift quarantine: `scion_sdk/runner/syncing.py:147` reads the engine code `SCHEMA_DRIFT_QUARANTINED` and holds the checkpoint (SCION-SOURCE-INGEST-R002).
- Drift classifier: `scion_sdk/schema_drift.py:179` (`classify_schema_drift`) is a pure function (SCION-SOURCE-INGEST-R002).
- Configuration root: `scion_sdk/runner/descriptors.py:78` (`ConnectorDescriptor`) (SCION-SOURCE-INGEST-R004.14).
- Ingest commit path: `scion_sdk/ingest/service.py:172` (`_attempt`) checks the accepted contract on every attempt (SCION-SOURCE-INGEST-R017.3).
- Paper intake receipt: `scion_sdk/runner/paper_intake.py:137` (SCION-SOURCE-INGEST-R005.29).
- Approved SQL source limits: `scion_sdk/adapters/sql_source.py:239` (SCION-SOURCE-INGEST-R004.8).
- Repository delta digest pattern: `scion_sdk/repository/delta.py:50` (SCION-SOURCE-INGEST-R004.17).
- Seam contracts: `contracts/scion-recorded-batches.md:1`, `contracts/scion-ontology-extraction.md:1`, `contracts/geospatial-live-feed.md:1`.
- Engine owner of durable acceptance: MEDULLA-REPO-INGEST-R002 and MEDULLA-TYPED-PACKS-R083.
- Entry point: `scion_sdk/runner/ontology_extraction.py:240` `extract_facts` builds the prompt and sends the facts batch, where coreference is attached (SCION-SOURCE-INGEST-R921.1).
- Caller: `scion_sdk/runner/ontology_extraction.py:200` `_cited_facts` keeps only facts whose evidence lies inside a served atom (SCION-SOURCE-INGEST-R921.1).
- Entry point: `scion_sdk/engine_capability.py:51` `engine_capability_present` gates a wire field on the pinned client (SCION-SOURCE-INGEST-R931).
- Entry point: `scion_sdk/decide/consumers.py:23` `bounded_choice` is the call-site helper pattern the verifier helpers follow (SCION-SOURCE-INGEST-R932).
- Cross-repo row: MEDULLA-DECISION-ENGINE-R700.9 and MEDULLA-UNIFIED-DATA-PLANE-R030.13 own the two published question ids.

## Assumptions

- A-1: The engine serves the unit text and the ontology slice that the extraction worker reads. Status: decided D-2. Decision: the rows R921.1 and R921.3 state the read as a seam row of the engine.
- A-2: Engine refusal codes reach the SDK as typed outcomes. Status: resolved-by-fact `scion_sdk/runner/syncing.py:147`. Decision: rows name an engine code only where the SDK reads it.
- A-3: Reasons that are lowercase literals in the SDK are not refusal codes. Status: decided D-1. Decision: they appear in the Outcome and the row says `Refuses: none.`.
- A-4: Rows that cite planned modules describe specified behaviour. Status: decided D-3. Decision: clauses follow the row text and the status stays computed.
- A-5: The engine denies unknown fields on an extracted fact, so a new field needs the engine's acceptance. Status: resolved-by-fact `scion_sdk/runner/ontology_extraction.py:240`. Decision: the field is gated by the capability `FactMentionContext` and an older engine is never sent it.
- A-6: The engine marks a verdict unverified when the SDK reports no model. Status: decided D-14. Decision: the answer carries the field `verification` and the engine row defines what it does with it.

## Gap sweep

- crud: SCION-SOURCE-INGEST-R004.9
- consumers: SCION-SOURCE-INGEST-R001, SCION-SOURCE-INGEST-R932
- config: SCION-SOURCE-INGEST-R004.14
- docs: SCION-SOURCE-INGEST-R005.3
- observability: SCION-SOURCE-INGEST-R001.5
- security-privacy: SCION-SOURCE-INGEST-R803.9
- performance: SCION-SOURCE-INGEST-R004.14, SCION-SOURCE-INGEST-R931
- deploy: SCION-SOURCE-INGEST-R001
- non-goals: SCION-SOURCE-INGEST-R003

## Contradictions

- same-repo: C-1 several row texts named modules, tools, functions, codes and tests that the code spells differently. Resolution: resolved SCION-SOURCE-INGEST-R011.1 and the rows R004.9, R004.13, R004.17, R004.22, R005.9, R005.10, R005.11, R005.21, R005.29, R005.34, R006.17 to R006.31, R006.34, R006.35, R011, R014.2, R014.3, R014.5, R015.4, R016.2, R017.1, R600.2, R600.4 and R903.4 now carry the names of the code.
- same-repo: C-2 the dependency pair R803.5 and R803.9 formed a cycle. Resolution: resolved SCION-SOURCE-INGEST-R803.9 now reads `Depends: none.`.
- cross-repo-index: C-3 the row text cited MEDULLA-FEDERATED-QUERY-R070.1, which the index does not list. Resolution: resolved SCION-SOURCE-INGEST-R903 now cites MEDULLA-FEDERATED-QUERY-R070 for the budget refusal and MEDULLA-FEDERATED-QUERY-R729 for the mapping of the abstention.
- same-repo: C-4 the worker command rows R011 and R011.1 require an engine client that `_connect` does not build, a claim by worker and grant, a `source_sync` handler and a default dispatch table. The code stops with exit code 2, claims by lane name and passes a no-op `run_job`. Resolution: decided D-6.
- same-repo: C-5 the approved SQL rows R004.8 and R004.10 require queue depth, queue bytes and memory limits, `invalid_query` and a `stale_source` answer for a lost continuation. The client enforces rows, bytes, chunk bytes and the deadline and never emits those two reasons. Resolution: decided D-7.
- same-repo: C-6 the proof rows R004.12 and R005.12 and the root rows R004, R005 and R011 require served tests against the real engine that do not exist yet. Resolution: decided D-8.
- same-repo: C-7 the row R005.15 requires `chain_trades` to reach the sync worker through the event feed adapter. That adapter refuses a chain descriptor in `discover` and `extract`. Resolution: decided D-9.
- same-repo: C-8 the rows R005.33, R016.3 and R016.5 require `paper_fact_records`, `media_tag_records` and `MediaTagFailure` to reach `SourceIngest`. No production caller exists. Resolution: decided D-10.
- same-repo: C-9 the row R009 requires validation against the world model TaxonShape. The stream checks the crosswalk, rank, parent and duplicate identity only. Resolution: decided D-11.
- same-repo: C-10 the rows R908 and R909 require an OCR extractor in the runner and a discovery probe. `image_fragments` has no caller and no probe code exists. Resolution: decided D-12.
- same-repo: C-11 the row R014.5 requires evidence of the source revision, model revision and provider revision. `meeting_evidence` binds the provider, class, policy revision, admission digest and invocation receipt only. Resolution: decided D-13.
- constitution: none found against the SDK constitution.
- ecosystem-boundaries: none found. The SDK keeps transports and clients and the engine keeps acceptance.

## Decisions

- D-1: A one-word or lowercase reason is not a refusal code. The gate needs an underscore in a Refuses code, so those reasons go in the Outcome and the row says `Refuses: none.`.
- D-2: An engine read that the code does not yet make stays a seam row of the engine and an assumption of this spec.
- D-3: A row whose cited module is planned keeps its markers, and its clauses state the specified behaviour.
- D-4: The code is authoritative for names, functions, tools, codes and test names. A row text that states a stale fact is corrected, and a requirement that the code does not yet meet stays as written and is recorded in C-4 to C-11.
- D-5: The over-budget refusal of a raw scan belongs to MEDULLA-FEDERATED-QUERY-R070, and MEDULLA-FEDERATED-QUERY-R729 maps the SDK abstention onto it. The row R903 cites both.
- D-6: R011 and R011.1 keep their requirement. The engine client work lands with the engine task queue methods of MEDULLA-DURABLE-KERNEL-R073. Until then the command exits 2 and the claim names the lane.
- D-7: R004.8 and R004.10 keep their requirement. The limits that the client does not yet enforce stay open work of this spec and the reasons `invalid_query` and `stale_source` stay specified.
- D-8: The served proofs stay as planned tests. The bound tests of the child rows cover the SDK side until the real engine proofs exist.
- D-9: R005.15 keeps its requirement. R005.47 states the current refusal of the adapter, and the wiring waits for a decoding path in the event feed adapter.
- D-10: R005.33, R016.3 and R016.5 keep their requirement. The functions are covered by their unit tests, and the production wiring stays open work.
- D-11: R009 keeps its requirement. The stream checks stand until a shape validation port of the engine is available to the SDK.
- D-12: R908 and R909 keep their requirement. The tests are planned and no status is written by hand.
- D-13: R014.5 keeps its requirement. The evidence fields that exist stay and the missing revisions are open work.
- D-14: Resolved mentions are glossed beside the atom and never substituted into it, so evidence spans keep their meaning.
- D-15: The SDK holds no catalog, heuristic or threshold for the two verifier questions; the engine owns them.

## Alternatives

- Write one shared failure-mode cell for a whole group of rows. Rejected: each cell must be true of its own row.
- Invent upper-snake codes for lowercase reasons. Rejected: the code does not raise them.
- Mark planned test files as present. Rejected: the files do not exist and the gate needs the planned marker.
- Substitute the resolved names into the atom text before extraction. Rejected: the grounding contract needs spans into the original bytes.
- Let the SDK pick candidate pairs to verify. Rejected: candidate generation and the uncertain band belong to the engine rows.

## Review

- Author: spec-readiness author agent SC-B
- Reviewer: spec-readiness reviewer agent REV-SSI
- R-1: Row texts named functions and tools the code spells differently, such as worker_admit, bookmarks_read, workspace_read, the meeting tool names and require_finalized. Closed by: SCION-SOURCE-INGEST-R011.1
- R-2: Codes that the code never raises were listed as refusals, namely WORKER_ADMISSION_REFUSED, WRITE_DISABLED, the SOURCE_QUERY codes, the bookmark and paper fact codes, and OVER_CEILING as a code. Closed by: SCION-SOURCE-INGEST-R600.4
- R-3: The Shape lines of R006.17 to R006.31 named sibling modules and the R004.17, R014.3 and R014.5 lines named unrelated files. Closed by: SCION-SOURCE-INGEST-R006.17
- R-4: The R006 failure cells were copied across the group and were false for the extractors that read an inventory, a record or governed HTTP. Closed by: SCION-SOURCE-INGEST-R006.22
- R-5: Several named tests do not exist. Closed by: SCION-SOURCE-INGEST-R016.2
- R-6: R004.12 listed engine codes that the SDK maps to approval_expired and approval_revoked. Closed by: SCION-SOURCE-INGEST-R004.12
- R-7: R011 and R011.1 describe an engine client and dispatch that the code does not build. Closed by: decided D-6
- R-8: R004.8 and R004.10 require limits and reasons that the client does not emit. Closed by: decided D-7
- R-9: Served real-engine proofs are absent. Closed by: decided D-8
- R-10: R005.15 requires wiring that the adapter refuses. Closed by: decided D-9
- R-11: R005.33, R016.3 and R016.5 have no production caller. Closed by: decided D-10
- R-12: R009 does not validate against TaxonShape. Closed by: decided D-11
- R-13: R908 and R909 have no runner caller and no probe. Closed by: decided D-12
- R-14: R014.5 evidence lacks the source and model revision. Closed by: decided D-13
- R-15: The R005.47 failure cells cited a covering row that does not read block ranges. Closed by: SCION-SOURCE-INGEST-R005.14
- R-16: MEDULLA-FEDERATED-QUERY-R070.1 is not in the index. Closed by: SCION-SOURCE-INGEST-R903
- R-17: R014.1 listed SEGMENT_INVALID, which only the client raises, for a model check. Closed by: SCION-SOURCE-INGEST-R014.1
- R-18: R004.16 listed INDEX_LANGUAGE_UNSUPPORTED as raised, but the code reports it as a page reason. Closed by: SCION-SOURCE-INGEST-R004.16
- Hand-checked rows against the code: R001.1, R001.2, R001.3, R001.4, R001.5, R002, R003, R004.7, R004.8, R004.9, R004.10, R004.12, R004.13, R004.14, R004.15, R004.16, R004.17, R004.18, R004.22, R005.3, R005.9, R005.10, R005.11, R005.14, R005.15, R005.16, R005.21, R005.26, R005.27, R005.28, R005.29, R005.30, R005.33, R005.34, R005.47, R006.1, R006.2, R006.3, R006.4, R006.5, R006.6, R006.7, R006.8, R006.9, R006.10, R006.11, R006.12, R006.13, R006.14, R006.15, R006.16, R006.17, R006.18, R006.19, R006.20, R006.21, R006.22, R006.23, R006.24, R006.25, R006.26, R006.27, R006.28, R006.29, R006.30, R006.31, R006.34, R006.35, R007.1, R009, R010, R011, R011.1, R013.1, R013.4, R014.1, R014.2, R014.3, R014.4, R014.5, R015.2, R015.4, R016.2, R016.3, R016.4, R016.5, R017.1, R017.4, R600.2, R600.4, R805.1, R805.3, R805.4, R805.5, R902.4, R903.2, R903.4, R903.6, R904, R905, R907, R908, R909, R911.1, R921.1, R922.2, R923.1

### Re-review (REV-SSI, 2026-12-10, after the rebase onto origin/main)

- R-19: `R805.4` carried a self-referential stale note claiming the earlier `sync_stream` cite at `syncing.py:200` was stale and that `sync_stream` was at line 186. Both numbers were wrong: `sync_stream` is defined at `scion_sdk/runner/syncing.py:226`. The note is drafting noise and is removed; the row's behavioural claims were verified true of the code. Closed by: SCION-SOURCE-INGEST-R805.4
- R-20: The `plan.md` attachment Code lines anchored `../../scion_sdk/runner/worker.py:150`, a blank line (`run_once` is at `:151`), and `../../scion_sdk/runner/syncing.py:200`, mid-function (`sync_stream` is at `:226`). Fixed to `:151` and `:226`; the other two anchors were also stale and are fixed here (`action_dispatch.py:194` was a blank line; `def dispatch` is at `:195` and `dispatch_async` at `:218`; `source_adapter.py:21` was blank; `class SourceAdapter` is at `scion_sdk/ports/source_adapter.py:22`). Closed by: decided D-4
- Re-verified with no change: the four failure-mode matrix rows the rebase had mangled (`R921.1`, `R923.1`, `R921.7`, `R921.8`) were restored from origin/main verbatim and match the current requirement text; `R805.3`'s `SOURCE_CONTAINER_CYCLE` and `SOURCE_CONTAINER_TOO_DEEP` are engine codes owned by `MEDULLA-INGEST-WORKER-R904.4`, which raises them in medulla origin/main; `R911.1`'s bare `registry.py:82-87` cite is the `graphql_query` registration of `scion_sdk/transports/registry.py`, verified; the `research.md` seam-contract cites resolve to `specs/scion-source-ingest/contracts/`. Closed by: decided D-4
- R-21: A test-existence sweep of every `tests/...::test_...` cite in the spec docs found that each missing test file or name is explicitly marked `(planned)` or `Proposed` in its row or matrix cell (rows R004, R005, R005.12, R004.7, R004.12, R011, R011.1, R013, R013.6, R014, R014.6 and R905), and every unmarked ref resolves to a test that exists. No correction was needed. Closed by: decided D-4
- R-22: The review sweep corrected the remaining stale anchors: `fetch_page` at `scion_sdk/adapters/web_fetch.py:102`, `WebFetchSourceAdapter` at `:279` with its `extract` at `:328`, `McpToolSourceAdapter.extract` at `scion_sdk/adapters/mcp_tool.py:173` with its `session.call_tool` at `:197`, `build_http_client` at `scion_sdk/http/client.py:288` (the plan named a `create_async_http_client` that no code holds), `EventFeedSourceAdapter` at `scion_sdk/adapters/event_feed.py:81`, `access_properties` and `ingest_documents` at `scion_sdk/adapters/document_sources.py:83` and `:406`, `GraphQLClient` at `scion_sdk/transports/graphql.py:85`, `register_tool_surface` at `scion_sdk/mcp/tool_surface.py:164`, `dispatch_async` at `scion_sdk/mcp/action_dispatch.py:218`, `SourceAdapter` at `scion_sdk/ports/source_adapter.py:22`, `MedullaSink` at `scion_sdk/sinks/medulla.py:89` and the worker cycle in `ConnectorWorker.run_once` at `scion_sdk/runner/worker.py:151`. Closed by: decided D-4
