# Test specification: source sync

| ID | Setup | Required assertion |
|---|---|---|
| SI-01 | Two pages from synthetic adapter, fake generated client | First `None` checkpoint then exact accepted checkpoint. Next page sees updated checkpoint only after receipt. |
| SI-02 | Timeout or ambiguous commit reply | Runner reads durable status and retries with same idempotency identity; no double advance. |
| SI-03 | Tenant/source/stream/manifest mismatch in receipt | Fail closed; no checkpoint advance or cross-tenant reuse. |
| SI-04 | Add optional field under declared compatible policy | Stable normalized digest/classification; accepted page proceeds. |
| SI-05 | Remove required field, change identifier type, add unknown enum, or change nested type | `REQUIRES_REVIEW` or `BREAKING` report. Page quarantined before sink. No checkpoint advance. |
| SI-06 | Approved candidate repair | Graph-owned candidate validation and shadow ingest precede activation; denial or failed shadow keeps old contract active. |
| SI-07 | Representative enterprise, document/feed and enrichment fixtures | Each adapter passes discovery, pagination, duplicate delivery, deletions, rate-limit and secret-redaction cases. |
| SI-08 | Restart after one accepted and one quarantined page against a contributor-owned graph | Accepted cursor resumes exactly once. Quarantined page remains replayable. Redacted receipts bind identities. |

Run offline focused pytest, Ruff, mypy, CCCC, Dupehound, KISS, and wiring checks on every source PR. SI-08 is an opt-in acceptance probe. Without a graph endpoint, cloud PRs must report that the probe did not run.


## Paper-provider acceptance

The planned module is `tests/test_paper_source_served.py`; its cases bind R005.1 through R005.6.

| ID | Setup | Required assertion |
|---|---|---|
| SI-09 | Construct query, provider report, record and receipt models. | Unknown values, missing identities, invalid bounds and mismatched tenant refuse. |
| SI-10 | Two independent providers return the same DOI/revision and conflicting fields; a third fails. | One merged record preserves both sources and conflicts. Declared precedence ignores response order. Failure remains visible and result is partial. |
| SI-11 | Call registered connector search and download operations over MCP, then run the certified sync entry point. | The real caller reaches the shared contract, governed HTTP and generated SourceIngest with the pinned schema. |
| SI-12 | Exercise authentication, malformed input, provider failure, quotas, deadline, unsafe redirects, storage escape, media, size, integrity and parsing failures. | Each typed refusal reaches the caller. All-provider failure is failed. No unauthorized request, complete partial artifact or failed-stream checkpoint advance occurs. |
| SI-13 | Retry the same query and download; then change bytes for the same paper ID. | Identity and provenance remain deterministic. Same bytes reuse the artifact; changed bytes get a new digest. Credentials and private paths never appear. |
| SI-14 | Run `test_served_search_download_and_sync` with real MCP and controlled provider HTTP servers plus a running graph. | Observe original file bytes, merged fields and provider errors. Read back accepted graph records and checkpoints after restart. Failed providers remain retryable without duplicate healthy ingestion. |

Provider fixtures must include HTTP 429 with Retry-After and observed request timestamps.
Concurrent search and download calls must share the declared quota; no request may escape through another operation.
Test missing content metadata with a document containing a located title and author, then a malformed document.
Test truncated content, misleading HTML login responses, unsupported media, cross-host redirects and interrupted downloads.
Assert temporary files are removed and published documents match the recorded digest byte for byte.
Record exact revision, connector registration, commands, provider requests and redacted graph receipts for the served acceptance run.
Specification checks alone do not satisfy these runtime acceptance requirements.


## Platform fallback acceptance

The planned module is `tests/test_platform_fallback_served.py`; cases bind SCION-SOURCE-INGEST-R012.1 through R012.6.

| ID | Input | Required assertion |
|---|---|---|
| SI-15 | Separate read/search inventories; malformed request or policy. | Reject unknown fields, duplicate backends, incompatible authority, unbounded policy and wrong continuation binding. |
| SI-16 | First backend returns 503, next returns valid records; repeat with empty valid search. | Ordered bounded attempts select the second backend. Empty success stops the chain. Status distinguishes degraded and healthy results. |
| SI-17 | A real registered connector serves read/search/status through SDK tools/call. | The production dispatch_async calls the shared composition, governed HTTP and receiving MCP client. Trace their request identities. |
| SI-18 | All backends fail, none configured, unsupported operation, denied scope, 429, TLS failure or cancellation. | Return the exact typed terminal reason. Unsupported and unauthorized requests generate zero backend calls. No failed page advances a checkpoint. |
| SI-19 | Concurrent tenants, expired observations, signed URLs and secret-bearing upstream failures. | Status remains scoped and expires to unknown. Client results and logs retain safe provenance without credentials, raw queries or private URLs. |
| SI-20 | test_served_dispatch_fallback_and_status uses a real SDK server and two controlled local HTTP servers. | First fails and second succeeds; client sees ordered attempts, winning backend and subsequent status. All-failed and denied calls prove refusal through the same dispatcher. |

Start the SDK server with synthetic authenticated scopes, a certified connector registrar and fixed backend order.
Call its read/search tool over the MCP tools/call wire method. Helper calls or mocked dispatch_async cannot prove acceptance.
Local HTTP servers record request counts and monotonic timestamps. Inject two first-backend failures before the second returns valid data.
Assert the client receives two failed attempts followed by one success, the second backend ID and degraded channel status.
Call the registered status action and compare its backend, policy revision, observation time and tenant to the result.
Then make both backends fail. Assert chain_exhausted, null selected backend and no records; refuse an empty successful list.
Test no_backend separately from unsupported_capability, with no HTTP requests in either case.
Remove caller scope and assert unauthorized before dispatch; repeat with another tenant and assert no status or credential leakage.
Exercise HTTP 429, Retry-After, request deadline, cancellation and transport retries together; total observed calls never exceed the configured budget.
Test a valid empty search, malformed successful HTTP body, forbidden redirect, stale status and backend-specific continuation.
For the source path, pass a typed refusal through McpToolSourceAdapter.extract and assert no accepted RecordPage or checkpoint advance.
Record served requests, actual backend traces, schema/policy revisions and redacted client responses for each operation independently.
No live platform account is required. These integration tests have not run. They require implementation and served integration acceptance.

## Concurrent stage resume

