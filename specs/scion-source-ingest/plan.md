# SCION-SOURCE-INGEST — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

This plan covers source sync: runner, drift quarantine, paper and repository sources, and adapter migration through the generated `SourceIngest` client. It reuses the existing owners named under Project Structure and adds no parallel store or cursor; the graph service stays the only authority for commits and checkpoints.

## Technical Context

- **Language/Version**: Python 3.14 (floor 3.12)
- **Primary Dependencies**: the generated engine client, `httpx`-based governed HTTP support in `scion_sdk`
- **Storage**: N/A (the graph service owns durable state)
- **Testing**: pytest under `tests/`, proof levels as named per row
- **Target Platform**: Linux, library consumed by connectors and arbora
- **Project Type**: library
- **Performance Goals**: N/A (bounded by per-row limits)
- **Constraints**: no semantic store or competing cursor in the SDK; hard cutover, no shims
- **Scale/Scope**: the rows in requirements.md

## Constitution Check

- Specs first, current state only: pass; rows are the requirement authority.
- Reuse before new code: pass; existing seams are listed below.
- No duplicate implementation across repos: pass; cross-owner behaviour is linked by row ID.

## Project Structure

Existing: `scion_sdk/runner/`, `scion_sdk/ports/source_adapter.py`, `scion_sdk/sinks/`, `scion_sdk/adapters/`. New paths are named per row in requirements.md.

## Phase 0: Research

No unknowns; the design below records the findings per row.

## Phase 1: Design

- **Owner:** This spec family: each filed row names the new module that implements it (`scion_sdk/runner/ontology_extraction.py`, `scion_sdk/runner/derived_fragments.py`, `scion_sdk/runner/ontology_induction.py`); no row hands its rule to another spec.
- **Cohesion:** One worker path from claimed job to sent batch: read the admitted slice or sample, call an injected model callable, send one `SourceIngest` batch of the right kind.
- **Dependency direction:** the worker modules depend on the engine client and `scion_sdk/runner/*`; the engine never imports the SDK, and the model callable is injected so no module names a model.
- **Interface depth:** Shallow: each module exposes one public function (`extract_facts`, `send_derived`, `induce`) and tests reach the rule only through them or through `ConnectorWorker.run_once`.
- **Special cases:** A refused batch is never resent unchanged; a fact without a span is never sent; a derived item without model provenance is never sent.
- **State:** The worker keeps no state beyond the existing checkpoint; a replayed job sends identical batch bodies.
- **Environment:** The modules carry no credentials or host data; the recorded batches hold none.

The design sections below are the architecture, data flow and failure modes for each row group.


1. Define normalized stream/manifest identity and checkpoint invariants in existing manifest and runner types. Keep generated `SourceCheckpoint` as the sole cursor type.
2. Add deterministic drift classification before the sink call and a typed quarantine report. Separate pure classification from I/O so adversarial fixtures run offline.
3. Route every accepted page and deletion reconciliation through generated SourceIngest operations with idempotent retries. Treat uncertain replies as a checkpoint read, not an automatic advance.
4. Port representative enterprise, document/session/feed, and vendor enrichment adapters in small slices using existing SDK ports and presets. Preserve provider license, paging, and rate limits in vendor adapters.
5. Add candidate-repair handoff as a proposal only. Activate only after graph-owned validation, shadow ingest, explicit approval, and restart proof.

Each change carries focused unit/contract tests. A final opt-in integration job runs against a provisioned graph instance and reports exact receipts.

R004.33 treats a successfully fetched empty advancing page as a checkpoint-only
delta. The accepted checkpoint must be durable before fetching the next page.
An empty terminal page keeps the prior cursor. A nonempty page that maps to no
records fails rather than silently advancing or reporting an empty success.
Page, batch and record limits must be positive integers; invalid limits refuse
before source reads or submissions.

### Ingest worker (SCION-SOURCE-INGEST-R010, R011)

The worker runs a thin loop. It asks the engine for admission, lane floors and
routing. It claims and executes with the existing source-effect runners, then
acks and commits. It owns no scheduling policy, so lane or priority changes
belong to the engine. The command refuses to start when task-queue methods are
missing.


### Paper-provider sources (SCION-SOURCE-INGEST-R005)

Data flow: authenticated connector `tools/call` -> shared paper contract -> provider adapters -> governed HTTP -> normalized results or document receipt.
Ingestion flow: `connector-sync --once` -> certified MCP session -> provider stream -> generated SourceIngest -> accepted checkpoint.

Existing code: `McpToolSourceAdapter.discover` at `scion_sdk/adapters/mcp_tool.py:107` verifies the live schema pin.
Its `extract` at line 118 calls the connector tool and maps records into generated source types.
`ConnectorWorker._sync` at `scion_sdk/runner/worker.py:180` calls the existing sync lifecycle.
The command entry point is `scion_sdk/runner/cli.py:153`.
`fetch_page` at `scion_sdk/adapters/web_fetch.py:102` fetches HTML through governed HTTP and extracts page metadata.
`WebFetchSourceAdapter.extract` at line 182 supplies checkpointed URL pages.
`build_http_client` at `scion_sdk/http/client.py:288` supplies transport and TLS policy.

Reachable today: no. The MCP and web-fetch paths are reachable, but no shared paper-provider contract is present.
The web-fetch helper returns normalized HTML or `None`; it does not supply complete binary downloads or typed provider failures.
Reuse HTTP construction, source types, schema certification and sync paging. Do not route paper downloads through HTML text normalization.
Add the shared provider contract and bounded document transfer to the existing adapter package.
Each connector supplies provider-specific search, cursor handling and document offers, then registers the served operations with the SDK.
No paper-serving connector registration is established by this specification; that caller wiring remains required for acceptance.

The `exact_identity` rule groups matching normalized DOI and revision pairs, or explicit canonical aliases supplied by a provider.
Normalize a DOI by removing its URI prefix and case-folding. Preserve the original identifier as provenance.
Otherwise use the provider and its stable record ID; never merge on a similar title alone.
Different known revisions remain distinct. An unknown revision does not establish equality with a known revision.
Sort merged results by canonical identity for replayable output; ranking and semantic equivalence remain outside the SDK.
The `declared_precedence` rule selects nonempty fields by configured provider order, independent of response arrival.
Retain alternate conflicting values and their sources. A missing field remains null unless a document parser extracts it.
The `content_fallback` rule uses deterministic local parsing only for missing fields.
Store parser identity, document digest and page or section location with each extracted value.
A parse failure remains visible and never fabricates metadata or erases a valid provider value.

The `bounded_provider_query` defaults are eight providers, 100 records per provider page and a 60-second request deadline.
An authorized configuration may lower or replace these limits. Continuation binds query digest, provider set and schema version.
A successful provider can return zero records; a failed provider must return a failure report.
At least one successful provider plus a failure yields `partial`; no successful provider yields `failed`.
Use separate provider streams for ingestion so healthy accepted pages do not advance a failed provider's cursor.
Partial search results are never authoritative deletion snapshots. Preserve the existing generated SourceCheckpoint authority in EG.

The `provider_quota` rule requires declared request and concurrency limits before any provider call.
Search, retries and downloads share the provider's credential-scoped quota gate.
Honor provider Retry-After delays; never retry earlier than both the declared quota and provider delay permit.
Default to two read retries within the request deadline. If a delay exceeds that deadline, report `rate_limited` with retry timing.
Quota allocation must cover all concurrent callers sharing those credentials; unavailable shared quota enforcement refuses the provider call.
The SDK enforces supplied limits; it does not choose routing, admission policy or a retry schedule beyond those bounds.

The `complete_document` default caps a document at 50 MiB, with a 30-second transfer deadline.
Stream bounded chunks to a temporary file inside the authorized tenant storage root; do not buffer the entire body.
Recheck destination policy for redirects and refuse traversal, symlink escape or credentials sent to an unapproved host.
Require declared PDF or HTML media, valid content structure and a complete transfer; reject login pages and truncated bodies.
Compare advertised length and checksum when present, compute SHA256, then atomically install the file under a digest-derived name.
A server without Content-Length is valid only after clean transfer completion and format validation within the byte cap.
Retain the complete original document bytes; metadata extraction must not replace them.
Repeated identical bytes reuse the same tenant-scoped artifact after digest verification.
Changed bytes produce a different receipt and never overwrite an existing digest artifact.
Failure or cancellation removes temporary files and returns a typed reason without a complete artifact reference.
Local artifact storage is authorized source material, not a graph cursor or semantic authority.

Decision: extend R005 and reuse certified MCP source ingestion for provider streams.
Rejected alternative: a separate scholarly search runtime with its own graph store, checkpoint authority and ungoverned downloader.
Cross-repository rows: SCION-SOURCE-INGEST-R001 owns receipt-bound checkpoints; SCION-CONNECTOR-CONTROL-R021 owns declared source access contracts.
Connector packages own provider API bindings. EG's SourceIngest contract owns durable acceptance and graph interpretation.
Arbora supplies authenticated hosting and operator-approved limits. AU consumes results without selecting providers or creating approval policy.
References: no research-paper derivation is claimed for this contract.


### Platform backend fallback (SCION-SOURCE-INGEST-R012)

Data flow: authenticated connector tools/call -> registered handler -> dispatch_async -> shared fallback client -> governed backend HTTP -> typed result.
SDK selects equivalent adapters mechanically under connector policy; it never chooses the user's goal, semantic query or admission policy.
Arbora authentication and authorization remain prerequisites. Connector packages own platform APIs and credential references; EG owns decisions and durable records.
R005.1 through R005.6 aggregate independent paper providers. R012 stops at one valid equivalent backend and does not aggregate their results.