The planned module is `tests/test_source_stages_served.py`. Runtime acceptance remains unexecuted.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R001.1` | Model | Reject duplicate streams, cycles, missing authority and unbounded concurrency before extraction. |
| `SCION-SOURCE-INGEST-R001.2` | Behavior | Overlap two independent stages; preserve dependency order when one stage fails. |
| `SCION-SOURCE-INGEST-R001.3` | Wiring | Enter connector-sync --once; observe worker execution, generated status reads and accepted commits. |
| `SCION-SOURCE-INGEST-R001.4` | Refusal | Inject scope mismatch, timeout after commit, cancellation and failed dependencies; require no skipped or duplicate accepted records. |
| `SCION-SOURCE-INGEST-R001.5` | Evidence | Compare reports with durable status after restart and check redaction. |
| `SCION-SOURCE-INGEST-R001.6` | Hot-path proof | Prove overlapping requests, exact resume boundaries, no refetch of accepted events and no duplicate durable effects. |

## Native SQL source execution

The planned module is `tests/test_sql_source_served.py`. Runtime acceptance remains unexecuted.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R004.1` | Model | Validate parameter types, dialect, limits, snapshot and authority before database calls. |
| `SCION-SOURCE-INGEST-R004.2` | Behavior | Run parameterized native SQL; measure memory across increasing row counts under unchanged limits. |
| `SCION-SOURCE-INGEST-R004.3` | Wiring | Trace tools/call to the real driver and connector-sync to generated receipts without mocking dispatch. |
| `SCION-SOURCE-INGEST-R004.4` | Refusal | Inject failure after three chunks; require visible failure, closed database handle and no silent partial success. |
| `SCION-SOURCE-INGEST-R004.5` | Evidence | Match chunk bounds and receipts to the query; check redaction on success and failure. |
| `SCION-SOURCE-INGEST-R004.6` | Hot-path proof | Require correct rows, native parameter binding, bounded memory, terminal failure and durable checkpoint agreement. |

## Offline bookmark import

`tests/test_bookmark_source.py` checks the bounded reader and its MCP tool.
The planned module `tests/test_bookmark_source_served.py` must still prove
certified runner and durable graph acceptance.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R005.7` | Model | `tests/test_bookmark_source.py` validates identities, supported export shapes and local vocabulary revision. |
| `SCION-SOURCE-INGEST-R005.8` | Behavior | `tests/test_bookmark_source.py` imports duplicate and unknown-domain fixtures and checks stable IDs, deterministic metadata and zero network calls. |
| `SCION-SOURCE-INGEST-R005.9` | Wiring | Enter connector-sync --once with on-disk JSON; observe discovery, extraction and generated ingestion. |
| `SCION-SOURCE-INGEST-R005.10` | Refusal | Prove visible failures, zero outbound calls and unchanged checkpoints for malformed input and path escapes. |
| `SCION-SOURCE-INGEST-R005.11` | Evidence | Read accepted provenance from the graph and reproduce metadata from identical bytes. |
| `SCION-SOURCE-INGEST-R005.12` | Hot-path proof | Assert exact metadata, zero external-service attempts, stable reimport and no advancement for rejected pages. |

## Chain transaction-log decoding

The planned module is `tests/test_chain_source_served.py`. Runtime acceptance remains unexecuted.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R005.13` | Model | Validate chain, contract, signature, decoder revision and exact numeric representation without float rounding. |
| `SCION-SOURCE-INGEST-R005.14` | Behavior | Decode known logs into exact typed trades; preserve identity across duplicate delivery. |
| `SCION-SOURCE-INGEST-R005.15` | Wiring | Trace registered tools/call through governed HTTP to a controlled JSON-RPC endpoint and generated ingestion. |
| `SCION-SOURCE-INGEST-R005.16` | Refusal | Inject malformed logs, RPC errors, wrong identity and changed block hashes; require visible rejection and zero invalid durable trades. |
| `SCION-SOURCE-INGEST-R005.17` | Evidence | Compare graph readback with RPC requests and decoder input digests; check redaction. |
| `SCION-SOURCE-INGEST-R005.18` | Hot-path proof | Observe bounded ranges, exact trades, rejection reports and durable checkpoint refusal. |

## Parallel workspace document reads

The planned module is `tests/test_workspace_read_served.py`. Runtime acceptance remains unexecuted.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R005.19` | Model | Validate formats and bounds; visibly refuse unsupported legacy or undeclared formats. |
| `SCION-SOURCE-INGEST-R005.20` | Behavior | Read all five format families from one folder; measure overlap and bounds while preserving bytes and locations. |
| `SCION-SOURCE-INGEST-R005.21` | Wiring | Trace real tools/call into on-disk parsers and certified sync into generated ingestion. |
| `SCION-SOURCE-INGEST-R005.22` | Refusal | Test unsupported suffix, mismatched magic, broken documents, parser absence, escape and cancellation beside successful files. |
| `SCION-SOURCE-INGEST-R005.23` | Evidence | Compare before/after hashes; match graph provenance to successful files. |
| `SCION-SOURCE-INGEST-R005.24` | Hot-path proof | Require exact locations, bounded peak tasks, immutable inputs and independent checkpoint behavior for failed files. |

## Interchangeable enterprise operations

The planned module is `tests/test_enterprise_adapters_served.py`. Runtime acceptance remains unexecuted.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R006.32` | Model | `tests/test_enterprise_contract.py` checks operation and capability scope, exact amounts, unsupported outcomes and generated effect receipts. |
| `SCION-SOURCE-INGEST-R006.33` | Behavior | Swap two separately registered connectors without changing workflow requests or result handling; compare normalized outcomes. |
| `SCION-SOURCE-INGEST-R006.34` | Wiring | Enter both connectors through tools/call; trace backend requests and governed effects. |
| `SCION-SOURCE-INGEST-R006.35` | Refusal | Request unsupported operations and denied writes; assert typed reasons and zero effects. |
| `SCION-SOURCE-INGEST-R006.36` | Evidence | Compare connector receipts against identical workflow contracts; check redacted failure evidence. |
| `SCION-SOURCE-INGEST-R006.37` | Hot-path proof | Require wire calls, stable schema, backend identity evidence and zero refused-operation requests. |

## Resource and restart measurements

The SQL acceptance fixture runs 10,000 and 1,000,000 rows with identical column widths and chunk limits.
Run each size in three separate warmed processes and record baseline RSS, peak RSS and queue high-water marks.
Each run must remain within a declared 32-MiB incremental memory budget after warmup.
The median peak for the larger result must not exceed the smaller result's median by more than eight MiB.
Record platform, driver and fixture versions. A threshold failure remains a failure; no post-hoc bound change establishes flat memory.
Inject a native driver error after the third emitted chunk and inspect the actual receiving client's terminal result.
Require query_failed, incomplete query identity, closed database handle and no fourth chunk or successful completion.
Distinguish previously accepted page receipts from the failed page and read checkpoint state from the graph.

The stage restart test uses two source stages and one receipt-dependent stage.
Pause one source after extraction while another commits, then stop the worker process.
Restart the actual CLI, collect source request boundaries and compare them with generated durable status.
No accepted event may be fetched again; ambiguous unacknowledged pages may replay only with unchanged idempotency identities.
The graph must contain each accepted source identity exactly once. Blocked dependent stages must emit no source requests.

The bookmark test records attempted external source access, not only successful connections.
Permit only the isolated graph transport; reject every external HTTP, DNS and model request.
Check local extraction still returns all declared metadata and records unknown domains explicitly.

Workspace fixtures contain real PDF, DOCX, XLSX, TXT, VTT and SRT bytes, plus unsupported and corrupt files.
Capture start/end timestamps to prove at least two reads overlap while peak active readers never exceeds two.
Hash every input before and after execution. Check sheet/cell, page/paragraph, line and cue locations.
Test compressed expansion limits, symlink escape and changed-file digests through the same served entry point.
An unsupported file remains visible beside successful files and receives no accepted progress token.

Enterprise acceptance registers two separately packaged connectors against distinct local backend services.
Send identical list_accounts and read_invoice contracts before and after changing only the approved connector selection.
Inspect normalized records and backend request logs. Exercise create_invoice through governed approval and idempotency.
Repeat an effect with the same identity and assert one effect; denied and unsupported effects produce zero backend requests.

## Approved query receiving acceptance

All tests in this section are planned and unexecuted.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R004.7` | Model | `tests/test_approved_sql_source.py::test_generated_descriptor_and_page_contract` checks exact producer fields, page invariants and continuation bindings. |
| `SCION-SOURCE-INGEST-R004.8` | Behavior | `tests/test_approved_sql_source.py::test_verification_boundaries_and_bounds` checks start/chunk/complete order, immutable parameters, read-only execution and bounded buffers. |
| `SCION-SOURCE-INGEST-R004.9` | Wiring | `tests/test_approved_sql_source.py::test_engine_verifier_is_refused_while_the_pinned_engine_lacks_it` traces the tools/call wire method through actual registration, verification and driver access. |
| `SCION-SOURCE-INGEST-R004.10` | Refusal | `tests/test_approved_sql_source.py::test_revocation_and_failure_after_chunks` proves explicit terminal failure after three chunks and zero unauthorized effects. |
| `SCION-SOURCE-INGEST-R004.11` | Evidence | `tests/test_approved_sql_source.py::test_page_provenance_and_redaction` compares immutable bindings, verification receipts, terminal totals and redacted failures. |
| `SCION-SOURCE-INGEST-R004.12` | Hot-path proof | Use real authenticated dispatch on both sides. Mocks of approval, driver, dispatcher or durable ingestion cannot close acceptance. |
| `SCION-SOURCE-INGEST-R004.37` | Generic model | `tests/test_foreign_read.py::test_foreign_read_lifecycle_uses_exact_methods_and_binds_digest` checks the exact EG phase tags, wrapped DTOs and opaque approval boundary. |
| `SCION-SOURCE-INGEST-R004.38` | Generic behavior | `tests/test_foreign_read.py::test_foreign_read_refuses_sequence_digest_and_terminal_replay` checks monotone sequence, digest binding, terminal replay and explicit cancellation. |
| `SCION-SOURCE-INGEST-R004.39` | Generic refusal | `tests/test_foreign_read.py::test_foreign_read_timeout_and_malformed_response_fail_closed` checks deadline and malformed response refusal; the DTO test checks row and cell limits. |

## Declared connector sources

The modules are `tests/test_source_sync.py` and `tests/test_source_sync_served.py`.

| Requirement | Case | Required assertion |
|---|---|---|
| `SCION-SOURCE-INGEST-R004.19` | Model | `tests/test_source_sync.py::test_declaration_validates_sources` refuses a duplicate ID, an empty tool list and an incremental source without a cursor field. |
| `SCION-SOURCE-INGEST-R004.20` | Behavior | `tests/test_source_sync.py::test_runner_submits_typed_batches_once` runs twice over one fixture page set and submits each record once. |
| `SCION-SOURCE-INGEST-R004.21` | Wiring | `tests/test_source_sync.py::test_tool_surface_serves_declarations` lists the tool with a read-only annotation and returns the declarations. |
| `SCION-SOURCE-INGEST-R004.22` | Refusal | `tests/test_source_sync.py::test_runner_refusals_and_budgets` covers each refusal, the retry limit and a partial run. `tests/test_source_sync.py::test_malformed_pages_do_not_advance` checks malformed list paths, entries and IDs before any sink or cursor update. |
| `SCION-SOURCE-INGEST-R004.23` | Evidence | `tests/test_source_sync.py::test_report_binds_receipts` compares report batch digests with the engine receipts. |
| `SCION-SOURCE-INGEST-R004.24` | Hot-path proof | The test observes the engine refusal, the failed KV checkpoint and zero written nodes. |
| `SCION-SOURCE-INGEST-R004.25` | Pack mapping | A connector test resolves each declared record type in its manifest `schema_mappings`. |
| `SCION-SOURCE-INGEST-R004.29` | Declarations as typed data | `tests/test_load_declaration.py::test_shared_field_sets_expand_once_per_mapping`, `::test_previous_schema_version_still_reads`, `::test_inline_fields_win_over_a_shared_set`, `::test_unknown_field_set_and_unsupported_version_are_refused` and `::test_a_package_without_sources_is_refused`. |
| `SCION-SOURCE-INGEST-R004.30` | Declared record mappers | `tests/test_ingest_mapping.py`. |
| `SCION-SOURCE-INGEST-R004.31` | One ingest stream entry | `tests/test_ingest_stream.py`. |
| `SCION-SOURCE-INGEST-R004.32` | Best-effort, split-stream, media and mixed submissions | `tests/test_ingest_stream.py`. |
| `SCION-SOURCE-INGEST-R004.33` | Cursor strategies, batching, and empty-page checkpoint safety | `tests/test_ingest_strategies.py` and `tests/test_ingest.py`. |
| `SCION-SOURCE-INGEST-R004.34` | Projection, guard and limits in submit | `tests/test_ingest_strategies.py`. |
| `SCION-SOURCE-INGEST-R004.35` | Declared ingest tools | `tests/test_ingest_strategies.py`. |
| `SCION-SOURCE-INGEST-R004.36` | Declared source edges | `tests/test_source_sync_edges.py`. |
| `SCION-SOURCE-INGEST-R004.28` | Per-parent fan-out | `tests/test_for_each.py::test_child_runs_once_per_parent_record`, `::test_missing_parent_and_cycle_are_typed_refusals`, `::test_fan_out_is_capped`, `::test_for_each_is_in_the_served_schema`, `::test_preset_adapter_fans_out_and_pages_each_parent` and `::test_preset_adapter_refuses_unknown_parent`. |

<!-- spec-definition-patch:webui-3-10-source-definition-20261012 -->
## Supported-harness session synchronization (WEBUI:3)

<!-- # spec: SCION-SOURCE-INGEST-R013; future acceptance links only; no evidence recorded. -->

These tests are planned. They require the complete owner-approved manifest and published EG/Arbora contracts.

| Test ID | Requirement | Level | Setup and input | Expected observation | Evidence |
|---|---|---|---|---|---|
| HS-13.1 | R013.1 | Contract | unbound entries | refusal before calls | `tests/test_harness_manifest.py::test_manifest_rejects_duplicates_unknown_versions_missing_owners_and_unbound_operations` |
| HS-13.2 | R013.2 | Integration | sync/restart | full coverage and idempotent resume | `tests/test_harness_sessions.py::test_full_coverage_dedup_restart_and_per_source_progress` |
| HS-13.3 | R013.3 | Served | connector-sync --once | generated SourceIngest calls | `tests/test_harness_sessions.py::test_adapter_calls_operation_then_index_once_per_page` |
| HS-13.4 | R013.4 | Negative | denied/cross-tenant source | typed refusal; zero calls; cursor unchanged | `tests/test_harness_sessions.py::test_refusals_make_zero_denied_calls_and_keep_cursors` |
| HS-13.5 | R013.5 | Persistence | restart/readback | bound receipts agree | `tests/test_harness_sessions.py::test_receipts_survive_restart_and_cover_every_entry` |
| HS-13.6 | R013.6 | End-to-end | every entry and OVERSTORY-APPS-R006.4 | full browse/coverage; EG and Arbora IDs unassigned | `tests/test_supported_harness_session_sync_served.py::test_every_manifest_source_is_browsable` (planned) |

## Live meeting and summary providers (WEBUI:10)

<!-- # spec: SCION-SOURCE-INGEST-R014; future acceptance links only; no evidence recorded. -->

Current dictation routes are single-shot. These tests require a registered meeting operation and EG/Arbora provider bindings.

| Test ID | Requirement | Level | Setup and input | Expected observation | Evidence |
|---|---|---|---|---|---|
| MT-14.1 | R014.1 | Contract | exact replay/conflicting duplicate | same receipt/no effect; conflict refuses | `tests/test_meeting_transcript_contract.py::test_exact_replay_and_conflicting_duplicate` (planned) |
| MT-14.2 | R014.2 | Integration | partial/replay/correction/gap/completion | exact replay has one effect; complete sequence finalizes with bound receipt | Proposed: `tests/test_meeting_transcript.py::test_ordered_partial_replay_correction_and_finalization_receipt` (planned) |
| MT-14.3 | R014.3 | Served | owner-registered meeting operation | real SDK/Arbora calls; IDs unresolved | `tests/test_meeting_transcript_served.py::test_registered_operation_dispatch_and_readback` (planned) |
| MT-14.4 | R014.4 | Negative | denied capture; complete finalize; gap; summary pre-receipt | Complete finalization succeeds. Denial, gaps, and missing receipt refuse before provider effects. | Proposed: `tests/test_meeting_transcript_served.py::test_gap_blocks_finalize_and_missing_receipt_blocks_summary` (planned) |
| MT-14.5 | R014.5 | Persistence | corrected transcript/summary | final revision/provider provenance | `tests/test_meeting_transcript.py::test_receipt_binds_final_revision_and_provider` (planned) |
| MT-14.6 | R014.6 | End-to-end | partial/correction/complete finalization/summary | The bound receipt precedes local/hosted summary dispatch. No summary call occurs early. | Proposed: `tests/test_meeting_transcript_served.py::test_partial_correction_complete_finalize_receipt_then_summary` (planned) |
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-consolidated-r006-rollup-binding-20261012 -->
<!-- # spec: SCION-SOURCE-INGEST-R006; rollup link to existing child test bindings R006.1 through R006.31; no new runtime evidence. -->
<!-- /spec-definition-patch -->

## Document sources moved from agent-utilities (R005.37-R005.39)

- `SCION-SOURCE-INGEST-R005.37`: `tests/test_document_sources.py::test_two_domain_packs_ingested_with_lineage` and `::test_incremental_change_updates_only_the_touched_file` ingest two packs from a scratch git repository. They read lineage back from the committed records. They then modify and remove files and observe one upsert and one withdrawal.
- `SCION-SOURCE-INGEST-R005.38`: `tests/test_document_sources.py::test_filesystem_connector_ingestion_live_path` ingests a tree with refused entries, re-runs without change, then advances one file.
- `SCION-SOURCE-INGEST-R005.39`: `tests/test_document_sources.py::test_governed_connector_applies_envelope_before_embedding`, `::test_governed_connector_failure_blocks_document_and_checkpoint` and `::test_governance_failure_leaves_real_engine_checkpoint` (a real `medulla-server`) prove the envelope is stamped before submission and a refusal leaves the durable checkpoint unchanged.

## Ingest under an accepted contract (R017)

- `SCION-SOURCE-INGEST-R017`: Rollup closes when every child `.1` to `.6` passes its proving test.
- `SCION-SOURCE-INGEST-R017.1`: `tests/test_ingest_contract_binding.py::test_binding_carries_contract_iri`.
- `SCION-SOURCE-INGEST-R017.2`: `tests/test_ingest_contract_binding.py::test_nested_values_become_relationships`.
- `SCION-SOURCE-INGEST-R017.3`: `tests/test_ingest_contract_binding.py::test_submit_checks_accepted_contract`.
- `SCION-SOURCE-INGEST-R017.4`: `tests/test_ingest_contract_binding.py::test_refusals_keep_checkpoint`.
- `SCION-SOURCE-INGEST-R017.5`: `tests/test_ingest_contract_binding.py::test_report_matches_engine_receipt`.
- `SCION-SOURCE-INGEST-R017.6`: `tests/test_ingest_contract_served.py::test_ingest_requires_accepted_contract`.

## Web-source fetch contract (R005.40)

- `SCION-SOURCE-INGEST-R005.40`: Rollup closes when every child `.1` to `.6` passes its proving test.
- `SCION-SOURCE-INGEST-R005.40.1`: `tests/test_web_source_contract.py::test_models_round_trip`.
- `SCION-SOURCE-INGEST-R005.40.2`: `tests/test_web_source_contract.py::test_conformance_kit_flags_each_obligation`.
- `SCION-SOURCE-INGEST-R005.40.3`: `tests/test_adapters_web_fetch_source_adapter.py::test_extract_calls_connector_tool`.
- `SCION-SOURCE-INGEST-R005.40.4`: `tests/test_adapters_web_fetch_source_adapter.py::test_refusal_keeps_checkpoint`.
- `SCION-SOURCE-INGEST-R005.40.5`: `tests/test_adapters_web_fetch_source_adapter.py::test_record_provenance_matches_engine_model`.
- `SCION-SOURCE-INGEST-R005.40.6`: `tests/test_web_source_served.py::test_two_backends_produce_equal_records`.
- `SCION-SOURCE-INGEST-R005.42`: `tests/test_adapters_web_fetch.py` checks pinned egress and explicit private-host admission.
- `SCION-SOURCE-INGEST-R004.26`: `tests/test_ingest_citable_fields.py::test_citable_fields_keep_public_urls_and_nothing_else`.
- `SCION-SOURCE-INGEST-R004.27`: `tests/test_contracts_and_sink.py::test_sink_passes_the_mass_withdrawal_decision_to_the_engine`.

## Permission sync, identifier enumeration, containers and the read-time access check

| Row | Proving test |
|---|---|
| `SCION-SOURCE-INGEST-R805` | See each child. |
| `SCION-SOURCE-INGEST-R805.1` | `tests/source_connectors/test_permission_sync.py::test_access_batch_carries_no_content` |
| `SCION-SOURCE-INGEST-R805.2` | `tests/source_connectors/test_permission_sync.py::test_interrupted_enumeration_is_incomplete` |
| `SCION-SOURCE-INGEST-R805.3` | `tests/source_connectors/test_permission_sync.py::test_container_batch_preserves_parents` |
| `SCION-SOURCE-INGEST-R805.4` | `tests/test_source_sync.py::test_runner_schedules_access_enumeration_and_containers` |
| `SCION-SOURCE-INGEST-R805.5` | `tests/test_access_check_port.py::test_timeout_denies_every_record` |
| `SCION-SOURCE-INGEST-R805.6` | `tests/test_permission_sync_served.py::test_revocation_and_prune_against_real_engine` |
| `SCION-SOURCE-INGEST-R805.7` | `tests/test_access_check_port.py` covers bounded SDK-local access checks. |

## Voice registry identity binding

`SCION-SOURCE-INGEST-R804.7` uses the real manifest and license registry APIs.
Invalid identifiers must not access a file outside the registry. A decision
for another manifest must not approve the requested handoff.
# Voice decision registry scale proof

R804.6 records one thousand distinct license decisions through the production
registry, then reads each decision back. Each lookup must read one decision file.

# Concurrent stage model proof

R001.1 validates stage identity, limits and the dependency graph at SyncTarget
construction. The sequential sync path refuses stage-bearing targets before it
discovers or extracts from a source.
# Web certification and runner admission dependency

R005.40.3 and R005.40.4 require a host-admitted receipt tied to the tested
connector revision and live tool schemas. A schema-only match is not web
conformance. Tests must refuse missing, stale and mismatched evidence before
the tool call and leave the checkpoint unchanged.

## REST source malformed pages (R800.9)

Poll through the registered REST source with a prior cursor and next cursor.
Refuse missing or non-list records, non-object records, blank IDs and empty text.
The caller checkpoint stays unchanged, and no next cursor is returned.

## Partial RSS sweep (R800.8)

Inject network failure and malformed input in concurrent feeds. A healthy feed
returns newer records while the prior watermark remains fixed. Recover the
failed feed and assert its older records arrive once and the watermark moves.

## Partial arXiv sweep (R800.7)

Inject both a network failure and malformed category feed. A healthy category
returns a newer record while the prior watermark remains fixed. Recover the
failed category and assert its older record arrives once and the watermark moves.

## Timestamp watermark ordering

R900.7 checks a SQLite source compares offset-bearing timestamps by instant
and replays idempotently. Invalid timestamps and mixing
timezone-aware and naive timestamps fail closed.

## Numeric zero REST cursor (R800.11)

Return numeric zero as a continuation from the first page. Confirm that the
next poll sends the string cursor and returns the second page.

## Database page completeness

R900.8 exercises missing text and missing watermarks against SQLite. The read
refuses before a partial load or checkpoint, then succeeds after row repair.

## Bounded web crawl and resumption (R800.10)

Poll a linked site with a one-page limit and an already-seen seed. Every call
fetches at most one page. Serialized checkpoints resume to the deeper pages.
A checkpoint bound to a different source refuses before a fetch.

## Web host rate limiting (R005.43)

A controlled clock checks shared pacing across schemes, ports, host case,
trailing dots, IDNA and equivalent IPv6 forms. Another host has its own budget.

R005.44 checks a valid IPv6 robots URL, denial of a private path and cache
reuse for equivalent IPv6 and IDNA spellings.

R005.55 checks the total web-fetch deadline against trickling data and stalled DNS.

R005.53 compares title selection with the previous expression and exercises
large unclosed starts and missing closing tags.

R005.52 compares quoted metadata precedence and entities with the previous
parser, then exercises large unclosed and nested metadata spans.

R005.51 compares tag stripping against the previous behavior and exercises a
large unclosed span within a bounded test timeout.

R005.50 resumes a bound checkpoint against the same and changed URL lists.
A mismatch refuses before fetching. Legacy unbound checkpoints stay usable.

R005.49 submits invalid stream and index values to the legacy adapter. It
refuses each before a fetch, and a terminal checkpoint remains unchanged.

R005.48 streams an oversized body and a compressed body. It refuses both,
closes each response and leaves the adapter without a page.

R005.45 calls the served web-fetch tool with a denied URL carrying a query
secret. The refusal contains its reason but no requested path or query value.

R005.46 blocks one fake robots load while concurrent checks enter. They share
one load for that origin; a different origin completes independently.
- `SCION-SOURCE-INGEST-R005.47`: `tests/test_evm_chain_models.py` checks model bounds and refusal before discovery or extraction.

R803.7 mutates the exposed plan view and asserts that both execution paths retain their original plan and evidence.

R803.8 refuses duplicate Arrow names before a row conversion can overwrite a field.

R803.9 suppresses numeric statistics when any value is below the disclosure threshold. Eligible-only data still produces statistics.

R803.10 refuses a passed result with zero checks at both models and at the job boundary.

R803.11 refuses any mismatch between certification state and signed summary status.

R803.12 rejects non-string signer identity, algorithm and signature without reporting a pass.
R803.13 checks the missing Arrow dependency through the public adapter and names the declared extra.
R803.14 submits a mutated engine profile with a below-threshold value and requires refusal before it reaches the caller.

### Stalled MCP cursor (SCION-SOURCE-INGEST-R004.50)

`tests/test_mcp_cursor_refusal.py` enters both shared adapter paths through the sync worker. It checks the accepted checkpoint and retry after a repeated cursor, error redaction, and an explicit provider end.
R004.40 exercises cyclic and malformed continuation tokens and a bounded history, preserving accepted pages while refusing the offending page.

R004.41 validates durable status and cursor identity and refuses malformed checkpoints before source fetch.

R004.42 refuses malformed durable sequence values before SourceIngest submission, while retaining legacy absence and valid sequence advancement.

R004.43 mutates the caller checkpoint during dispatch. The receipt still binds the sent snapshot.

R004.51 refuses a custom transport status for another connector or stream before SourceIngest submission.
R004.44 conflicts on a cursor-bearing submission and checks that the page is not retried against a changed checkpoint.
R004.45 interrupts a chunked single-stream page. Earlier chunks keep the old cursor; a completed page advances it.
R004.46 refuses split document pages before either stream commits. Entity-only sync still runs with the same binding setup.

R004.47 refuses an accepted checkpoint that names another stream through the generated status channel.

R004.48 checks conflict refusal on terminal pages and intermediate chunks while a competing writer advances the cursor.

R004.49 denies a best-effort page and confirms that sync does not fetch its continuation.
R012.7 tests bounded platform contract primitives and structural continuation binding. Authentication, continuation integrity, equivalence certification, and served behavior remain open.

R004.52 submits a non-page write after a paged checkpoint and confirms the prior cursor survives.

### Offline workspace reader floor

`SCION-SOURCE-INGEST-R005.56`: `tests/test_workspace_reader.py` exercises the read-only MCP tool with local text, transcript, PDF, DOCX and XLSX fixtures, content identity and per-file refusals. It checks bounded overlapping reads and reports timeouts. It does not prove certification or graph ingestion.

`SCION-SOURCE-INGEST-R005.57`: `tests/test_workspace_reader.py` checks that a real active worker process exits after caller cancellation and after a deadline. It also checks overlapping reads and the per-request concurrency bound.

`SCION-SOURCE-INGEST-R004.53`: `tests/test_source_sync_budgets.py` covers invalid limits, stalled page and retry calls, whole-page record budgets and accepted progress. `tests/test_for_each.py` covers immediate fan-out refusal. `tests/test_source_sync_budgets_served.py` checks a real MCP timeout with graph-backed progress.

## Row proof index

Rows that carry no pytest spec marker are proven by the test named in their own requirements row.

| Row | Proof |
|---|---|
| `SCION-SOURCE-INGEST-R005.2` | `tests/test_paper_contract.py::test_dedup_partial_failure_quota_download_and_metadata_fallback`, `tests/test_paper_source_served.py::test_served_search_download_and_sync` |
| `SCION-SOURCE-INGEST-R005.3` | `tests/test_paper_source_served.py::test_served_search_download_and_sync` |
| `SCION-SOURCE-INGEST-R005.4` | `tests/test_paper_document_stream_errors.py::test_every_refusal_class_has_no_unauthorized_effect` |
| `SCION-SOURCE-INGEST-R005.5` | `tests/test_paper_contract.py::test_provenance_conflicts_redaction_and_identity_stable_across_retries`, `tests/test_paper_contract.py::test_provenance_conflicts_redaction_and_identity_stable_across_retries` |
| `SCION-SOURCE-INGEST-R005.6` | `tests/test_paper_source_served.py::test_served_search_download_and_sync` |
| `SCION-SOURCE-INGEST-R011.1` | `tests/runner/test_ingest_worker.py::test_fake_engine_grants_three_slots_on_sixteen_cores_and_worker_runs_three`, `tests/runner/test_ingest_worker_served.py::test_worker_runs_the_slots_the_engine_grants` (planned) |
| `SCION-SOURCE-INGEST-R005.25` | `tests/runner/test_paper_intake.py::test_job_and_receipt_models_are_strict` |
| `SCION-SOURCE-INGEST-R005.26` | `tests/runner/test_paper_intake.py::test_cycle_dedup_and_restart_boundary` |
| `SCION-SOURCE-INGEST-R005.27` | `tests/test_scheduled_job_served.py::test_scheduler_firing_reaches_worker_and_links_receipt` |
| `SCION-SOURCE-INGEST-R005.28` | `tests/runner/test_paper_intake.py::test_boundary_and_producer_failures_are_typed` |
| `SCION-SOURCE-INGEST-R005.29` | `tests/runner/test_paper_intake.py::test_receipt_identity_is_stable_and_redacted` |
| `SCION-SOURCE-INGEST-R005.30` | `tests/test_scheduled_job_served.py::test_six_hour_cycle_admits_and_ingests` |
| `SCION-SOURCE-INGEST-R005.31` | `tests/test_paper_contract.py::test_record_binds_provenance_edges_and_identity_bounds`, `tests/test_paper_contract.py::test_record_binds_provenance_edges_and_identity_bounds` |
| `SCION-SOURCE-INGEST-R005.32` | `tests/test_paper_contract.py::test_edges_refusals_and_mixed_outcomes` |
| `SCION-SOURCE-INGEST-R005.33` | `tests/test_citation_extraction_served.py::test_connector_papers_reach_source_ingest` |
| `SCION-SOURCE-INGEST-R005.34` | `tests/test_paper_contract.py::test_identity_and_provenance_refusals_are_per_paper` |
| `SCION-SOURCE-INGEST-R005.35` | `tests/test_paper_contract.py::test_field_provenance_and_edge_binding`, `tests/test_paper_contract.py::test_field_provenance_and_edge_binding` |
| `SCION-SOURCE-INGEST-R005.36` | `tests/test_citation_extraction_served.py::test_paper_facts_and_edges` |
| `SCION-SOURCE-INGEST-R004.13` | `tests/test_repository_models.py::test_index_state_sequence_is_monotonic_and_strict`, `tests/test_repository_models.py::test_index_state_sequence_is_monotonic_and_strict` |
| `SCION-SOURCE-INGEST-R004.14` | `tests/test_repository_delta_index.py::test_delta_reads_only_changed_files`, `tests/test_incremental_index_served.py::test_delta_semantics_and_memory` |
| `SCION-SOURCE-INGEST-R004.15` | `tests/test_repository_delta_index.py::test_state_flows_worker_to_adapter` |
| `SCION-SOURCE-INGEST-R004.16` | `tests/test_repository_delta_index.py::test_refusals_isolate_one_file_and_require_release` |
| `SCION-SOURCE-INGEST-R004.17` | `tests/test_repository_delta_index.py::test_page_evidence_attributes_memory_and_files`, `tests/test_repository_delta_index.py::test_page_evidence_attributes_memory_and_files` |
| `SCION-SOURCE-INGEST-R004.18` | `tests/test_incremental_index_served.py::test_delta_semantics_and_memory` |
| `SCION-SOURCE-INGEST-R013.1` | `tests/test_harness_manifest.py::test_manifest_rejects_duplicates_unknown_versions_missing_owners_and_unbound_operations` |
| `SCION-SOURCE-INGEST-R013.2` | `tests/test_harness_sessions.py::test_full_coverage_dedup_restart_and_per_source_progress` |
| `SCION-SOURCE-INGEST-R013.3` | `tests/test_harness_sessions.py::test_adapter_calls_operation_then_index_once_per_page`, `tests/test_harness_sessions.py::test_index_refuses_naming_the_method_while_the_pin_lacks_it` |
| `SCION-SOURCE-INGEST-R013.4` | `tests/test_harness_sessions.py::test_refusals_make_zero_denied_calls_and_keep_cursors` |
| `SCION-SOURCE-INGEST-R013.5` | `tests/test_harness_sessions.py::test_receipts_survive_restart_and_cover_every_entry` |
| `SCION-SOURCE-INGEST-R013.6` | `tests/test_harness_sessions_served.py::test_full_manifest_sync_index_and_readback` |
| `SCION-SOURCE-INGEST-R014.1` | `tests/test_meeting_models.py::test_models_are_closed_and_validate_identity_and_bounds` |
| `SCION-SOURCE-INGEST-R014.2` | `tests/test_meeting_client.py::test_replay_conflict_correction_and_finalize` |
| `SCION-SOURCE-INGEST-R014.3` | `tests/test_meeting_tools_served.py::test_tools_registered_and_dispatched_over_mcp` |
| `SCION-SOURCE-INGEST-R014.4` | `tests/test_meeting_client.py::test_refusal_codes_precede_effects` |
| `SCION-SOURCE-INGEST-R014.5` | `tests/test_meeting_client.py::test_evidence_has_digests_only_and_matches_engine_readback`, `tests/test_meeting_client.py::test_evidence_has_digests_only_and_matches_engine_readback` |
| `SCION-SOURCE-INGEST-R014.6` | `tests/test_meeting_transcript_served.py::test_partial_correction_complete_finalize_receipt_then_summary` |
| `SCION-SOURCE-INGEST-R015.1` | `tests/test_paper_maintenance.py::test_order_and_receipt_models_reject_invalid_bounds`, `tests/test_paper_maintenance_served.py::test_order_withdraws_candidates_and_refuses_unsafe_orders` |
| `SCION-SOURCE-INGEST-R015.2` | `tests/test_paper_maintenance.py::test_execution_builds_one_delta_batch_with_reasoned_withdrawals` |
| `SCION-SOURCE-INGEST-R015.3` | `tests/test_paper_maintenance_tool.py::test_tool_registered_with_destructive_hint_and_no_scheduler` |
| `SCION-SOURCE-INGEST-R015.4` | `tests/test_paper_maintenance.py::test_each_refusal_submits_nothing` |
| `SCION-SOURCE-INGEST-R015.5` | `tests/test_paper_maintenance.py::test_receipt_binds_order_and_engine_receipt_without_internals` |
| `SCION-SOURCE-INGEST-R015.6` | `tests/test_paper_maintenance_served.py::test_order_withdraws_candidates_and_refuses_unsafe_orders` |
| `SCION-SOURCE-INGEST-R016.1` | `tests/test_media_tags.py::test_producer_and_tag_models_reject_invalid_shapes`, `tests/test_media_vision_served.py::test_image_inference_and_attachment` |
| `SCION-SOURCE-INGEST-R016.2` | `tests/test_media_tags.py::test_tag_set_is_stable_sorted_and_bounded` |
| `SCION-SOURCE-INGEST-R016.3` | `tests/test_media_tags.py::test_sync_maps_tags_with_media_access` |
| `SCION-SOURCE-INGEST-R016.4` | `tests/test_media_tags.py::test_each_refusal_attaches_nothing` |
| `SCION-SOURCE-INGEST-R016.5` | `tests/test_media_tags.py::test_records_bind_producer_revision_and_input_digest` |
| `SCION-SOURCE-INGEST-R016.6` | `tests/test_media_vision_served.py::test_image_inference_and_attachment` |
| `SCION-SOURCE-INGEST-R005.41` | `tests/test_stream_source_served.py::test_offset_commits_after_accepted_checkpoint` |
| `SCION-SOURCE-INGEST-R007.1` | `tests/conformance/test_drift_hold.py::test_checkpoint_held_on_engine_quarantine` (planned) |
| `SCION-SOURCE-INGEST-R017.7` | `tests/test_ingest_contract_binding.py::test_binding_without_a_contract_is_refused`, `tests/test_ingest_contract_binding.py::test_binding_without_a_contract_is_refused` |
| `SCION-SOURCE-INGEST-R903.1` | `tests/test_raw_source.py::test_models_round_trip_and_reject_invalid_offsets` |
| `SCION-SOURCE-INGEST-R903.2` | `tests/test_raw_source.py::test_search_span_check_and_ceiling_on_an_unindexed_fixture` |
| `SCION-SOURCE-INGEST-R903.3` | `tests/test_raw_source_tools.py::test_tools_registered_read_only_and_suite_rejects_an_indexed_only_fixture` |
| `SCION-SOURCE-INGEST-R903.4` | `tests/test_raw_source.py::test_each_refusal_reads_nothing_past_the_limit` |
| `SCION-SOURCE-INGEST-R903.5` | `tests/test_raw_source.py::test_responses_carry_revision_and_measured_scan` |
| `SCION-SOURCE-INGEST-R903.6` | `tests/test_raw_source_served.py::test_unindexed_corpus_search_span_check_and_ceiling` |
| `SCION-SOURCE-INGEST-R904` | `tests/test_paper_admission_served.py::test_claims_ingested_only_for_the_admitted_paper` |
| `SCION-SOURCE-INGEST-R905` | `tests/test_sql_profile.py::test_profile_round_trips_and_every_field_is_filled`, `tests/test_sql_profile_served.py::test_profile_reaches_embedding_admission` |
| `SCION-SOURCE-INGEST-R906` | `tests/data_prep/test_declaration_gate.py::test_undeclared_field_is_refused` |
| `SCION-SOURCE-INGEST-R907` | `tests/test_source_sync.py::test_sync_stream_enqueues_jobs_and_backs_off` |
| `SCION-SOURCE-INGEST-R908` | `tests/runner/test_ocr_fragments.py::test_image_record_sends_region_fragments` |
| `SCION-SOURCE-INGEST-R909` | `tests/test_graph_discovery_probe.py::test_probe_bounds_and_unapproved_mapping_refusal` |
| `SCION-SOURCE-INGEST-R910` | `tests/source_connectors/test_universal_mssql_tls.py::test_mssql_read_trusts_profile_ca_through_the_driver_environment` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R910.1` | `tests/source_connectors/test_universal_mssql_tls.py::test_profile_ca_becomes_driver_trust_and_conflicts_refuse` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R910.2` | `tests/source_connectors/test_universal_mssql_tls.py::test_trust_cleanup_runs_after_the_mssql_connect` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R910.3` | `tests/source_connectors/test_universal_mssql_tls.py::test_mssql_read_trusts_profile_ca_through_the_driver_environment` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R911` | `tests/transports/test_graphql_driver_binding_served.py::test_registered_graphql_transport_runs_one_bounded_read_only_query` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R911.1` | `tests/transports/test_graphql_driver_binding.py::test_graphql_query_registration_exports_the_client_and_refuses_mutations` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R911.2` | `tests/transports/test_graphql_driver_binding_served.py::test_registered_graphql_transport_runs_one_bounded_read_only_query` | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R921` | `tests/source_ingest/test_ontology_extraction_served.py::test_worker_records_each_batch_body_it_sends` (planned) | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R921.1` | `tests/source_ingest/test_ontology_extraction.py::test_prompt_holds_the_slice_only_and_batch_carries_provenance` | The prompt holds the labels, comments and shape constraints read from the engine's slice classes and properties, and the unit's atom text; only the fact citing a span inside a served atom is sent; an empty unit refuses `EXTRACTION_UNIT_EMPTY`. `tests/source_ingest/test_ontology_extraction.py::test_the_engine_slice_and_sample_answers_decode_field_for_field` decodes a slice and a sample copied field for field from the engine types. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R921.3` | `tests/source_ingest/test_ontology_extraction.py::test_claimed_job_sends_facts_with_atom_and_span_and_does_not_resend_a_refusal` (planned) | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R921.6` | `tests/source_ingest/test_ontology_extraction_served.py::test_worker_records_each_batch_body_it_sends` (planned) | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R921.7` | `tests/source_ingest/test_unit_text_read.py::test_the_unit_text_is_the_chunk_node_text` | The chunk node's text answers as the unit's one atom, and `UnitText.from_engine` reads it; an absent node, a blank text and an unknown id answer no atom. |
| `SCION-SOURCE-INGEST-R921.8` | `tests/source_ingest/test_medulla_ingest_engine.py::test_a_claim_answers_none_or_the_envelope_job` | The adapter is an `IngestEngine`; each call sends the exact served method and params: a claim answers `None` or the envelope job, each ack outcome is spelled as the engine reads it, the slice is asked with the unit's text, the sample with the scope container, the receipt from the `Document` node, and `source_ingest` answers its receipt. | A refusal code raises `EngineRefusal`, a unit with no text refuses `EXTRACTION_UNIT_EMPTY` before the slice, and a method the client lacks raises `EngineMethodUnavailable`. |
| `SCION-SOURCE-INGEST-R922` | `tests/source_ingest/test_derived_fragments.py::test_each_listed_unit_becomes_one_derived_item` (planned) | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R922.2` | `tests/source_ingest/test_derived_fragments.py::test_each_listed_unit_becomes_one_derived_item` (planned) | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R923` | `tests/source_ingest/test_ontology_induction.py::test_worker_reads_the_sample_and_sends_a_proposal_with_its_sample_id` (planned) | The result the row states holds. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R923.1` | `tests/source_ingest/test_ontology_induction.py::test_worker_reads_the_sample_and_sends_a_proposal_with_its_sample_id` (planned) | The prompt holds the engine sample's identity, strata and units, and the proposals batch names its `sample_id`. | Each refusal the row states is returned. |
| `SCION-SOURCE-INGEST-R924` | `tests/source_ingest/test_robotics_edge_adapter.py::test_a_batch_carries_the_identity_and_sequence_and_a_resend_is_idempotent` (planned) | The batch carries the device identity receipt and the per-device sequence number, the digest is the SHA-256 of the canonical batch bytes, and a resend of the same digest submits nothing new. | Each refusal the row states is returned. |
## Geospatial live-feed acceptance

The module is `tests/test_geospatial_records.py`; its cases bind `SCION-SOURCE-INGEST-R018` and `SCION-SOURCE-INGEST-R018.1`.

| ID | Setup | Required assertion |
|---|---|---|
| SI-21 | A fix normalized from a source position report | Exactly one WGS84 latitude and longitude in range and one timezone-aware observed time; out-of-range coordinates, a naive time and an unknown estimate kind refuse. |
| SI-22 | An event, an asset and a coverage record from family sources | The event names where it occurred and carries at most one magnitude; the asset carries at most one mark, operator and base; the coverage record names its camera and its estimate method. |
| SI-23 | An estimate kind and an `ontology_class` hint | The kind takes exactly `observed`, `estimated` or `derived`; a hint outside the geospatial vocabulary — including the city space — refuses at the SDK boundary. |
| SI-24 | A person-shaped field on any family record | The record refuses it at construction: no family record carries a natural person as subject. |

## Failure modes

The matrix covers the rows a change adds or edits. A cell names the covering row or gives the reason it does not apply.

| Row | Invalid input | Missing dependency | Concurrency or race | Partial failure | Retry and idempotency | Timeout or limit | Authz boundary | Upgrade, migration, rollback |
|---|---|---|---|---|---|---|---|---|
| `SCION-SOURCE-INGEST-R921.1` | `SCION-SOURCE-INGEST-R921.1` (a slice entry without an iri and label, or a non-list classes or properties value, refuses `ONTOLOGY_NOT_ADMITTED`; a fact outside a served atom is not sent) | `SCION-SOURCE-INGEST-R921.1` (a unit with no served atom refuses `EXTRACTION_UNIT_EMPTY` before the model) | n/a: one unit per call; the worker holds no shared state | n/a: one batch per unit; a refused batch writes nothing | `SCION-SOURCE-INGEST-R921.3` (a refused batch is never resent unchanged) | n/a: the engine bounds the slice by `max_classes` | n/a: the batch runs under the worker's tenant graph, which the engine enforces | n/a: the decoder reads the engine's current slice type only |
| `SCION-SOURCE-INGEST-R923.1` | `SCION-SOURCE-INGEST-R923.1` (a sample without a `sample_id`, or with a non-list `units` or `strata`, is `SAMPLE_UNKNOWN`; a unit without an atom id or text is skipped) | `SCION-SOURCE-INGEST-R923.1` (an unknown sample is `SAMPLE_UNKNOWN`) | n/a: one sample per call; the worker holds no shared state | n/a: one batch per sample; a refused batch writes nothing | `SCION-SOURCE-INGEST-R923.1` (a refused batch is never resent unchanged) | n/a: the engine bounds the sample by `max_documents` and `max_units` | n/a: the batch runs under the worker's tenant graph, which the engine enforces | n/a: the decoder reads the engine's current sample type only |
| `SCION-SOURCE-INGEST-R921.7` | `SCION-SOURCE-INGEST-R921.7` (an absent, blank or unknown node answers no atom) | `SCION-SOURCE-INGEST-R921.1` (no atom refuses `EXTRACTION_UNIT_EMPTY` before the model) | n/a: one read of one node | n/a: the read writes nothing | n/a: a repeat read answers the same node | n/a: the engine client's request bound applies | `MEDULLA-INGEST-WORKER-R921.10` (a graph read under the worker's tenant scope) | n/a: the node read is an existing served method |
| `SCION-SOURCE-INGEST-R921.8` | `SCION-SOURCE-INGEST-R921.8` (an unknown ack outcome raises; an envelope that does not parse answers the task kind only) | `SCION-SOURCE-INGEST-R921.8` (a method the client lacks raises `EngineMethodUnavailable`; no served method reads unit bytes) | n/a: the engine leases each claimed task to one worker; the adapter holds no shared state | n/a: each call is one request; the worker acks only after the job body returned | n/a: the engine owns redelivery; a task without an ack redelivers after its lease | n/a: the lease is the engine grant's `lease_ms`; the engine client's request bound applies | n/a: every read and send runs under the worker's tenant graph, which the engine enforces | n/a: the methods missing from the released engine client raise the typed error until its next release |
| `SCION-SOURCE-INGEST-R924` | `SCION-SOURCE-INGEST-R924` (a page over 4 MiB or 500 records refuses `ROBOTICS_PAGE_OVERSIZE`; a batch without the device identity receipt refuses `ROBOTICS_DEVICE_IDENTITY_MISSING`; a wrong batch kind refuses `SOURCE_BATCH_KIND_MISMATCH`) | `SCION-SOURCE-INGEST-R924` (the source-adapter lifecycle of `SCION-SOURCE-INGEST-R001` owns the stages, the checkpoint and the idempotent submission the adapter rides) | n/a: one adapter instance serves one device; the sequence number is per-device and monotonic | n/a: a batch commits whole through the generated client; a refused page writes nothing and never advances the checkpoint | `SCION-SOURCE-INGEST-R924` (a resend of the same digest is idempotent; a gap resends from the checkpoint, never from memory) | `SCION-SOURCE-INGEST-R924` names the bounds: 4 MiB or 500 records per page; a full-queue answer is backpressure, never an unbounded accept | n/a: the batch runs under the worker's tenant graph, which the engine enforces | n/a: the adapter adds no engine-side type; the batch shape is the Records surface's own |
| `SCION-SOURCE-INGEST-R925.1` | n/a: malformed model content is refused by the toolchain pin before any theorem runs | n/a: the theorem has no row dependency; the rows it proves own their inputs | n/a: the model proves the property over the replay order; the live runner owns its concurrency | n/a: a failed theorem fails the run; nothing partial lands | SCION-SOURCE-INGEST-R925.1 (the replay is the idempotence subject itself) | n/a: the check budget is set by the engine's formal-verification family | n/a: a CI and test surface with no tenant scope | SCION-SOURCE-INGEST-R925.1 (a behaviour change stales the verdict through the content-hash binding) |
| `SCION-SOURCE-INGEST-R925.2` | n/a: malformed model content is refused by the toolchain pin before any theorem runs | n/a: the theorem has no row dependency; the rows it proves own their inputs | n/a: the model proves the property over the checkpoint write order | n/a: a failed theorem fails the run; nothing partial lands | n/a: the check is deterministic over the model content | n/a: the check budget is set by the engine's formal-verification family | n/a: a CI and test surface with no tenant scope | SCION-SOURCE-INGEST-R925.2 (a behaviour change stales the verdict through the content-hash binding) |

## Row test entries

- `SCION-SOURCE-INGEST-R925.1`: `tests/formal/test_sync_replay_idempotence.py::test_replay_applies_each_change_once` (planned): the theorem checks against the current model content; a planted duplicate application is rejected with FORMAL_CHECK_FAILED.
- `SCION-SOURCE-INGEST-R925.2`: `tests/formal/test_cursor_monotonicity.py::test_cursor_never_moves_backwards` (planned): the theorem checks against the current model content; a planted backwards cursor is rejected with FORMAL_CHECK_FAILED.