The new closed `PlatformCapability` fields are platform_id, channel_id, operation, schema_revision, policy_revision, required_scope and backends.
Operation is `read` or `search`; separate entries are mandatory when one backend supports only one operation.
Each BackendPolicy contains backend_id, certified adapter identity/version, `enabled`, auth_mode, credential_ref, allowed_destinations, equivalence_contract and quota_group.
Auth_mode is public or credential; only declared public access permits a null credential_ref. Caller scope remains mandatory.
It also contains max_attempts, timeout_ms, retry_policy and output_schema_digest; list order is authoritative.
Equivalence binds the same platform, resource visibility, account scope, query semantics and output contract.
A backend offering only public data cannot replace an authenticated private read or silently narrow its coverage.
Installed software or a reachable port alone does not establish an available capability.

PlatformRequest carries request_id, authenticated tenant/principal/connector binding, platform_id, channel_id, operation, target, query, continuation, limit and deadline.
Exactly target for read or query for search is required. Reject unknown fields and invalid or excessive limits before any backend dispatch.
Continuation, when present, binds tenant, query digest, backend, policy revision and output schema; it cannot migrate to a different backend.
Pin each request's policy snapshot. A concurrent policy update applies to the next request and never changes an in-flight chain.
PlatformResult contains request_id, request_digest, outcome, reason, records, continuation, selected_backend, attempts, skipped_backends, channel_status and provenance.
Outcome is `ok` or `refused`; a refusal has a required reason, no records and no successful continuation.
Attempt fields are sequence, backend_id, attempt_number, outcome, reason, started_at, elapsed_ms, retry_after_ms and response_digest.
Transient reasons are `connection_failed`, `timeout` and `upstream_unavailable`.
Terminal reasons are `rate_limited`, `unauthorized`, `egress_denied`, `trust_failed`, `invalid_response`, `not_found` and `cancelled`.
Success has a null reason. HTTP status is optional numeric evidence; omit raw error bodies.
An attempt outcome is `ok`, `failed` or `cancelled`; record one entry per actual outbound attempt, including lower-level retries.
Skipped backend configuration is reported separately with a reason; it must never appear as an attempted network call.
Selected_backend is the successful backend, or null on refusal. No cached success may be presented as the current request's backend.

The `ordered_equivalent_fallback` rule starts with the first eligible backend and preserves list order.
Eligibility requires declared capability, active configuration, certification, the declared authentication mode, matching authority and an approved destination.
An empty eligible list returns no_backend; an unknown platform or operation returns unsupported_capability without network activity.
Request-level authorization failure returns unauthorized before selecting any backend.
Missing backend configuration is visible, but missing or denied caller authority cannot be bypassed by selecting another backend.
Default bounds are four backends, two attempts per backend, eight total attempts, ten seconds per attempt and thirty seconds overall.
Default result bounds are 100 records and one MiB of response bytes; an admitted configuration may lower these ceilings.
Validate every configured bound. The outer remaining deadline limits connect, transfer, parsing, quota waiting, backoff and all retries.
Use the existing RetryPolicy for idempotent reads; pass its actual attempts into the outer budget rather than nesting hidden retries.
Only transport connection failures, timeouts and HTTP 408 or 5xx permit the next declared equivalent backend.
HTTP 429 honors Retry-After within the remaining budget; exhausted waiting returns rate_limited and does not switch credentials or quota groups.
HTTP 401/403, egress denial, certificate failure, malformed output and authoritative not-found stop the chain with the matching typed refusal.
An empty, valid search response is success. Empty required read content is invalid_response, not a synthetic successful document.
If all attempted eligible backends fail transiently, return chain_exhausted with their complete ordered history.
Deadline expiry returns deadline_exceeded; cancellation stops outstanding work and forbids subsequent backend attempts.
No fallback crosses into write operations, login automation, browser interaction or native device effects.

ChannelStatus contains platform_id, channel_id, operation, policy_revision, selected_backend, health, backend_states, observed_at and expires_at.
Health is unknown before observation, healthy for first-choice success, degraded for fallback success, and unavailable for observed total failure.
Each backend state distinguishes untested, disabled, unconfigured, healthy and failed, with its latest safe reason and observation time.
Caller refusals do not change backend health; only authorized observations do.
Status snapshots are scoped by tenant, connector, account authority and capability; they never authorize a later request.
The default status lifetime is sixty seconds. Expired observations become unknown and expose the previous timestamp without claiming current health.
The registered status action returns these observations without probing or changing configuration; active probes require a separately admitted read.
Status must derive from actual calls or declared probes. Preserve unsupported entries rather than implying uniform platform support.
Read results retain source identity, backend, retrieval time, content digest and declared coverage alongside each returned record.
An identical read retry retains request identity but may observe changed content. It guarantees neither durable effects nor unchanged content.
Existing SourceIngest owns accepted records and checkpoints. A refused read must not be mapped to an empty accepted page or deletion snapshot.

Production call sites: register_tool_surface at mcp/tool_surface.py:164 installs connector registrars; it does not itself implement fallback.
`dispatch_async` at `scion_sdk/mcp/action_dispatch.py:218` invokes the resolved method through `invoke_client_method`. It currently returns that method's result.
McpToolSourceAdapter.extract at adapters/mcp_tool.py:173 receives session.call_tool results at line 197 before record mapping.
Its pinned tool schema and raw-record mapping must preserve successful records and reject a PlatformResult refusal before page construction.
ConnectorWorker._sync at runner/worker.py:180 remains the ingestion caller; no new runner or checkpoint store is needed.
`fetch_page` at `scion_sdk/adapters/web_fetch.py:102` is a governed read backend. It collapses HTTP and empty-content failures to None.
Extend that adapter boundary with typed outcomes rather than guessing a reason from None or duplicating its HTTP implementation.
Reuse `build_http_client` at `scion_sdk/http/client.py:288` for HTTP. Compose `RetryPolicy` at `scion_sdk/http/retry.py:71` for retries.
Add shared platform models and fallback composition under `scion_sdk/adapters`. Register connector-owned read/search/status methods through existing registrars.
The authenticated MCP client receives PlatformResult; the source adapter consumes it only after success and schema validation.
Reachable today: generic dispatch and one web reader exist. Platform inventory, equivalent-backend fallback, status composition and refusal mapping are missing.
All R012 rows require actual connector registration and served acceptance.

Decision: reuse the SDK dispatcher, governed HTTP, certification and SourceAdapter boundary.
Rejected alternative: a separate routing service that selects semantic actions or introduces another health authority and ingestion store.
Operational status is bounded observation; it is neither EG knowledge nor an authorization decision.
References: the source motivates ordered per-channel backends and observed status.

### Source contract extension design

The six contracts extend R001, R004, R005 and R006 without replacing any original acceptance.
Each six-child sequence orders Model, Behavior, Wiring, Refusal, Evidence and Hot-path proof.
Implementations and served acceptance for these extensions are absent. Existing receipts establish only their original scopes.
No new durable store, semantic planner, authorization service or scheduler is introduced.

### Shared production attachments and authority

Component: Source ingestion
Depends-on: SCION-GOVERNED-WRITEBACK-R001, SCION-CONNECTOR-CONTROL-R021
Depends-on: [Source ingestion authority](https://github.com/Knuckles-Team/medulla/blob/fe6982b29d0b60ad2a10092c959c238eeb74e919/specs/repository-index-and-ingestion/requirements.md)
Depends-on: [Approved query execution](https://github.com/Knuckles-Team/medulla/blob/fe6982b29d0b60ad2a10092c959c238eeb74e919/specs/federated-query-and-reasoning/requirements.md)
Code: `../../scion_sdk/runner/worker.py:151` `../../scion_sdk/runner/syncing.py:226`
Code: `../../scion_sdk/mcp/action_dispatch.py:218` `../../scion_sdk/ports/source_adapter.py:22`

```mermaid
flowchart LR
    Caller[Authenticated caller] --> Registry[Connector tool registration]
    Registry --> Dispatch[SDK dispatch_async]
    Dispatch --> Source[Connector source method]
    Source --> Backend[Database / node / local file / enterprise API]
    Runner[connector-sync worker] --> Adapter[Certified SourceAdapter]
    Adapter --> Source
    Adapter --> Sync[sync_stream receipt validation]
    Sync --> EG[Generated SourceIngest]
    EG --> Progress[Durable checkpoint]
    Progress --> Runner
```

Data flow: connector tools/call -> register_tool_surface -> dispatch_async -> connector-owned source method -> typed adapter -> generated ingestion.
The ingestion entry is connector-sync --once at `scion_sdk/runner/cli.py:153`.
ConnectorWorker._sync at `scion_sdk/runner/worker.py:180` calls sync_stream at `scion_sdk/runner/syncing.py:200`.
sync_stream reads source_status before extraction and submits each page through commit_page at line 106.
MedullaSink at `scion_sdk/sinks/medulla.py:89` bridges the generated source contract.
SourceAdapter at `scion_sdk/ports/source_adapter.py:22` remains the common discovery, extraction and reconciliation interface.
Connector registrars attach tools through `scion_sdk/mcp/tool_surface.py:164`.
Their handlers use dispatch_async at `scion_sdk/mcp/action_dispatch.py:218`.
McpToolSourceAdapter.extract at `scion_sdk/adapters/mcp_tool.py:173` calls the source tool before mapping records.
The implementations must preserve typed refusals across that boundary instead of mapping them into empty successful pages.
Arbora offers authenticated hosting and admission. AU consumes typed results and runs received harness calls.
EG alone owns durable checkpoints, graph interpretation, ontology and semantic query decisions.

Dependencies:
- R001.3 depends on R001.1 and R001.2; R001.6 requires R001.3 through R001.5.
- R004.3 depends on R004.1 and R004.2; R004.6 requires R004.3 through R004.5.
- R005.9 depends on R005.7 and R005.8; R005.12 requires R005.9 through R005.11.
- R005.15 depends on R005.13 and R005.14; R005.18 requires R005.15 through R005.17.
- R005.21 depends on R005.19 and R005.20; R005.24 requires R005.21 through R005.23.
- R006.34 depends on R006.32 and R006.33; R006.37 requires R006.34 through R006.36.

Cross-repository rows:
- [the Medulla repo-ingest row R002](https://github.com/Knuckles-Team/medulla/blob/main/specs/repository-index-and-ingestion/requirements.md) owns generated SourceIngest authority.
- [the Medulla federated-query row R015](https://github.com/Knuckles-Team/medulla/blob/main/specs/federated-query-and-reasoning/requirements.md) owns read-only SQL enforcement.
- [the Medulla federated-query row R043](https://github.com/Knuckles-Team/medulla/blob/main/specs/federated-query-and-reasoning/requirements.md) owns outbound SQL connection admission.
- [the Medulla federated-query row R069](https://github.com/Knuckles-Team/medulla/blob/main/specs/federated-query-and-reasoning/requirements.md) owns semantic SQL pushdown and shared rendering.
- [SCION-GOVERNED-WRITEBACK-R001](../scion-governed-writeback/requirements.md) owns the governed write-back transport prerequisite for enterprise effects.
- [SCION-CONNECTOR-CONTROL-R021](../scion-connector-control/requirements.md) owns declared source access contracts.

These are prerequisites, not proof that the consuming source methods are implemented.
The SQL connector consumes an approved query operation; an absent generated producer binding must remain an explicit implementation blocker.
Related references: R012 covers alternative read backends, not common enterprise operations.
R005.1 through R005.6 cover independent paper providers, not these local-file formats or transaction logs.
R006.1 through R006.31 retain vendor extraction acceptance; normalized read extraction alone cannot satisfy enterprise effects.
Concurrency values come from admitted configuration. SDK enforces them without choosing scheduling policy.

### Concurrent stage resume: R001.1 through R001.6

Existing code: ConnectorSyncRunner.run_once at `scion_sdk/runner/supervisor.py:62` already runs separate connectors concurrently.
ConnectorWorker.run_once at `scion_sdk/runner/worker.py:151` still runs one connector's presets sequentially.
sync_stream at `scion_sdk/runner/syncing.py:200` already reads the accepted durable checkpoint for each stream.
Reachable today: no. Concurrent connector cycles exist; independently resumable concurrent stages within a source remain missing.

StageDescriptor fields are stage_id, tenant, connector, source, stream, manifest_digest, dependencies and admitted_limits.
The existing SyncTarget validates the complete stage graph at construction.
Until the stage runner exists, sync_stream refuses a stage-bearing target before discovery.
Dependencies name stage identities and required receipt identities; a validated acyclic graph fixes their order.
Limits contain positive maximum active stages, page rows, page bytes, queued pages and a deadline.
Missing limits refuse before scheduling. Tests use two active stages and a single queued page per stream.
StageResult contains stage_id, outcome, previous_checkpoint, offered_checkpoint, accepted_receipt, dependency_receipts and reason.
Outcomes are complete, failed, blocked or cancelled; failed and blocked stages never acquire another stage's success receipt.
Different stages use distinct generated stream identities. They cannot share a mutable progress token or local checkpoint file.
The runner obtains a fresh source_status for each stage at process start and after ambiguous commit responses.
Extraction requests events strictly newer than the accepted progress token; equal-boundary events are never new events.
Retries may redeliver an unacknowledged page with the same idempotency key; durable acceptance must remain exactly once.
A cancelled stage closes its source session after observing any in-flight commit outcome through durable readback.
Successful independent stages retain their receipts when a sibling fails. Dependent stages remain blocked until prerequisites commit.
The aggregate run remains incomplete while any required stage fails, blocks or cancels.
Decision: extend the worker preset loop and retain sync_stream's receipt validation.
Rejected alternative: a second pipeline engine with local stage progress tokens or new scheduling policy.

### Native SQL transport: R004.1 through R004.6

Existing code: SourceAdapter, McpToolSourceAdapter and sync_stream implement paging and durable acceptance.
Searches for SQL, fetchmany and database execution found no native SQL driver path in the SDK adapter package.
Reachable today: no. Generated source submission does not generate or execute database queries.

DatabaseRequest fields are request_id, tenant, principal, source, operation_digest, dialect, parameters, snapshot_id and limits.
Input is an engine-approved relational operation or an approved parameterized statement, never an unconstrained natural-language instruction.
The connector renders only admitted operation structure into its declared database dialect and binds parameters through the driver.
Identifiers require the approved schema mapping; parameter binding cannot substitute for identifier validation.
The connector does not change semantic predicates, authorization scope, selected source or query planning.
An unsupported operation or dialect refuses; SDK must not replace the missing engine producer with local inference.
Chunk fields are query_id, snapshot_id, sequence, typed_columns, rows, row_count, byte_count and continuation.
TerminalResult fields are query_id, outcome, total_rows, total_bytes, last_sequence and reason.
Only complete completes successfully. A disconnected stream without TerminalResult remains incomplete.
Every continuation binds authority, schema, query digest and snapshot. Snapshot changes require a typed refusal.
The approved read-only driver session enforces no DDL, DML or multiple-statement escape.
Driver progress tokens use bounded fetches, bounded queues and downstream backpressure; no fetch-all or hidden result accumulation.
Test limits are 256 rows, one MiB per chunk and two queued chunks; production uses validated admitted bounds.
Cancellation and any driver failure close the database handle, stop fetching and produce a visible typed terminal failure.
Already accepted pages remain visible receipts; failure never retroactively labels the overall query complete.
A failed page advances no checkpoint, and an ambiguous accepted page requires durable readback before retry.
Decision: reuse the source adapter and generated ingestion path with native driver streaming.
Rejected alternative: treating graph submission as SQL execution or returning a successful list after truncating an errored stream.

### Offline bookmark JSON: R005.7 through R005.12

Existing code: `scion_sdk/vendor_extractors/social.py:160` extracts hashtags, mentions and known tools from structured records.
Its URL helper at line 143 reads embedded URL fields; its domain helper at line 82 performs local hostname parsing.
The extractor returns an empty ChangeSet for missing record identity; the new adapter must visibly refuse that malformed input.
The SDK reader accepts a bounded social-v1 JSON array or `bookmarks` object under
a host-authorized root. A served MCP tool can call it. It resolves each path
component without following symlinks. It binds continuation to the file and
local vocabulary digests. It preserves raw records, offsets and unknown domains.
Certified discovery, runner integration and durable graph proof remain absent.

BookmarkRequest binds root authority, relative_path, file_digest, export_revision, mapping_revision and limits.
BookmarkRecord fields include bookmark_id, source_text, hashtags, urls, tool_mentions, domain_category and provenance.
The supported export profile declares JSON array or bounded item-stream structure and required identity/text/entity fields.
Unsupported export versions refuse. A changed file digest invalidates a continuation rather than merging different snapshots.
A versioned local vocabulary maps exact tool names and hostnames; domain categories describe that mapping, not inferred graph knowledge.
Unknown mappings emit null category and preserve the hostname. No semantic classification or model call fills missing values.
URL normalization preserves original bytes and source locations; normalization never triggers DNS, HTTP, previews or link expansion.
Stable record keys bind source export identity and bookmark ID; identical content reimport creates no duplicate accepted record.
Limits bound file bytes, per-record bytes and records per page. Fixtures use two records per page and a one-MiB file cap.
Malformed records report record location and typed reason; the page remains unaccepted until corrected.
Decision: wrap the existing deterministic extractor and add missing file/schema/category handling.
Rejected alternative: a network enrichment service or duplicate metadata extractor.

### JSON-RPC chain logs: R005.13 through R005.18

Existing code: EventFeedSourceAdapter.extract at `scion_sdk/adapters/event_feed.py:133` reads tool pages and validates event envelopes.
Reachable today: no. Envelope validation does not decode node transaction logs or establish a registered JSON-RPC node method.
Reuse build_http_client at `scion_sdk/http/client.py:288` for governed transport.
Connector packages own chain-specific event schemas and node calls; the SDK owns the typed extraction and refusal contract.

ChainLogRequest binds chain_id, contract_id, event_signature, decoder_revision, from_block, to_block, authority and limits.
TradeRecord binds block_number, block_hash, transaction_hash, log_index, asset_ids, integer_amounts, scales, side and timestamp.
The declared decoder fixes amount units and side mapping. Unknown layouts, signatures or scales refuse before typed records exist.
Cursor order is block number, transaction position and log index, pinned to chain and decoder revision.
The source marks the queried range complete only after every returned log validates and the page receives durable acceptance.
Duplicate transport delivery uses stable event IDs; neither response arrival order nor float conversion changes identity or values.
Tests cap JSON-RPC requests at ten blocks and 100 events; admitted production limits may differ.
RPC errors, malformed bodies and undecodable logs return typed source failures rather than empty successful pages.
Inconsistent block hashes refuse and preserve the accepted progress token for engine-owned reconciliation.
No trade from a rejected page enters durable storage; rejected-event reports retain identity, digest and reason.
Decision: attach a node decoder to the existing certified event-feed path.
Rejected alternative: treating generic event envelopes or finance reads as proof of chain decoding.

### Workspace format reads: R005.19 through R005.24

Existing code: McpToolSourceAdapter.extract and the worker offer tool calls and typed source-page acceptance.
WebFetchSourceAdapter at `scion_sdk/adapters/web_fetch.py:279` handles URL pages, not these local binary formats.
Searches for document, transcript and PDF found no bounded parallel workspace reader in the adapter package.
Reachable today: no. The declared format reader and concrete connector registration are missing.

WorkspaceReadRequest binds tenant, root authority, relative_paths, format_profile, parser_versions and limits.
FileOutcome binds path identity, digest, format, parser revision, locations, content, outcome and reason.
The profile supports PDF, DOCX, XLSX, UTF-8 plain text and UTF-8 transcript profiles including VTT and SRT.
Legacy binary office formats require separate declared support; absence returns unsupported_type rather than guessed text.
Document locations use page and paragraph; spreadsheets use sheet and cell coordinates; transcripts retain cue timestamps.
Plain text retains line offsets. A file without requested content reports absence without inventing text.
The request captures an immutable manifest of path, size and digest; changed files refuse rather than mixing snapshots.
Enforce the resolved authorized root at open time. Symlink escapes and parent traversal refuse without reading outside it.
Parsers process local bytes only and cannot execute macros or follow external relationships.
Compressed office formats require a decompressed-byte bound; compressed size alone cannot prevent memory exhaustion.
Tests use two concurrent files, ten-MiB per file, 100 pages and a 30-second deadline.
A file failure yields an explicit per-file outcome; mixed results remain partial, with no fabricated successful content.
Each file uses its own generated source stream for ingestion so one failure cannot advance another file's progress token.
The result order follows the request's normalized path list while runtime traces prove actual overlapping reads.
Decision: reuse dispatch and source ingestion with bounded local parsers.
Rejected alternative: Meristem-owned source schemas, a duplicate progress token store or sequential execution labelled as parallel.

### Enterprise operation interchange: R006.32 through R006.37

Existing code: `scion_sdk/vendor_extractors/odoo.py:74` and `scion_sdk/vendor_extractors/erpnext.py:91` normalize read extraction.
Reachable today: no. These readers do not expose one interchangeable enterprise operation port or its served methods.
Reuse vendor extraction types, certified registration and the governed write-back port; keep backend APIs in separate connectors.

EnterpriseOperation binds request_id, tenant, company_id, contract_revision, operation, typed_parameters and authority.
EnterpriseCapability binds connector identity/version, company scope, supported operations and input/output schema digests.
EnterpriseResult binds request_id, connector identity, operation, contract_revision, outcome, records, effect_receipt and typed reason.
Read-only calls return typed records; effecting calls require the existing generated approved change-set and governed effect receipt.
No local approval token or replacement write-back DTO is introduced.
The initial conformance operations are list_accounts, read_invoice and create_invoice; supported subsets are declared per connector.
Normalized account fields are source_id, account_code, label, account_kind and currency.
Invoice fields are source_id, company_id, counterparty_id, currency, amount_minor, scale, status and issued_at.
Adapters preserve exact amounts and timezone-bearing timestamps; incompatible field semantics return schema_mismatch.
Unsupported operations return unsupported_operation before driver or HTTP calls. They never trigger fallback to another connector.
Backend choice comes from the caller's approved configuration. The workflow uses the same contract before and after that choice changes.
A create_invoice request enters governed write-back with approval, optimistic precondition and idempotency evidence.
A read method cannot execute effects or synthesize an effect receipt from accepted graph ingestion.
Decision: add a common operation boundary and adapt existing backend readers.
Rejected alternative: claiming interchangeability from matching extractor output or provider-profile selection alone.

### Acceptance evidence

Each Hot-path proof row names its planned integration test. Those tests and runtime receipts do not exist for these complete contracts.
Use actual connector registration and wire dispatch, real local SQL/HTTP services, on-disk format fixtures and a running graph.
The graph service may be test-provisioned; mocks of ingestion or dispatcher calls cannot prove durable acceptance.
Record exact source revision, commands, registration, request traces, resource measurements and redacted generated receipts.
Keep unsupported operations, malformed records, interrupted streams and failed stages visible through the same receiving client.
Definition gates and existing helper tests do not close these acceptance rows.
References: no research-paper derivation is claimed for these six contracts.

### Approved query receiving contract: R004.7 through R004.12

These children refine R004.1 through R004.6 without replacing their acceptance or prior receipts.
the Medulla federated-query row R085.1 through R085.8 owns the producer records, authorization, digest rules and immutable approval lifecycle.
The SDK imports those generated records rather than declaring parallel wire models.
The producer and receiver implementations remain absent; definition agreement does not establish runtime delivery.

### Generic pack foreign-read receiver amendment (SCION-SOURCE-INGEST-R004.37 through R004.39)

The SQL receiver above remains SQL-specific. The generic connector path uses the
same SDK owner boundary but a separate `ForeignReadClient` in
`scion_sdk/adapters/foreign_read.py`. Its typed port matches the EG
`ForeignReadOpen`, `ForeignReadChunk`, `ForeignReadComplete` and
`ForeignReadAbort` request/result shapes. The Medulla-owned approval record remains
opaque. `NativeRequestResponseAdapter` resolves the published generated EG
sender lazily and sends each method through the existing authenticated client.
If the sender is unpublished, the adapter refuses that call. Each method sends one wrapped
request through that adapter. The SDK adds no tenant, actor, authority, lease
or credential fields.

The client keeps the server execution handle and query digest. It keeps the
expected sequence and cumulative row/byte totals. It uses the smaller
local/server deadline. Before transport, it asks the EG MessagePack client
codec for the named row-sequence size. It enforces per-page and cumulative
row/byte limits. It reaps idle expired handles before admitting a
new execution, while retaining only bounded replay tombstones.
Chunks and exactly one terminal complete/abort are accepted only for the
opened handle. An explicit cancellation is an abort with the typed
`cancelled` reason. The client refuses transport loss, malformed responses,
digest or sequence mismatch, expiry, and replay before another phase. It
reports only a closed reason and stage.
This is a typed receiver slice; served EG generation and the Arbora fleet
adapter remain cross-owner acceptance work.

### Exact receiving methods

The planned class is `SqlQuerySourceClient` in `scion_sdk/adapters/sql_source.py`.
Its asynchronous execute_approved_query(approved_query: `ApprovedSourceQuery`, continuation: `SqlQueryContinuation` | None = None) returns `SqlQueryPage`.
Its asynchronous cancel_approved_query(approved_query: `ApprovedSourceQuery`, continuation: `SqlQueryContinuation`) returns a terminal `SqlQueryPage`.
An active execution returns failed with reason cancelled; a finished execution returns its recorded terminal outcome.
Authenticated context, generated EG client and certified source driver enter through server composition, never caller-entered identity fields.
Each call returns one bounded page. Neither the dispatcher nor receiving client collects the complete result.
Continuation is absent only for a new execution; a present continuation resumes that execution or returns an explicit failure.
The methods retain exact approved SQL bytes and parameter types, positions and values.
For this generated variant, EG has already rendered SQL; SDK rendering means native parameter binding only.

Producer operations:
- `ApproveSourceQuery` { request: SourceQueryRequest } -> `ApprovedSourceQuery`.
- `VerifySourceQueryApproval` { request: `SourceQueryApprovalCheck` } -> `SourceQueryApprovalValidity`.

### Imported producer fields

- `SourceQueryRequest { schema_version, source_ref, source_revision, schema_digest, snapshot_ref, dialect, sql, parameters, limits, requested_expires_at_ms, idempotency_key }` requests one read-only SQL operation.
- `SourceQueryLimits { max_rows, max_bytes, chunk_rows, chunk_bytes, queue_depth, queue_bytes, deadline_ms, max_resident_bytes }` has finite positive integer fields. Row/byte fields count decoded data and encoded payload within their respective declared budgets. Deadline time uses the server's authoritative milliseconds.
- `SourceQueryParameter { position, kind, value }` uses closed kinds `null`, `bool`, `int64`, `float64`, `text`, `bytes`. Positions and placeholder counts must match. Values must fit the declared type and dialect; nonfinite floats refuse. No string interpolation substitutes for native parameter binding.
- `ApprovedSourceQuery { schema_version, approval_id, query_id, request, tenant_ref, owner_ref, actor_ref, authority_digest, policy_digest, identity_digest, allowed_operations, issued_at_ms, expires_at_ms, hard_expires_at_ms, operation_digest, parameter_digest, query_digest }` is immutable. `allowed_operations` is exactly `[read_sql]` for this version.
- `SourceQueryApprovalCheck { approved_query, observed_source_revision, observed_schema_digest, observed_snapshot_ref, phase }` uses phases `start`, `chunk`, `complete`.
- `SourceQueryApprovalValidity { approval_id, query_id, query_digest, lease_revision, checked_at_ms, valid_until_ms }` is a bounded validation result. It does not replace the next required validation or authorize another descriptor.

The imported SourceQueryLimits fields remain finite positive integers. SDK must not increase any bound.
The SDK must not compute a replacement approval digest or interpret a copied control-lease view as authorization.
EG owns Digest256::framed under eg/source-query-approval/v1 and reserved lease kind source.query.approval.
The SDK never invokes generic `IssueControlLease` to mint or renew this approval.
A descriptor, handle, local cache or prior successful validation cannot replace a fresh authoritative validation.

### Local delivery envelope

`SqlQueryContinuation` binds execution_id, query_id, approval_id, query_digest, next_sequence and source/schema/snapshot identities.
The connector stores only bounded ephemeral driver execution state under the authenticated tenant, owner and actor or verified delegation.
Continuation contains an opaque handle, not credentials or an approval grant. A handle cannot transfer execution to another authority.
Lost or unknown handles return query_failed with an incomplete execution identity; they never silently restart the database query.

`SqlQueryPage` contains outcome, query_id, approval_id, query_digest, execution_id, sequence, source_ref, source_revision and schema_digest.
It also contains snapshot_ref, typed_columns, rows, page_rows, page_bytes, total_rows, total_bytes, continuation, verification and error.
Outcome is chunk, complete or failed. All fields use the approved schema version and immutable source bindings.
A chunk has bounded rows and continuation, no error, and the fresh phase-chunk verification receipt.
A complete page has no rows or continuation and includes the fresh phase-complete receipt and final totals.
A failed page has no rows or continuation. Its error includes the generated reason, stage and last completed chunk.
The failed envelope includes no successful verification when the current validation failed.
Sequence increases once per published chunk. Total rows and bytes count all published decoded content and encoded payload budgets.
Exactly one complete or failed terminal page ends execution. Missing terminal output never means successful completion.

### Verification, bounded execution and effects

Before driver creation, observe source registration, revision, schema digest and real snapshot identity through the certified connector.
Send the full approved descriptor and those observed facts in `SourceQueryApprovalCheck` with phase start.
Use the existing authenticated EG client; caller-entered tenant, actor or lease fields cannot mint authority.
Match returned approval_id, query_id and query_digest to the request. Retain lease_revision and server timestamps as evidence.
Only an active approved read_sql descriptor permits a database-enforced read-only transaction.
Unsupported dialects, unknown SQL effects, wrong snapshot or unavailable read-only driver enforcement refuse before execution.
SDK does not alter semantic predicates, add a LIMIT, interpolate parameters or choose another source.
Pass native typed parameters to the driver exactly; reject unrepresentable values without lossy coercion.

Use bounded native fetches and queues with row, byte, queue-depth, queue-byte, deadline and resident-memory limits.
An oversized single row fails; it cannot be truncated or exempted from the budget.
Backpressure stops fetching while a prior page awaits the consumer.
Reobserve source/schema/snapshot bindings and call phase chunk before publishing each chunk.
If validity expires while waiting to publish, repeat the validation or refuse. Stale validation cannot authorize delayed output.
Call phase complete before publishing successful terminal completion.
Any failed revalidation stops fetching, discards unpublished rows and closes the database handle.
SDK enforces deadline_ms through a monotonic elapsed budget derived from authoritative verification timestamps.
Each verification RPC must finish within that remaining deadline. Record its latency and the total verification call count.
An execution watchdog closes abandoned handles at the admitted deadline, even when the client requests no further page.
The local wall clock cannot extend expires_at_ms, hard_expires_at_ms, valid_until_ms or the approved deadline.

Closed error reasons are unsupported_dialect, invalid_query, unauthorized, approval_expired, approval_revoked and stale_source.
They also include query_failed, limit_exceeded, cancelled and verification_unavailable.
Preserve the producer reason when verification fails. Transport loss produces verification_unavailable rather than inferred authority.
Cancellation closes the bound local handle without needing new read authority; it never cancels another caller's execution.
The connector retains bounded terminal metadata until the execution deadline.
Repeated cancellation returns that outcome without another database effect or terminal event.
Cancellation cannot replace an existing successful completion with failure.
Failure after three published chunks remains failure with an incomplete identity and no successful terminal event.

### Production attachment and checkpoint consumption

Existing code: register_tool_surface at `scion_sdk/mcp/tool_surface.py:164` installs connector registrars.
dispatch_async at `scion_sdk/mcp/action_dispatch.py:218` invokes their asynchronous client methods.
McpToolSourceAdapter.extract at `scion_sdk/adapters/mcp_tool.py:173` calls the registered tool and maps its result.
ConnectorWorker._sync at `scion_sdk/runner/worker.py:180` calls sync_stream at `scion_sdk/runner/syncing.py:200`.
commit_page at `scion_sdk/runner/syncing.py:106` remains the generated SourceIngest commit path.
Reachable today: no. Approval-aware SQL methods, the page bridge and the generated EG approval operations are not implemented.

The adapter bridge must distinguish chunk, complete and failed pages before constructing any RecordPage.
Only a valid chunk may enter generated ingestion. Completion conveys exhaustion without pretending an empty failure was accepted.
A failed envelope never becomes an empty authoritative snapshot or a deletion instruction.
If completion verification fails after accepted chunks, retain their actual receipts and report the query as incomplete.
No failed or unpublished chunk advances the durable SourceCheckpoint.
After restart, read durable accepted state before replay. Never use a stale local continuation as checkpoint authority.
A lost execution requires explicit new execution against the same verified snapshot and stable record identities.
Retain accepted-page receipts and duplicate protection; do not claim resumable driver state survives process loss.

Depends-on: SCION-CONNECTOR-CONTROL-R021
Depends-on: [the Medulla federated-query row R085](https://github.com/Knuckles-Team/medulla/blob/c67bad3d6326da3b7c161c21fbd6cf78fec4cc6d/specs/federated-query-and-reasoning/requirements.md)
Producer prerequisite: the Medulla federated-query row R085.1 through R085.8.
Within R004, .8 depends on .7; .9 binds both into production; .12 requires .7 through .11.
Decision: reuse authenticated dispatch, generated verification, native parameter binding and the existing ingestion bridge.
Rejected alternative: a local approval cache, copied lease authority, semantic SQL renderer or materialized whole-result response.

### Required integration evidence

The served journey must invoke actual `ApproveSourceQuery` and `VerifySourceQueryApproval` methods through authenticated EG dispatch.
Send the resulting generated descriptor through the registered SDK tools/call receiver to a real local database.
Use the same descriptor for subsequent pages; observe phase start, each phase chunk and phase complete.
Change each binding individually and prove refusal. Revoke between chunks and require driver closure before the next publication.
Inject failure after three chunks, cancel with queued rows, lose verification transport and expire authority during backpressure.
Observe zero unauthorized database starts, no unapproved chunks and no successful terminal event on failure.
Read accepted records and checkpoints through the generated graph client.
Retain R004.6's fixed-limit memory experiment across a hundredfold increase in rows.
Record exact EG/SDK revisions, generated schema revision, commands, driver requests, verification receipts and peak memory.
No runtime execution evidence is established by this definition slice.

<!-- spec-definition-patch:webui-3-10-source-definition-20261012 -->
### Supported-harness session discovery (R013)

**Ownership.** SDK owns discovery, synchronization, and SourceIngest receipts. EG owns indexing and queries. Arbora owns served reads. the Overstory apps row R006.4 consumes the browser response.

**Attachment.** Reuse connector-sync --once and its existing worker. Reuse McpToolSourceAdapter.extract and the generated SourceIngest client. Add no parallel runner or UI-local index.

Owners must publish the complete supported-harness manifest. Each entry names a real repository, operation, revision, authority, identity schema, and cursor form. Do not infer entries from examples.

Bind source identity to tenant, harness, and session. Bind replay to source revision and cursor. Advance only after an accepted receipt. Preserve denied, failed, and partial outcomes through restart.

HS 13.6 exercises served discovery for every approved entry. It reads generated receipts and the durable EG index. It exercises the Overstory apps row R006.4. A denied source stays partial. Other sources continue. Cross-tenant reads refuse.

EG and Arbora owners must publish exact counterpart IDs before implementation. This SDK packet does not invent them.

### Scheduled paper sourcing (SCION-SOURCE-INGEST-R005.25 through R005.30)

Scheduled job cycles at six-hour boundaries with owned paper proposals. Each cycle fetches relevance scores from EG producer against platform and graph goals. Selection applies per-goal admission thresholds. Accepted papers link their ingestion receipts to the job run before committing. Durable job clock and run identity support deduplication and restart.

The scheduled job is distinct from R005.1-R005.6 paper provider search; this contract covers job-owned cycling and admission gates.

EG owns relevance producer and admission decision. SDK claims jobs, applies selection and produces durable receipts.

### Citation-edge paper extraction (SCION-SOURCE-INGEST-R005.31 through R005.36)

Paper records carry source-attributed metadata and native citation-edge declarations. Extraction edges enter EG assertion directly. Per-paper metadata-extraction refusal preserves healthy papers. Unidentified-paper identity allows missing metadata when documents are unavailable.

Distinct from R005.1-R005.6 basic provider contract; this segment covers citation graph construction and per-paper failure handling.

SDK transports facts; EG asserts edges and resolves semantics.

### Incremental repository indexing (SCION-SOURCE-INGEST-R004.13 through R004.18)

Delta indexing computes indexes only for changed files within declarative memory and completion bounds. Semantic type resolution binds language matrix and optional analysis mode. Peak memory prevents unbounded growth; resource release completes all in-memory structures after indexing.

This extends R004.1-R004.6 SQL execution with incremental content indexing and type semantics.

SDK enforces bounds; EG owns type authority and semantic interpretation.

### Paper throughput and purge policy (SCION-SOURCE-INGEST-R015)

EG measures observed paper ingestion throughput (papers per window) and decides maintenance when below target. Purge authorization binds goal identity, safe-purge policy and candidate set. SDK applies authorization and durable deletion before checkpoint advance. Below-threshold status is visible with distinct reason.

New rollup distinct from R005 source contracts.

EG owns decision; SDK enforces observation and authorized maintenance.

### Media vision enrichment (SCION-SOURCE-INGEST-R016)

Designated vision producer infers object and context tags from bounded image/thumbnail input. Tags attach to media records with model and source provenance. Unauthorized or fabricated tags refuse before ingestion. Identical media with the same producer returns stable tag set.

New rollup for media modality enrichment.

Producer owns inference; SDK transports and attaches results through EG authorization.

### Live meeting and summary transport (R014)

**Ownership.** SDK owns transport and receipt linkage. Audio-transcriber owns transcribe_audio. EG owns transcript/context authority. Arbora owns authorized operations. WebUI owns capture and display through the Overstory apps row R001.5.

The current WebUI route posts to /api/enhanced/voice/transcribe after MediaRecorder stops. Audio-transcriber registers transcribe_audio for a file or microphone capture. Both are single-shot paths. Neither proves live segments or summaries.

Keep existing dictation. Owners must identify a real meeting operation and local/hosted summary operations before implementation. Do not invent registrations.

Carry meeting and tenant identity, segment and sequence, correction revision, source time, lifecycle, and provenance. Accept bounded ordered partial ingestion. Exact bound replays return the existing receipt without a second effect. Refuse conflicting duplicates and stale updates. Corrections advance one segment revision and invalidate older summaries. Gaps may remain pending while partial and block finalization until filled. Permit finalization once the current sequence is complete and contiguous, and bind its receipt to that transcript revision. Summary dispatch requires that exact finalized receipt.

Honor the user's admitted provider choice. Refuse denied capture, denied egress, and unavailable providers before effects. Never switch from local to hosted silently.

Acceptance enters real SDK dispatch. It observes ordered partials, exact replay, conflicting-duplicate refusal, and correction. It proves zero summary calls before complete-sequence finalization. It then exercises local and hosted providers separately. It reads durable provenance and confirms denied requests cause no provider call.

EG and Arbora owners supply their operation IDs. No runtime work is authorized in this definition slice.
<!-- /spec-definition-patch -->

### Ingest under an accepted contract (R017)

The runner ingests only under the contract revision that the engine accepted (`the Medulla typed-packs row R101`). Call path: sync runner → `ingest_documents` (`scion_sdk/adapters/document_sources.py:402`) → `submit` (`scion_sdk/ingest/service.py:74`) → accepted-contract digest comparison → entity request creation (`scion_sdk/ingest/request.py:85`) → engine `SourceIngest`. Nested source values become declared entities and relationships, not nested properties. The pack is generated from the connector's typed declaration (`SCION-CONNECTOR-CONTROL-R067`).

### Web-source fetch contract (R005.40)

The SDK owns the contract only. A connector owns the fetch, the `robots.txt` rule, the rate limit and the extraction. The primary connector is `webarchiver` (`CONN-WEBARCHIVER-WEB-SOURCE`). The secondary connector is `archivebox-api` (`CONN-ARCHIVEBOX-API-WEB-SOURCE`).

Call path: engine `WebPage` work item -> ingest worker runner (`SCION-SOURCE-INGEST-R010`) -> `WebFetchSourceAdapter.extract` (`scion_sdk/adapters/web_fetch.py:328`) -> connector `web_extract` tool -> `SourceSyncRunner.sync` -> engine `SourceIngest`.

Reuse: `fetch_page` (`scion_sdk/adapters/web_fetch.py:102`) stops issuing HTTP requests. The conformance kit reuses the fixture server in `scion_sdk/testing/http_server.py`. Enrichment belongs to `the Medulla unified-data-plane row R651.7`; the SDK transports records only.

Budget: 5 MiB default `max_bytes` and 1 request per second per domain. These are starting defaults. A measurement on this platform replaces them.

### Amendment 2026-10-27: preserve the checkpoint during migration

Until R005.40 routes fetching through the connector, the existing adapter raises
`SourceContractError` on an unsuccessful or empty fetch. `sync_stream` stops
before submission and leaves the last accepted checkpoint intact. This guard
does not deliver the connector-tool or typed-refusal contract. Runner adapter
composition and the generated engine `WebDocumentProvenance` model remain
dependencies of the complete web-source path.

Until that migration, the legacy fetcher pins each outbound destination. A
private host needs an explicit caller allowlist. A plaintext non-loopback
destination also needs the separate plaintext option.

### Certification producer and admission dependency

`certify_connector` returns a report with the declared connector and server,
live tool fingerprints and preset verdicts. It does not persist a report or
prove the web conformance obligations. The web conformance kit returns a local
fixture report. ArchiveBox runs that kit against its served fixture. The report
does not bind a deployed revision or a host admission decision.

`load_sync_adapters` reads `connector://resources` and instantiates only
`McpToolSourceAdapter` instances. The runner verifies live tool schemas; it does
not consume a web conformance receipt. Extension activation certifies SDK
extension distributions, not remote connector behavior.

The missing producer must bind the passed web conformance results to the kit
revision and connector identity. The evidence must also bind the immutable
package revision and both live tool schema fingerprints. A host authority must
admit the evidence. It must make
its current decision available to the runner. The runner must compare the
admitted identity and fingerprints with the active session before dispatch.
Missing, stale or mismatched authority refuses with `contract_uncertified`.
Schema equality alone does not prove robots, rate or content obligations.
This contract creates no SDK-local approval store or certification authority.

The SDK also needs a declared source-job binding that instantiates the web adapter
in the runner. The engine supplies the WebPage job and its provenance model.
Until those producers and bindings exist, R005.40.3 through R005.40.6 stay open.

### Declared connector sources (SCION-SOURCE-INGEST-R004.19 through R004.24)

A connector declares each ingestible source with `source_meta` on its read tool. The SDK assembles `IngestSourceDeclaration`. `register_tool_surface` serves it as the resource `connector://resources`. A host reads the declarations through that resource. The host needs no engine listing method.

Call path: host → `SourceSyncRunner.sync` → `McpSession.call_tool` for each declared tool → record mapping → `KnowledgeIngest.submit` (`scion_sdk/ingest/service.py`) → engine `SourceIngest`. After each accepted batch, the runner writes the checkpoint through `KvSourceCheckpoints`.

The checkpoint holds the cursor, the record digests, the last report and the state. It lives in engine KV under the shared scope. The key is `ingest-source/<connector>/<source>`. A shared key lets every admitted host resume the same source. A digest match skips the record, so a repeated run is idempotent.

Budgets bound each run: pages, records, batch size and seconds. A tool call retries with the existing `Backoff` (`scion_sdk/ingest/backoff.py`). The host owns admission and scheduling. The engine owns storage, the durable `SourceIngest` checkpoint and KV.

The engine admits a source record only under an imported connector pack mapping. The mapping reference is `connector:<connector>#mappings/<record type>`. Without that pack, the engine answers `UNKNOWN_MAPPING_REFERENCE`, and the runner reports `ingest_refused`. A declared record type therefore names a manifest `schema_mappings` entry (R004.25). The engine needs no change.

### Source access, enumeration and hierarchy (R805)

R800 owns the load, poll and slim connector shapes. R805 adds three batch kinds and one port.
The runner sends `access`, `groups`, `enumeration` and `containers` batches to the engine
`SourceIngest` method. The engine admits them under the Medulla ingest-worker row R902 to R904. The access
lookup port answers the Medulla federated-query row R703 for sources that decide access at read time. The
SDK holds the contract and the transport only. The engine holds the records and the decisions.

### Amendment: refuse malformed source pages (R004.22)

A declared records path must resolve to a list. An empty list is a valid empty
page. Validate the whole page before submitting any of its records. A null or
missing list, a non-object record, or a record without a usable declared ID
fails the run as `malformed_result`. The failed page cannot advance the cursor
or add record digests. The runner may still store its failed-run report.

### Voice registry identity binding (R804.7)

The voice registry uses manifest identifiers as file names. It validates each
identifier before it forms a path. A loaded decision must name
the requested asset. This prevents a mismatched decision from approving a
handoff. Identifier equality does not prove the manifest's content or status.
The trusted manifest authority and content-bound approval remain dependencies
for a stronger cross-asset guarantee.

An approved decision authorizes handoff only with a named reviewer. A reviewer
containing only whitespace is not a name and must refuse handoff (R804.2).

### Database integer watermarks (R900.2)

Incrementing integer watermarks compare numerically, so a later value such as
10 is never skipped after 2. An integer and noninteger watermark are
incomparable and refuse the poll. For in-memory filtering, ISO timestamp
watermarks compare by instant, not their offset-bearing string representation
(R900.7). Malformed timestamps and mixed aware/naive timestamps refuse. Other
textual watermarks keep their existing ordering. A query that filters with a
bound watermark remains responsible for using the database's timestamp semantics.

### Database page completeness (R900.8)

The database source validates each row before it yields any document or
returns a checkpoint. Missing required fields refuse the full page. A caller
can repair the row and retry from the accepted checkpoint.

### Linear legacy title scanning (R005.53)

Title scanning finds the first opening boundary and the first following close.
An incomplete title returns no fallback title without retrying each start.

### Linear legacy metadata scanning (R005.52)

Metadata scanning visits each tag and attribute without retrying an unclosed
match. Title-tag parsing remains separate from this slice.

### Linear legacy tag stripping (R005.51)

The normalizer scans each angle-bracket span once instead of retrying an
unclosed match. Metadata and title parsers are not covered by this slice.

### Legacy web checkpoint validation (R005.49)

The fixed-list adapter validates stream identity and index bounds before dispatch.
It preserves a terminal index rather than advancing beyond the URL count.
New checkpoints bind the ordered URL list by SHA256. An old unbound checkpoint
remains accepted, but it cannot prove whether earlier list changes occurred.

### Bounded legacy web responses (R005.48)

Until connector-tool migration, the direct fetch streams through the shared
byte bound and accepts only identity encoding. Refusal returns no page.

### Web host rate limiting (R005.43)

The web-source limiter groups requests by normalized host. Scheme and port
changes do not create independent budgets. Robots rules retain their own
per-origin cache because their contents can differ by scheme or port.

### Robots origin normalization (R005.44)

Robots lookup uses the HTTP client's normalized host and preserves IPv6
brackets and non-default ports. Equivalent IP and IDNA spellings share a
cache entry. Invalid URL origins refuse before the loader runs.

### Robots refusal detail (R005.45)

A robots denial retains its typed reason. Its detail contains no requested
URL, path or query, which may contain private material.

### Concurrent robots lookups (R005.46)

Robots lookups serialize cache refreshes per origin and read the cache after
acquiring the lock. A load for one origin does not serialize another origin.

### 2026-10-27: bounded evidence for large preparation plans

R803.6 requires a single plan over one million rows. Keep `run` and its
200,000-row outcome limit unchanged. Add an explicit paged-evidence path that
executes the whole plan before exposing results. The path must preserve
global row ordinals and deduplicate across page boundaries. It must yield all
redacted outcomes in pages within the admitted outcome limit. A failed plan returns
no successful result or evidence pages. The summary identifies paged evidence
and must not imply that a partial page traversal is complete. The hot-path
proof records elapsed time and peak memory with its declared profile limits.

### REST source page validation (R800.9)

The legacy REST source validates the complete records list before returning
any documents or continuation checkpoint. Invalid pages raise without advancing
the caller-owned checkpoint; valid empty lists remain legitimate empty pages.

### Partial RSS sweep checkpoint (R800.8)

A feed fetch or parse failure leaves the shared watermark at its prior value.
The poll still returns available entries and records their IDs. On recovery,
the previously unavailable feed can be read without losing older records.

### Partial arXiv sweep checkpoint (R800.7)

A category fetch or parse failure leaves the shared watermark at its prior value.
The poll still returns successful categories and records their IDs. On recovery,
the previously unavailable category can be read without losing older records.
The bounded seen-ID history can evict healthy entries during a prolonged outage,
so a later sweep may redeliver those entries.

### Bounded web crawl frontier (R800.10)

The page limit counts attempted fetches, including seen pages and failed fetches.
A checkpoint carries the pending breadth-first frontier and visited URLs. It
binds that state to the source configuration and refuses malformed state. A
frontier exceeding its bound fails the poll rather than dropping links.

### Numeric zero REST continuation (R800.11)

The REST source retains numeric zero from a response or last record as the
continuation string `0`. The next poll supplies it in the declared cursor
parameter. Null and empty cursor values still indicate no continuation.

### Amendment: EVM log models (R005.47)

The EVM descriptor pins chain, contract, signature, decoder and block range.
Trade models retain integer quantities and block provenance without floats.
The adapter refuses a chain descriptor before discovery or extraction until
the decoder and durable checkpoint behavior are implemented. R005.13 through
R005.18 remain open.

### Stalled MCP cursor (SCION-SOURCE-INGEST-R004.50)

A repeated input cursor is a failed page, not a completed sweep. The worker keeps the previous accepted checkpoint and may retry. An empty cursor page may continue with a new token. An explicit provider end still completes. This does not detect longer cursor cycles.

### Workspace reader implementation

The reader receives a host-authorized absolute directory and a manifest of
relative paths with expected sizes and SHA256 digests. Every open rejects
symlink components. It validates all limits before starting work and returns
one result per file in manifest order. The reader never fetches URLs or follows
office document relationships. Office ZIP members are subject to an aggregate
expanded-byte limit before parsing. The parser supports only the explicitly
listed format profiles and reports unavailable parser dependencies per file.
The reader is an offline parsing component; its host remains responsible for
caller authentication and graph persistence policy. R005.21 and R005.24 remain
open until certified dispatch and independent graph checkpoints are proven.

### Enterprise operation contract model

The shared model declares connector capabilities, typed operation parameters,
and typed account and invoice results. Create-invoice requests carry the
engine-generated source change set; effect receipts use the engine-generated
write-back receipt. The model binds identities and units but cannot authenticate
an authority or execute an operation. The served swap and governed write path
remain open until real connector integrations prove them.

### Workspace parser process cancellation

An admitted workspace read runs each file parser in a cancellable worker
process. A deadline or caller cancellation stops an active worker before
returning. The reader retains manifest order and per-request task limits.
The host still authenticates callers. Certified sync and independent graph
checkpoints remain outside this local reader.
The test worker publishes its process ID by atomic rename. The parent reads
the marker only after the entire ID is available.

### Declared source time and record budgets

A declared source rejects invalid budget values before a source call. A page
call and its retries share the remaining source time budget. A timeout reports
partial progress and preserves accepted batches. The runner refuses a page
that exceeds the remaining record budget. It keeps the prior checkpoint for
the next run to retry the whole page. A fan-out stops as soon
as it exceeds its admitted unique-value bound.

### Platform fallback integration

The connector passes a capability snapshot and authenticated actor to the
fallback client. The owner supplies authorization and backend admission ports.
Each admitted backend call is one attempt. Its transport disables hidden
retries. The outer operation owns the total deadline and retry budget.
A continuation stays on its original backend. The typed reason table determines
whether a refusal stops the chain. Attempt evidence excludes raw errors and
query text. MCP registration exposes the client. Source ingestion refuses a
typed failure before creating a page.

The SDK composes certified platform providers through its extension activation
policy and offers the tools from the existing server factory. The host must
bind a verified actor and supply connector authorization and authenticated
continuation verification. Factory configuration does not itself establish
those authorities. The controlled served tests exercise the composition, but
fleet adoption and the delegated-actor producer of SCION-CONNECTOR-CONTROL-R902
remain separate evidence requirements.

Schema and record validation run in a cancellable worker process. Startup
counts against the same deadline. The SDK stops that worker on timeout or
caller cancellation. A certified provider uses an importable model and pure
validators without external calls or subprocesses. The host must still supply
the delegated actor and continuation authorities before R012 can be verified.

### Paper provider model and deterministic merge

The paper models bind tenant, provider identities, revisions, bounds, source
fields and document receipts. A deterministic local merge applies the existing
exact-identity and declared-precedence rules to already received provider
records. This merge does not call a provider, authenticate a caller, enforce a
shared quota or install a document. Those behaviors remain open under R005.2
through R005.6.

Search omits document offers with URL queries or fragments. Provider reference
URLs omit queries and fragments. A host-managed secret handle is required to
return signed document links safely.

### Shared paper provider quota enforcement

The host supplies each provider's globally named credential group and quota
policy revision. Providers subject to one upstream limit use the same group.
The SDK uses EG shared-scope KV compare-and-swap to serialize one request per
credential group. It waits the admitted spacing before a source
request. The stored lock binds the policy revision and spacing; a mismatch or
unavailable KV refuses the source call. A crashed holder leaves a locked
entry, so recovery needs an authorized operator rather than a guessed expiry.
Search, retries and downloads must acquire this same gate for every request.

### Paper provider streams and document operations

The ScholarX host supplies caller authorization, provider HTTP options,
credential quota groups, and the tenant storage root. The SDK does not derive
these authorities from tool arguments. Each configured
provider stream serves a separately named read-only tool with live source
metadata and delta lifecycle. Its provider continuation is query-bound. A
stream omits absent optional fields from graph records. It does not invent
empty strings or send null into a non-null mapped field.
A provider refusal raises a tool error before emitting a checkpoint. Each
completed sweep receives a fresh graph checkpoint. The host must import the
matching connector mapping and certify its live tool. The runner then submits
the page.

A document offer is not a storage grant. The host authorizes each document and
supplies pinned, single-attempt HTTP options and the tenant root. Requests use
the same shared credential quota as search. Responses stream to a private file
within the authorized root with a byte limit. The SDK validates complete
transfer and format before atomic installation. The SDK refuses unapproved
redirects. A provider 429 retains the shared quota until an authorized operator
resolves it. The SDK reads metadata from a verified artifact. It fills only
missing provider values and records the digest and parser location. PDF support
requires the workspace extra. Production proof requires authenticated host
configuration and process restart through the connector-sync CLI.

A document response over the byte limit returns `size_exceeded`. A provider
authentication refusal returns `unauthorized`. A governed egress refusal
returns `egress_denied`. A truncated response returns `integrity_failed`.
Each refusal removes the incomplete temporary file.

### Enterprise operation dispatch prototype

A connector may attach an enterprise dispatcher to its SDK server. The host
verifies the caller and the requested company before the connector reads or
writes. The operation schema pin must match the shared SDK models. The
connector's read implementation returns the common result and an opaque source
receipt. The result binds the request digest and the configured connector.

The dispatcher refuses invoice effects without a host-admitted writer. The
approved patch binds the operation and company. The admitted connector must
map it to source-native creation and prove atomic idempotency and recovery.
ERPNext's generic document POST does not supply that proof. The optional
source guard requires site installation and independent transaction verification.
This local composition does not complete R006.33 through R006.37 or
authenticate the host's actor binding.

### Earth observation and taxonomy evidence correction

The existing earth-observation tests validate record models and place/region
fields. They do not call the GBIF, iNaturalist, NOAA or Open-Meteo sources.
They do not prove graph ingestion. The taxonomy tests normalize sample records
and mirror selected shape cardinalities. They do not exercise a live NCBI/GBIF connector, graph-side
TaxonShape validation or bounded delta synchronization.
These tests remain useful unit evidence; they do not establish R008 or R009.
Both requirements remain open until their stated source and graph acceptance
paths run.

### Bounded taxonomy provider reads

A host admits explicit NCBI or GBIF taxon identifiers and a finite batch size.
The SDK reads each admitted identifier through governed HTTP. NCBI Datasets v2
returns taxonomy reports; GBIF species returns a usage by key. The SDK accepts it as a backbone usage
only when its `key` and `nubKey` match. A
provider response must match the requested identifier and contain a scientific
name. NCBI's nearest parent is the final entry in its ordered `parents` list.
GBIF supplies `parentKey` when present. Neither API result is a deletion
snapshot or evidence that another provider's identifier denotes the same taxon.
Failures remain visible and stop the affected page before a graph checkpoint.
The host owns the request authorization and provider quotas. The generated EG
checkpoint remains the durable source authority. Parent and rank graph links
and graph-side TaxonShape validation remain required for R009 acceptance.

### Bounded occurrence provider reads

The host admits one tenant, provider, identifier set, quota and license policy.
GBIF and iNaturalist occurrence reads use the host's governed HTTP options.
A record must supply an exact ID, source taxon, coordinates, license and an
explicit observation time. A date without time does not establish UTC time.
Missing individual count remains unknown; the SDK does not invent one.
A source location identifies this observation's reported coordinates, not a
claim that the SDK chose or resolved a graph region. Host authorization and
license admission precede an accepted page. Provider failures do not advance
the graph checkpoint. Weather and storm ingestion remain required by R008.

### Bounded hourly weather reads

The host admits a tenant, station or point, source interval, quota and license.
The SDK requests Open-Meteo hourly temperatures in UTC and NOAA global-hourly
station temperatures. It validates source identity, units, quality and row bounds.
A missing value or unadmitted quality is an explicit failure. NOAA daily
summaries need explicit observed time. A host-authorized station time resolver
may convert the source `TOBS_ATTRIBUTES` time to UTC. Daily extrema remain
open because their calendar-day aggregates do not establish an exact time. A host-supplied place is not a graph region assertion.

### NOAA storm archive admission

NOAA storm detail CSV records contain event IDs and optional episode IDs.
An NWS episode may contain multiple events. The host must approve each episode
as a graph weather system and supply its display name, place and severity.
The host also supplies offsets for the source timezone codes it admits. A
missing episode, timezone or admitted mapping refuses the affected page.
The reader binds the authorized archive digest and bounds compressed and
expanded bytes before parsing. Raw local paths do not enter graph records.

### Weather station place and region admission

A host may bind a weather stream to a declared Place and Region. The Place ID
must match the request, and its region must match the declared Region ID. The
source coordinates must match the admitted Place before the page is returned.
The stream emits typed weather, Place and Region records and the declared
`occurredAt` and `locatedIn` relationships. It never infers a region from
coordinates. The graph must approve both entity mappings and relation entries.

### Inspecting an accepted stream

Expose the engine's typed source-ingest status for a bound connector and stream.
The SDK validates the returned connector and stream before returning it. This
lets a migration distinguish an absent checkpoint from an accepted checkpoint
without a cursor. A cursor alone cannot establish that a legacy stream is empty.
The status read does not move a checkpoint or authorize an identity transition.
The migration owner must fence concurrent legacy writes before relying on the
observation. It must account for existing source records and checkpoints.

### Coreference and verifier helpers (SCION-SOURCE-INGEST-R931 and R932)

Pre-untangled design, one line per answer.

- Owner. This repository: unit `runner` for coreference and unit `decide` for the verifier helpers. The engine owns admission, candidate generation, the uncertain band and the question catalog.
- Cohesion. `coreference.py` sits beside `ontology_extraction.py` because the prompt builder is its only caller; `verify.py` sits beside `consumers.py` with the other call-site helpers.
- Dependency direction. `extract_facts` imports `coreference` downward; `verify.py` imports the decide types downward; nothing imports back up.
- Interface depth. `resolve_unit` hides windowing, carry and digests; each verifier helper hides the timeout, the shape check and the fallback.
- Special cases. None. A model resolver and the rule resolver meet in the one `MentionResolver` protocol.
- State. None across calls; one unit's resolved mentions live for the extraction call.
- Environment. No network of its own; the model call is an injected callable and the engine capability gate reads the pinned client.

Choices made in the rows. The resolved mention is shown to the model as a gloss list after each atom, so the atom text and every evidence span stay byte-identical. Rewriting the text with the resolved forms is rejected: the engine's grounding contract needs spans into the original bytes. Resolving across a whole document in one call is rejected: a 2,000-token window with 64 carried mentions bounds the cost and the failure. Holding thresholds or candidate rules in the SDK is rejected by the consumers-of-a-decision rule.

## Phase 2: Task approach

The rows `SCION-SOURCE-INGEST-R921`, `SCION-SOURCE-INGEST-R921.1`, `SCION-SOURCE-INGEST-R921.3`, `SCION-SOURCE-INGEST-R921.6`, `SCION-SOURCE-INGEST-R922`, `SCION-SOURCE-INGEST-R922.2`, `SCION-SOURCE-INGEST-R923`, `SCION-SOURCE-INGEST-R923.1` are part of the current release train: the current medulla release depends on them.

tasks.md lists one task per row, producer first; rows with no shared files run in parallel.

## Complexity Tracking

none

## Build contract

Gates: the repository pre-commit hooks (`pre-commit run --all-files -c .config/pre-commit.yaml`) and the bound tests named per row. No scanner gaming and no duplicate implementation.

Rows R931 and R932 add pytest files only. The accuracy and latency targets are starting defaults with recorded receipts, and a measurement on this platform replaces them in the same change.

## Production caller chain

Each row names its caller chain from the entry point to the owner and the effect boundary; obsolete paths are deleted in the same change.

Coreference is reached from `ConnectorWorker._sync` through `extract_facts`; the verifier helpers are reached from the call sites that hold a model callable; each row names its own chain.

## Cross-repo seams

- Ontology-guided extraction and derived text, consumers `SCION-SOURCE-INGEST-R921.1`, `R921.3`, `R922.2` and `R923.1`; see [contracts/scion-ontology-extraction.md](contracts/scion-ontology-extraction.md).
- Recorded worker batches, provider `SCION-SOURCE-INGEST-R921.6`; see [contracts/scion-recorded-batches.md](contracts/scion-recorded-batches.md).
- Mention context on extracted facts: `SCION-SOURCE-INGEST-R931`, consumer `MEDULLA-INGEST-WORKER-R921.1`; see [contracts/mention-context.md](contracts/mention-context.md).
- Verifier answers for the two published questions: `SCION-SOURCE-INGEST-R932`, consumers `MEDULLA-DECISION-ENGINE-R700.9` and `MEDULLA-UNIFIED-DATA-PLANE-R030.13`; see [contracts/verifier-answer.md](contracts/verifier-answer.md).
- Link census (R926.22): `scion_sdk/links/contracts.py`. Provider of the authority list that `MEDULLA-CQ-XSRC-R028` carries in its census test; see [contracts/link-contract-key-nodes.md](contracts/link-contract-key-nodes.md).
- Link pack vocabulary and record classes (SCION-SOURCE-INGEST-R926.24, SCION-SOURCE-INGEST-R926.25): `scion_sdk/links/pack_vocabulary.py` derives the mapping and the relations from the declared edges. `scion_sdk/ingest/record_classes.py` completes the mappings of the declaration. `scion_sdk/mcp/derived_ontology.py` serves both to the engine; see [contracts/link-contract-key-nodes.md](contracts/link-contract-key-nodes.md).
- Shopping item link (R926.23): the `shopping-item-link` contract in `scion_sdk/links/entries.py`. Provider of the shared key node that `MEDULLA-CQ-XSRC-R031` (property `listsItem`) and `MEDULLA-CQ-XSRC-R005.7` (planner) consume; see [contracts/link-contract-key-nodes.md](contracts/link-contract-key-nodes.md). The registry census is 17 contracts.
- Panoramic episode source (R930): `scion_sdk/ingest/episode.py`. Provider of the gateway side of the seam that `MEDULLA-ROBOTICS-MODALITIES-R018` consumes; see [contracts/panoramic-episode-source.md](contracts/panoramic-episode-source.md); it builds on the edge device ingest provider `SCION-SOURCE-INGEST-R001`.
