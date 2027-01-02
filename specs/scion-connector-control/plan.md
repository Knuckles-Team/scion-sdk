# SCION-CONNECTOR-CONTROL — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

Delivery phase: P1

This plan covers the 322 active rows of SCION-CONNECTOR-CONTROL. Each row names its production caller chain, the files it edits and the existing helpers it reuses; the design below groups them. The SDK owns the connector side; the engine and the door own their sides by row ID.

## Technical Context

- **Language/Version**: Python 3.14 (floor 3.12)
- **Primary Dependencies**: pydantic, httpx, the generated Medulla client types and the MCP libraries pinned in pyproject.toml
- **Storage**: N/A (durable state lives in the engine; the SDK holds checkpoints and bounded caches)
- **Testing**: pytest with spec markers; each row names its test as path::name
- **Target Platform**: Linux containers and developer workstations
- **Project Type**: library with console scripts
- **Performance Goals**: bounded pages, retries and caches as each row states; no unbounded growth
- **Constraints**: no private data in the repository; engine contract read from the published package only
- **Scale/Scope**: 322 active rows

## Constitution Check

- R-I The SDK owns connector contracts and transports: pass. Each capability is implemented here once and connectors reuse it.
- R-II The public API is tested and reachable: pass. Every row names a test and a production caller.
- R-III The engine graph contract is external: pass. The contract is read from the published package.

## Project Structure

```text
scion_sdk/   existing package; each row names its files
tests/       existing tests; each row names path::name
specs/scion-connector-control/   existing spec files
```

## Phase 0: Research

Unknowns settled in [research.md](research.md) for the upstream registry (`SCION-CONNECTOR-CONTROL-R914`):

- Process lifecycle for stdio upstreams under a long-lived HTTP server: pooled, keyed by upstream and scope.
- Default visibility of a large upstream tool set: hidden until a session activates the namespace.
- Where a user prompt from an upstream goes: forwarded once to the front client, never gated twice.
- How a changed upstream tool list shows up: a fingerprint per upstream, reported, never pinned by certification.

## Phase 1: Design

1. Freeze the public manifest and generated graph-client boundary. List every existing SDK extension point and remove duplicate representations instead of creating aliases.
2. Complete canonical input/output schema fingerprints, package tuple certification, annotation validation, and deterministic pack idempotency in current `manifest/`, `certify/`, and `artifacts/` modules.
3. Keep server factory, auth, HTTP, TLS, credentials, visibility, and action dispatch behind SDK APIs. Migrate connector packages in the five named batches with one synthetic public fixture first; re-target package templates to those APIs.
4. Replace legacy source and connector toolkit imports at consumer boundaries. Remove old toolkit only after import scans and independent package tests pass. Preserve vendor behavior in each connector, not the SDK.
5. Lock the published graph-client wheel, build the SDK wheel, run offline unit/conformance checks. Then run an opt-in environment-backed pack publication and retry probe. Record commit, wheel digest, and redacted receipt in `spec.md`.

Each slice is mergeable with its own conformance tests. No step requires a live home deployment for ordinary pull-request validation.

### Prompt pack entries as blueprints (SCION-CONNECTOR-CONTROL-R023, SCION-CONNECTOR-CONTROL-R024)

`artifacts/prompt_blueprint.py` holds `validate_prompt_blueprint`, the field-by-field mirror of the engine rule
(`MEDULLA-DECISION-ENGINE-R814.8`), and `blueprint_from_source`, which reads a declared file with the serving loader
in `mcp/_content_prompts.py` and completes only the envelope. `PromptArtifactKind` takes a mapping from each served
prompt name to its blueprint file; `build_connector_content_pack` builds it from `<package>/prompts/*.json`.
`list_entries` still lists prompts over MCP to prove what is served, but it no longer calls `prompts/get`.
A listed prompt with no source raises. `validate` runs the same validator on every entry. The capture helpers
in `prompts_helpers.py` are removed. A generic remote session has no declared files, so it cannot build prompt entries.

Pre-untangled design, one line per answer.

- Owner: This repository, unit `artifacts`, which packs served content. The prompt rule itself belongs to the engine (`MEDULLA-DECISION-ENGINE-R814.8`); this unit mirrors it.
- Cohesion: `prompt_blueprint.py` sits beside the other pack-entry kinds and holds the validator and the file-to-entry step together.
- Dependency direction: `artifacts` imports the base `manifest.prompt_source` loader downward; `mcp` serving imports the same loader, so neither unit reaches into the other's private module and packing needs no MCP extra.
- Interface depth: One validator, one file-to-entry function and one kind class taking a name-to-file map.
- Special cases: None. Every prompt, system or task, takes the same path; a missing source is an error, not a branch.
- State: None; the kind holds only its immutable source map.
- Environment: None; the files are read from the connector package and no network is used.

### Cross-repo prerequisites (SCION-CONNECTOR-CONTROL-R037 to R044)

Operation contracts for erpnext, uptime and container-manager are recorded as `access_contracts.ttl` plus a fixture. The engine's virtual mappings read equal rows. The five access kinds (MCP, A2A, REST, GraphQL, virtual-graph) are declared by `ACCESS_KINDS`; only `virtual_graph` is new. The engine reads sources at query time and never copies them.

### Tool contract facts (SCION-CONNECTOR-CONTROL-R045)

Data flow: tool declaration (`eg.annotations` in `_meta`, or MCP `ToolAnnotations`) → `_annotations_from_mcp` (`scion_sdk/artifacts/annotations.py:94`) → `ToolContractFacts` builder → `_tool_entry` (`scion_sdk/artifacts/tools.py:34`) → `build_content_pack` (`scion_sdk/artifacts/pack.py:127`) → `ConnectorPackClient` (R001) → engine tool-subset decision and the agent-utilities run loop.

Types and fields. `ToolContractFacts` holds `read_only` (boolean), `side_effects` (closed set `none`, `workspace_write`, `external_write`, `network`), `arg_schema`, `schema_tokens` and `declared_by` (`connector`, `mcp_hint`, `default`). The engine and the run loop read these names. They define no second spelling.

Attach point. `_tool_entry` already builds the canonical body and the annotations in one place (`tools.py:41`, `tools.py:58`). The facts builder runs there. The declaration side is `source_meta` on the read tool; the server serves it at `connector://resources`. No file holds these facts.

Failure and refusal. An undeclared tool gets `read_only = false` and `side_effects = {external_write}` with `declared_by = default`. A contradictory declaration (read-only with a write effect) raises `MalformedArtifactError`. A self-declared `read_only` without a fixture yields the `unproven` verdict and no pin. A fixture that records a write yields the `read_only_violation` verdict.

Reuse. `_TOOL_HINTS` (`annotations.py:17`) maps `readOnlyHint`, `destructiveHint` and `idempotentHint` already. `is_destructive_action` (`scion_sdk/mcp/action_dispatch.py:112`) classifies destructive operations. `canonical_json` and `canonical_input_schema` supply the body that `schema_tokens` measures. No token size exists in the SDK today, so `schema_tokens` is new. `_TOOL_HINTS` also drops `read_only_hint` into the generated `PackAnnotations`, which lacks `side_effects` and `schema_tokens`. The generated type is new work in the engine.

New. `ToolContractFacts`, `SideEffect`, `schema_tokens`, `ToolFixture`, `check_read_only`, and the manifest rendering. The SDK records no fixtures today (`certify_connector`, `certification.py:123`, compares pins only). R045.9 therefore creates the fixture type before the check.

Decisions.

- The safe default is `read_only = false`. The rejected alternative infers `read_only` from a `get_` or `list_` name. A name guess can mark a writer as safe.
- An MCP hint is recorded as self-declared and needs a fixture. The rejected alternative trusts the server. Annotations are hints, not proof.
- The SDK computes `schema_tokens` once. The rejected alternative lets each consumer estimate size. That gives the engine and the run loop different numbers.
- The estimator divisor is a named default. A measured tokenizer count may replace it.

Cross-repository rows. Depends on the `MEDULLA-TYPED-PACKS` row that adds `side_effects` and `schema_tokens` to the generated `PackAnnotations`. Unblocks the `MEDULLA-DECISION-ENGINE` tool-subset rows that read `read_only` and `schema_tokens` for the `HarnessConfig` allowed tool subset. Unblocks the `MERISTEM-HARNESS` run-guard row that runs read-only tools in parallel and reads the same envelope subset.

### Amendment: legacy token-file access (R046.8)

The file store refuses final-component symlinks and nonregular files. It restricts
the file descriptor before replacing token bytes. The approved broker and
served persistence obligations of R046 remain open.

### Scoped credentials and bounded PKCE (SCION-CONNECTOR-CONTROL-R035, R046)

Data flow: authenticated connector request -> qualified host grant -> SDK credential/PKCE transport -> approved vault receipt -> authorized provider call.
the Arbora identity row R023.1 through R023.6 owns scoped broker reuse, challenge lifecycle and persistence.
EG remains the decision and durable grant authority. The SDK validates injected binding facts; it creates no local approval or token database.
The exact binding includes tenant, owner principal, requesting principal/client, connector, provider, audience, scope set, resource and operation.
Compare each field against qualified request authority and the current grant before resolving either environment or vault references.
The authority port is injected by trusted host composition, not supplied as request JSON or inferred from host/process identity.
`CredentialProvider.get_secret` at `scion_sdk/credentials/provider.py:33` currently scopes vault paths by connector and treats environment references as process-wide.
It lacks tenant/client reuse grants. Extend that boundary; retain the existing credential resolver.
The existing `resolve_secret_reference` at `scion_sdk/credentials/resolution.py:43` remains the underlying resolution path.
Missing qualified authority yields `authority_unavailable`; missing usable credentials yields `credential_unavailable`.
Map `scope_denied` and `binding_mismatch` to host `reuse_denied`. Map `grant_expired` to expired; preserve revoked and unavailable dependency distinctions.
Never return resolved values to an agent transcript or public tool result. Inject them only into the approved transport's transient memory.

Missing credentials may invoke the one reusable PkceAuthManager only through an admitted host interaction policy.
The host owns pending operation identity, scoped single-flight, one-use state and vault persistence; SDK handles PKCE and bounded transport mechanics.
Consume the same broker challenge reference throughout browser opening, callback, exchange, persistence and continuation.
Do not create a second challenge authority or duplicate broker store. The host adapter is an explicit missing integration dependency.
Use the declared 64-character random verifier, S256 challenge and 120-second total deadline; a host may shorten the deadline.
Every awaited phase receives the remaining time. Browser opening failure returns `browser_launch_failed`; listener failure returns `callback_unavailable`.
No input channel returns `interaction_required` immediately; an available channel that times out returns `input_timeout`.
Headless input is an authenticated response containing the complete redirect result and state. Bind it to the original caller/client and challenge.
Never accept an unbound pasted code, a process-global code file or indefinite stdin polling.
Cancellation, expiry and replay invalidate state and stop listeners; cross-client input cannot resume another request.
Before exchange, validate state, client binding, redirect and the approved issuer/token endpoint configuration.
After exchange, apply the declared provider token profile below before persistence.
JWT/OIDC verification and opaque-token binding use distinct validation methods; neither may fall back to the other.
PKCE proves possession during exchange; it does not grant resource or credential reuse authority.
Readiness requires a confirmed host vault persistence receipt and fresh grant. Failed or ambiguous persistence never resumes the operation.
Refresh and restart use host-owned vault versioning and current grants; the SDK has no independent token cache authority.
Static-token connectors retain their mode but still require the scoped credential boundary when hosted for multiple callers.

The actual certify call site is `scion_sdk/certify/cli.py:142` invoking _oidc_auth at `scion_sdk/certify/options.py:35`.
_run_certification at cli.py:201 drives the existing command. _oidc_auth currently returns client-credentials authentication only.
The previous `build_outbound_auth` reference names no production function. Add the PKCE selection to the real options composition.
Register connector credential-missing handling through `register_tool_surface` at `scion_sdk/mcp/tool_surface.py:164` and existing `dispatch_async`.
Reuse governed HTTP, endpoint validation and credential references. PkceAuthManager and its host ports remain unimplemented.
For `no_credential`, the host projects `credential_missing`; preserve the shared challenge error names unchanged.
All new R035 children and the refined R046 children require real local issuer/callback and served connector evidence.

### Amendment: legacy loopback state (R046.7)

The legacy browser login binds its loopback callback to a fresh state.
It rejects missing, duplicate or mismatched values before storing a code. This does not
close the broker-bound, headless, persistence or served obligations of R046.

### Amendment: manual OAuth callback state (R046.10)

The legacy manual fallback accepts a complete redirect only when its target
and state match the active login. Raw codes cannot prove that binding and are
refused. Brokered asynchronous input and served persistence remain open.

### Agent-card discovery (SCION-CONNECTOR-CONTROL-R047)

The in-process card cache uses a named entry limit and least-recently-used
eviction. Cache hits and insertions detach their nested JSON from callers. The
absolute discovery deadline covers DNS and response streaming.

Data flow: `extract` (`scion_sdk/vendor_extractors/a2a.py:98`) -> `_collect_cards` (`scion_sdk/vendor_extractors/a2a_helpers.py:79`) -> `discover_agent_card` (new) -> governed HTTP client -> `A2AAgentCard` entity with provenance.

Types. `DiscoveredAgentCard` and `AgentCardRefused` are new. The entity shape is the existing one from `_card_entity` (`scion_sdk/vendor_extractors/a2a.py:34`) plus three provenance fields.

Attach point and caller. `_collect_cards` is called by `extract`, which the vendor extractor registry runs.

Failure behavior. A refusal skips that agent and reports the reason. The remaining cards still enter the change set.

Reused: `build_http_client` (`scion_sdk/http/client.py:288`) supplies the egress policy. New: the fetch, the etag cache and the provenance fields.

Decision. Discovery is a pull at extractor time. The rejected alternative is a push registry that each agent must call. That fails for agents that do not know the platform.

Cross-repository rows. The delegation rule that decides when to invoke an agent belongs to the harness owner (`AU-` prefix). It reads the recorded card by entity type `A2AAgentCard`.

### Agent-readable tool output (SCION-CONNECTOR-CONTROL-R048)

Data flow: certify command run loop -> `certify_connector` (`scion_sdk/certify/certification.py:75`) -> `check_readable_form` (new) -> verdict; and `ToolArtifactKind.list_entries` (`scion_sdk/artifacts/tools.py:64`) -> `_tool_entry` (`scion_sdk/artifacts/tools.py:25`) -> pack annotations.

Types. `ReadableForm` is new and extends `ToolContractFacts`. The question set is a list of question and expected-answer pairs held in a fixture file.

Attach point and caller. `_tool_entry` is called by `list_entries`, which `build_content_pack` runs.

Failure behavior. A missing question set refuses certification. A score below the named threshold of 0.8 is reported, not hidden.

Reused: `canonical_json` body building in `_tool_entry`. New: the form, the renderer and the scorer.

Decision. The score is the fraction of graded questions answered from the text form. The rejected alternative is a free-form model judgment, which cannot be replayed offline.

Cross-repository rows. The engine's tool-subset decision (`MEDULLA-DECISION-ENGINE`) may read `score` through the generated pack annotation; that field needs the `MEDULLA-TYPED-PACKS` row first.

### Count-based readable scores (R048.8)

The scorer counts already graded boolean answers and derives their ratio. It
does not evaluate answers or close the certification and pack obligations.
### Unscored readable forms (R048.4)

Certification refuses every declared readable form until it has graded
question scores. This includes tools outside the sync presets. A question-set
reference alone is not a score. Grading and pack wiring remain open.

### Payment challenge handling (SCION-CONNECTOR-CONTROL-R049)

Data flow: served operation -> governed client from `build_http_client` (`scion_sdk/http/client.py:288`) -> 402 response hook -> `PaymentGate.decide` (new) -> `ctx_confirm_destructive` (`scion_sdk/mcp/confirmation.py:159`) -> retry with payment header -> `PaymentRecord` entity.

Types. `PaymentChallenge`, `PaymentBudget`, `PaymentRecord` and `PaymentRefused` are new.

Attach point and caller. The hook attaches inside `create_http_client`. Connector operations that build a client reach it without change.

Failure behavior. Every refusal returns the original 402 response to the caller, with no payment header sent.

Reused: the approval prompt in `ctx_confirm_destructive` and the egress policy in the same client. New: the gate, the budget and the record.

Decision. Zero budget by default and approval on every payment. The rejected alternative is a standing allowance, which lets a prompt-injected request spend without a person deciding.

Cross-repository rows. The graph node type for a transaction belongs to the knowledge-graph owner (`EG-` prefix). The SDK emits the entity; its owner maps it.

### Caller-scoped context and progress (SCION-CONNECTOR-CONTROL-R050)

Data flow: served `tools/call` -> registered tool -> authenticated context binding ->
`dispatch_async` -> connector method -> ordered notifications -> terminal result.

Existing code: `create_mcp_server` in `scion_sdk/mcp/server.py:88`
builds the served MCP boundary. `_register_condensed` in
`scion_sdk/mcp/tool_surface.py:97` invokes connector registrars.
`_build_tool` in `scion_sdk/mcp/method_tools.py:141` receives a context
and calls the client method. `dispatch_async` in
`scion_sdk/mcp/action_dispatch.py:218` guards destructive actions.
`ctx_confirm_destructive` in `scion_sdk/mcp/confirmation.py:159` denies
missing context; `ctx_log` at line 136 forwards client logs.

Reachable today: no. Registration, dispatch, logging and elicitation are reachable.
The shared typed context, ordered progress sender and terminal metadata are missing.
The direct method wrapper does not forward context to its client method.
Condensed registrars do not enforce context delivery to every handler.

Reuse the existing registration and dispatch paths. Add request binding at server
invocation and validate context support during registration. Registration must refuse
a tool that cannot receive context. Keep transport context out of the public tool
argument schema. Bind identity from authenticated server state, never tool arguments.
The method wrapper must use the same context adapter as condensed handlers.
The adapter passes context only through a declared typed parameter.

The request-local cache primitive accepts only caller-admitted transient values.
Its owner binds the authenticated context and enforces the value exclusions below.

`request_cache` keys include tenant, actor, connector, operation, normalized argument
digest and authorization scope. The cache holds typed transient values only.
Clear it on terminal completion, cancellation or deadline. Never cache approvals,
credentials or effect results. Cross-request reuse requires the existing owning
service; this context creates no knowledge store or workflow memory.

`ordered_progress` assigns sequence numbers under one per-request asynchronous lock.
Emitted completion values must be finite and strictly increase, including when total is unknown.
Under the same lock, suppress equal completion notifications and refuse decreases.
Internal terminal summaries may update separately; never invent progress increments for message changes.
A total, once set, cannot change.
UTF-8 messages are capped at 4096 bytes and redacted before transport.
`bounded_delivery` permits one outstanding send per request and a five-second send
deadline, capped by the remaining request deadline. These named limits are configurable.
Backpressure awaits the send; it creates no unbounded queue. No notification follows
a terminal result. With no token, update the terminal summary without sending.
Cancellation stops new work and records any already-started effect as uncertain.

EG owns the approval decision; Arbora authenticates its exchange and returns the decision unchanged.
The SDK checks its binding to tenant, actor, operation, argument digest and expiry.
Interactive elicitation is an input to that decision;
a truthy payload is not authorization. Reuse the governed write-back adapter for
source mutations, reservation, deterministic idempotency and restart recovery.
Transport retry never retries an effect blindly. A duplicate request with the same
bound effect key resolves through its durable receipt. Changed arguments under that
key refuse. Progress delivery is not a durable event log and is not replayed after reconnect.
Reconnect result retrieval has an explicit producer requirement gap.
EG must own a durable mapping from the stable request identity to the terminal result and effect receipts.
Arbora must serve an authenticated read of that mapping.
The mapping must bind tenant, actor, connector, operation, argument digest, change-set ID and effect idempotency key.
No established producer operation or SDK adapter for that mapping is identified here.
`the Arbora a2a row R006` defines invocation and confirmation, not result retrieval.
Until those producer requirements and their SDK binding exist, reconnect recovery must return `recovery_unavailable`.
It must not synthesize a result, reconstruct one from transient progress or repeat a source effect.

Existing effect recovery is narrower: `MedullaWriteBackLedger.get` and `receipts`
in `scion_sdk/writeback/medulla.py:43` and line 73 read generated EG records.
`DurableWritableConnector.apply` at `scion_sdk/writeback/connector.py:75`
uses those records to prevent repeated effects. Its `reconcile` method at line 96
records a reconciliation observation. These methods do not map an MCP request to its terminal result.
Keep governed effect recovery; do not present it as served reconnect result retrieval.

Decision: attach context to the existing served call and dispatch boundary.
Rejected alternative: a separate progress service and effect retry queue, which
creates another authority for call state and mutation outcomes.

Cross-repository rows: `the Arbora a2a row R005.4` serves EG's admission verdict unchanged;
`the Arbora a2a row R006` owns invocation and confirmation. `the Medulla orch-vocab row R013` owns durable trace
records. `SCION-GOVERNED-WRITEBACK-R004` owns approval-bound effect idempotency.
Consumers: AU runs the received action; WebUI renders received progress.
Neither consumer selects connector routes or creates approval decisions here.

References: this contract derives from connector context and MCP progress needs.
No research-paper claim or benchmark is needed for these two source candidates.
The [MCP progress specification](https://modelcontextprotocol.io/specification/2025-06-18/basic/utilities/progress)
requires each notification's progress value to increase, even without a known total.


### Connector-bound grants and provider token profiles

This shared contract refines the Arbora identity row R023 and SCION-CONNECTOR-CONTROL-R035/R046. Implementation still needs the required runtime wiring.
The exact credential-use tuple includes tenant, owner principal, requesting principal/client, connector, provider, audience, scopes, resource and operation.
The host derives connector from authenticated admission and the certified target connector registration, with its immutable registry revision.
A caller's connector ID is only a requested target; it cannot populate the trusted binding or current grant.
Compare the admitted connector with the grant, challenge, vault ownership tuple and SDK transport before any secret resolution or exchange.
Missing, forged or mismatched connector identity yields SDK `binding_mismatch` and host `reuse_denied`, with no credential or provider activity.
Changing connector requires a matching new grant, even when principal, client, tenant, provider and scopes remain identical.

ProviderTokenProfile is trusted configuration pinned by profile ID and revision in the grant and ceremony.
It declares issuer/provider authority, client, permitted resource audiences, consent scope ceiling and separate ID/access/refresh token representations.
Representations are jwt or opaque. OIDC ID tokens require jwt; access and refresh tokens may use either declared representation.
The profile also declares required validation fields, opaque binding mode, trusted introspection endpoint and validity/reuse bounds.
Never infer representation from token punctuation, client input or an unsuccessful signature verification. An unknown profile refuses without fallback.

For JWT tokens, validate the allowed algorithm, trusted signature key, issuer and token-role-specific audience and validity claims.
An OIDC ID token binds the client audience and ceremony nonce; access-token audiences bind approved resources.
Require the profile's claims, including expiry for JWT/OIDC; reject missing claims, wrong issuer/audience, bad signature, expiry or nonce mismatch.
Validate any provider tenant/account/consent claims against the established binding when the profile requires or returns them.
An ID token proves identity; it is not an access token and cannot be injected into a provider API request.

For opaque tokens, trust only an authenticated exchange with the configured provider endpoint under the bound client and PKCE ceremony.
Record the provider response's authenticated account, granted scope and validity metadata. Never decode opaque bytes or invent issuer/signature/expiry claims.
The profile selects `exchange_bound` or `introspection_required`. Its binding policy must establish the required account, audience/resource and consent evidence.
Exchange-bound evidence comes from the admitted authorization request and authenticated provider response under the declared provider contract.
If that contract cannot establish a required binding, refuse; successful transport alone is insufficient.
Required introspection uses the configured trusted endpoint and authenticated client, requires active=true and validates all declared binding fields.
Inactive, contradictory or missing required introspection evidence refuses. Unavailable required introspection never falls back to exchange-only acceptance.
Use provider expiry metadata when available. Otherwise apply a bounded host use lease; never describe that lease as provider token expiry.
No reuse outlives the current grant or profile validity policy. Refresh tokens go only to the bound provider token endpoint.
Refresh preserves connector, issuer/provider, client, tenant, account, audience and consent ceilings; any required missing evidence refuses.

Host tenant and requesting identity always come from authenticated admission and EG authority, including for opaque provider tokens.
This profile applies to outbound provider credentials only. the Arbora identity row R017 API bearer admission still requires its signed tenant claim.
The broker stores profile revision, validation method, binding digest and provenance for validity metadata alongside the vault receipt.
Opaque exchange metadata and host lease bounds remain distinct from signed JWT claims in evidence and logs.
Map profile errors to `invalid_token_profile` or `token_validation_failed`; required introspection failures use `introspection_unavailable` or `token_inactive`.
These shared typed refusals stop persistence readiness and operation continuation; no token, code or raw introspection body enters public output.

### Condensed registration and JSON loader migration (SCION-CONNECTOR-CONTROL-R020.1)

JSON tag-loader migration inventory binds each loader to its source and target operation. The SDK supplies the reusable census and the served parity gate. Preserve the one-tool-per-operation default (R020), its derivation (R026) and explicit callbacks (R032) across both source and replacement registrations. Migration must prove that all operations, schemas, tags, authorization and refusals survive the move. The gate compares source and target servers end-to-end before replacement.

Data flow: inventory → parity gate → operation comparison → schema/tag/auth/refusal check → served tools/list and tools/call → backend assertions.

### Amendments

### 2026-10-12: native status and packaged resources (SCION-CONNECTOR-CONTROL-R005)

The server factory registers the exact operational resource `connector://status`.
`ResourceArtifactKind.list_entries` excludes that endpoint before reading packaged content.
The capability resource remains a template, outside `resources/list`; capture does not list template instances.
No other `connector://` resource is exempt. Unknown schemes and malformed packaged bodies still fail validation.
The existing generated archive builder remains the sole archive and hash implementation.
`tests/test_mcp_native_primitives.py` exercises actual factory registration, transport, packaged content capture and unknown-resource refusal.

### 2026-10-26: typed MCP App resource capture (SCION-CONNECTOR-CONTROL-R073)

MCP Apps are an additive extension of the existing `resource` artifact kind.
`ResourceArtifactKind` captures bounded `ui://` resources without filtering
them out or opening a generic URI allow-list. The capture accepts the standard
`text/html;profile=mcp-app` MIME type. It also accepts the existing
connector-compatible `text/html` form and preserves independent
`ServerIdentity` provenance. It refuses unknown URI schemes, non-HTML types,
empty bodies and invalid provenance. The pack builder maps the extension to
the generic `resource` entry kind. It leaves the declaration schema unset for
HTML bodies. The test
captures SearXNG `ui://searxng-mcp/search.html` through the MCP listing and
content-pack path in `tests/test_mcp_app_resources.py`.

<!-- spec-definition-patch:sdk5-r007-major-version-plan -->
### SDK:5 - major-version compatibility gate (R007.1-R007.6)

### Existing attachment and missing dependency

`scan_many_packages` and `PackageScanResult` currently report Python import-scan findings. They do not test target-major compatibility, produce receipts, or gate pin writes. No fleet-upgrade command or dependency-pin gate exists. R009 through R013 track five package batches. Their manifests and lockfiles lack one shared SDK gate. The producer, authorization, rollout entry point, and per-package pre-write attachments remain missing.

### Required dependency order

1. Resolve the complete package inventory and transition inputs. Bind each package to its repository, source commit, current pin, and dependency-file preimage. Bind the target major and immutable artifact digest. Canonicalize entries and hash the inventory. Stop if completeness is unknown.
2. Define the transition, inventory, receipt, and gate models under R007.1. Evaluate every package against the target artifact in isolation under R007.2. Do not change tracked pin files. Record one complete receipt per package.
3. Implement fleet authorization under R007.3. Check exact receipt membership and bound inputs. Refuse missing, duplicate, extra, failed, incomplete, cancelled, stale, or mismatched receipts.
4. Attach fleet preflight before the first pin write. Recheck each package authorization and preimage before its writer's first write. Require both checks in R009 through R013. Incompatible, missing, or stale preflight receipts block all writes and preserve all pins. A later package race refuses that package's write. Report applied/refused packages and reconciliation_required. Align with `the Pipelines release row R001.8` through `the Pipelines release row R001.12`. Do not imply rollback of earlier writes.
5. Record credential-free transition, inventory, receipt, suite, and consumed authorization evidence under R007.5. Record each writer outcome and any partial/reconciliation state. Preserve fingerprint, live-contract, and migration acceptance.
6. Prove passing and preflight-refusal flows through the real rollout entry point. Also test a writer-B preimage race after writer A commits. Assert B has no write and the result requires reconciliation. Do not assert rollback of A. Keep the plan blocked until producer and consumer attachments work.

### Acceptance dependencies

R007.1 precedes R007.2; R007.2 precedes R007.3. R007.3 and R007.4 precede R007.6. R007.5 records their bound inputs and decisions. R007.3 precedes each R009 through R013 package-pin migration. Preserve their existing migration and import-scan requirements. This plan claims no completed migration or runtime evidence.
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-consolidated-primary-20261012-plan -->
### Consolidated SDK owner definitions

### SCION-CONNECTOR-CONTROL-R051
1. SCION-CONNECTOR-CONTROL-R051.1: Define SandboxProvisioner. It consumes Arbora ProvisionRequest. It returns ProvisionResult with allocation ID, actual instances, observed image/platform, state, timestamps, and provider receipt.
2. SCION-CONNECTOR-CONTROL-R051.2: Allocate once per stable operation ID. Reconcile uncertain results before retry. Transport loss never proves no allocation.
3. SCION-CONNECTOR-CONTROL-R051.3: Plan scion_sdk.ports.sandbox.SandboxProvisioner. Route AU sandbox access through Arbora agents.run and NativeWorkItemAdmissionProtocol/CapacityLedger. Call the SDK adapter, then return its receipt to Arbora. This producer and binding are absent.
4. SCION-CONNECTOR-CONTROL-R051.4: Refuse unsupported profiles, missing grants, expired requests, and conflicting replay IDs before provider calls. Reconcile unresolved outcomes before retry. Unsupported combinations allocate nothing.
5. SCION-CONNECTOR-CONTROL-R051.5: Bind request/result digests, adapter version, matrix revision, operation/allocation IDs, instances, state, timestamps, and reconciliation. Exclude credentials and secret values.
6. SCION-CONNECTOR-CONTROL-R051.6: Future served tests enter Arbora agents.run. Use a disposable certified adapter. Observe instances and independent readback. Test unsupported profiles and response loss without duplicates.

### SCION-CONNECTOR-CONTROL-R052
1. SCION-CONNECTOR-CONTROL-R052.1: Define VisualObservationEnvelope. Include observation ID, modality, source operation, and frame or sequence. Bind capture time, content digest/reference, tenant/run/request scope, and schema revision. Keep payload behind governed references.
2. SCION-CONNECTOR-CONTROL-R052.2: Pass ordered observation references to the next authorized step in the same run. EG owns durable storage and retention. SDK request_cache is not cross-request memory.
3. SCION-CONNECTOR-CONTROL-R052.3: Bind create_mcp_server tools/call through tool_surface or method_tools and dispatch_async. Forward the observation to EG state, then AU. The current SDK path lacks this producer and binding.
4. SCION-CONNECTOR-CONTROL-R052.4: Refuse expired, invalidated, uncommitted, unauthorized, cross-tenant/run, and wrong-schema references before provider calls. Never substitute another request's cache.
5. SCION-CONNECTOR-CONTROL-R052.5: Bind the digest, source/frame, producer operation, tenant/run, schema revision, retention decision, and consumer step. Exclude raw visual content and secrets.
6. SCION-CONNECTOR-CONTROL-R052.6: Future served tests cross MCP tools/call, EG state write/readback, and AU next-step use. Prove same-run reuse, cross-run isolation, and stale-reference refusal.

### SCION-CONNECTOR-CONTROL-R053

Component: SDK environment declaration producer

Depends-on: SCION-CONNECTOR-CONTROL-R016, SCION-CONNECTOR-CONTROL-R029, [Arbora host contract](https://github.com/Knuckles-Team/arbora/blob/7af96428d92ffbdd963515f7b129d1ad4132e462/specs/host-composition-boundary/spec.md)

Code: ../../scion_sdk/config/__init__.py:35

Code: ../../scion_sdk/config/__init__.py:75

Code: ../../scion_sdk/credentials/resolver.py:36

Code: ../../scion_sdk/mcp/tool_surface.py:102

Code: ../../scion_sdk/config_git.py:8

Implement environment_declarations(*, source_revision, dynamic_bindings=()) in the existing public config module.
Return EnvironmentDeclarationExport with the immutable declarations tuple and EnvironmentDeclarationReceipt.
An available export requires receipt outcome available and an empty unresolved_call_sites list.
On refusal, raise EnvironmentDeclarationError carrying a refused receipt and no declaration fragment.
Use null for unavailable revisions or digests; never substitute empty-set digests.
This result is a public SDK transport container, not a replacement host manifest.
Arbora must wrap those exact row fields under its schema_version and declarations keys.
Its R010.2 composer must call this export before R010.3 startup validation and R010.4 conditional resolution.
The planned host implementation must import the public config module, never SDK private configuration internals.
The export and host composer are absent today; implementation acceptance remains pending.

EnvironmentReadBinding must identify a source call site, owning distribution and exact input name.
It must reference the owner's declared condition, type, default and sensitivity constraints.
Resolve conditions using the host contract's typed condition representation; never evaluate expression strings or environment values in the export.
If that representation cannot express an owner condition, return an unsupported-condition refusal and retain the producer dependency.
Do not infer requiredness or secret status from the current process environment.
Validate the supplied immutable source revision against the pinned package artifact used by the fixture or composition root.

Build the census from all tracked SDK Python files and declared dependency read paths.
Record path, line, source digest, accessor form and resolved literal or explicit dynamic binding.
Classify the implementation of setting as an accessor whose callers must all be bound.
Do not count its generic key argument as an independent declaration or ignore unbound callers.
The config and visibility readers are only part of this census.
Include runner, server, parser, registry, auth, credential, ingest, TLS and privacy readers.
Dynamic families include library_state's base_setting, tool_surface's derived tag name, network_inputs' setting_name and credential env-reference targets.
TLS prefix/suffix combinations also require explicit owner bindings.
config_git forwards an inherited environment after filtering Git selectors.
That forwarding is not a declaration producer; bind its downstream consumers or keep the forwarding edge unresolved.
An unreadable file, unresolved alias, indirect read or unclassified call site must block a complete export.

Deduplicate names only when types, defaults, sensitivity and required conditions agree.
Combine sorted call_sites for compatible declarations; a conflict must return a typed refusal.
Safe static defaults belong in declarations because the host schema requires them.
Live values, sensitive defaults and resolved credential references never belong in the export or its receipt.
Preserve existing setting coercion and precedence while the host performs stricter startup validation.

```mermaid
flowchart LR
  S[SDK source census and owner bindings] --> E[Public environment_declarations]
  E --> D[SDK declaration rows and receipt]
  D --> H[Planned Arbora manifest composer]
  A[Separate AU declaration producer] --> H
  H --> V[Host condition resolution and validation]
  V --> L[Launcher before listeners or children]
```

Implement the six R053 children in order: model, census behavior, public export wiring, refusal, evidence and served proof.
Use seed 53 for deterministic valid, missing, malformed, dynamic and disabled-component fixtures.
The real host fixture must import the SDK operation and observe actual listener and child-process counts.
SDK-only census checks cannot substitute for host launcher acceptance or claim AU producer completeness.

### JSON tag-loader migration

Component: Connector registration
Depends-on: SCION-CONNECTOR-CONTROL-R020, SCION-CONNECTOR-CONTROL-R026, SCION-CONNECTOR-CONTROL-R026.1, SCION-CONNECTOR-CONTROL-R032

Code: ../../scion_sdk/testing/fleet_migration.py:93

Code: ../../scion_sdk/mcp/server.py:88

Code: ../../scion_sdk/mcp/tool_surface.py:164

Code: ../../scion_sdk/mcp/method_tools.py:157

Code: ../../scion_sdk/mcp/action_dispatch.py:218

Existing code: `scan_many_packages` supplies the import scan. It does not list JSON registration loaders.
Existing registration and dispatch functions own both supported surfaces.
Reachable today: no complete loader inventory or served comparison gate exists.

The SDK must extend fleet_migration with JsonTagLoaderEntry and the deterministic census described by R054.1 and R054.2.
The caller must supply an explicit package set with immutable revisions and declared startup entrypoints.
Scan all tracked Python and JSON package assets, without excluding unreadable or dynamically resolved registration paths as clean.
An unresolved path blocks the gate until its explicit loader binding joins the inventory.
Inventory completion means every discovered loader and source operation has exactly one recorded disposition and target.
Each operation_mappings entry pairs source_operation_id with target_operation_id and target_registration.
Bind the paired schemas, tags, authorization references and refusals to that entry and include it in the inventory digest.
Use the existing schema normalization contract under R002 and R003 for comparisons.
Preserve array order where schemas define ordered tuples; do not erase meaningful schema differences.

The gate starts source and replacement servers in separate controlled fixtures through create_mcp_server.
Each fixture must use the same admitted principal, synthetic backend state, protocol and operation inputs.
An MCP client lists the served catalogs and calls every mapped operation through registration, authorization and dispatch.
Independent backend observations prove call counts and results.
Each connector owns its fixture and migration commit; the SDK owns the reusable gate and receipt format.
Missing fixtures or unavailable legacy transport block completion instead of producing passing empty comparisons.

Decision: R020 removes implicit mode selection, while R026 and R032 retain explicit registration opt-ins.
The verbose_register callback runs after operation and registrar tools; register_method_tools is the per-operation primitive.
Reject a blanket ban on explicit callbacks because it contradicts R026/R032 and removes supported connector behavior.
Do not change R026.1 confirmation or its producer dependencies.

```mermaid
flowchart LR
  S["Pinned connector sources"] --> I["SDK loader census"]
  I --> G["SDK served parity gate"]
  G --> O["Source server fixture"]
  G --> P["Declared Python registration"]
  P --> D["Existing authorization and dispatch"]
  D --> B["Controlled connector backend"]
  O --> E["Independent parity receipt"]
  B --> E
```

R054.1 defines the model. R054.2 classifies the complete inventory before R054.3 wires the served gate.
R054.4 supplies refusal cases; R054.5 binds reconstructable evidence; R054.6 proves the complete served matrix.
The acceptance test names in test-spec.md are planned paths, not existing runtime receipts.


Within each family, Model precedes Behavior and Wiring. Refusal and Evidence bind the same operation. Hot-path proof depends on all prior children.
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-confirmation-r026-1 -->
### SCION-CONNECTOR-CONTROL-R026.1 — negotiated destructive confirmation

Bind confirmation to the live MCP request protocol, canonical operation, and JSON-compatible arguments. Tested profile: FastMCP 4.0.11 with MCP 2.3.0; supported protocol cases are 2026-07-28 auto negotiation and the 2025-11-25 handshake-era client. Declare FastMCP >=4.0.11,<5 and MCP >=2.3.0,<3 for the new API surface.

Use an input-required form and request-state digest on the modern path. Use `StrictBool` with `Context.elicit` on the handshake-era path. Return a false pending result for legacy `if not await` guards. Both dispatchers propagate pending results and proceed only on exact `True`. Reject missing or unsupported context, incomplete or nonboolean response, stale binding, decline, cancellation, and errors. Exercise registered `tools/call` paths with `HTTPX MockTransport`. Send no provider traffic.
<!-- /spec-definition-patch -->
### Amendment: 2026-10-13 bounded schema disclosure

Extend SCION-CONNECTOR-CONTROL-R019 and SCION-CONNECTOR-CONTROL-R045 with schema manifests and bounded UTF-8 fragments. Providers and consumers import one public SDK contract. Each resource read checks the current authorized tool catalog. Manifests bind the operation, alias, source and exact schema bytes. Reconstruction refuses stale, corrupt, incomplete or mixed fragments.

These transport hashes do not replace certification pins or R002/R003 normalization in manifest/tool_schema.py. Keep native validation and confirmation in place. Tests cover native search, resource reads, authorization refusal, model schemas and fragment corruption. Arbora consumption and generation-bound invocation need separate evidence. Resource registration alone does not establish that evidence. This amendment is independent of modern confirmation. The R045 binding covers exact argument-schema transport only. It does not establish tool effects, token estimates, pack facts or certification.


### Amendment: 2026-10-13 API-key cookie isolation (R028.3)

Scope the policy to ApiKeyAuth because the SDK documents no provider cookie-session auth. Strip outbound Cookie and inbound Set-Cookie at the sync/async governed transport boundary. Preserve authentication, origin, TLS, redirect, and retry controls. Test sequential exchanges across status codes and concurrent use of one shared client with synthetic transports. Require downstream native MCP login and cross-caller acceptance against the immutable SDK revision.

### EG capability-to-existing-method bindings (SCION-CONNECTOR-CONTROL-R059)

Five existing EG public capabilities map to existing EG methods without new engine code. They are analogy search, blast radius, memory recall, ontology validation and design. AU legacy action mappings identify the bindings. Preserve R023 transport and refusal obligations.

### Native desktop operation port (SCION-CONNECTOR-CONTROL-R060)

Arbora grants host execution. SDK native desktop adapter handles background click/type/verification without cursor or focus capture, bound to grant scope. Operation port defines the boundary. Grant-bound refusal enforced.
### Host provider interface and cross-spec producer bindings (SCION-CONNECTOR-CONTROL-R061 to R060)

### R055.1-R055.6: Arbora host-management consumer → SDK provider interface → OS service/log adapters

The SDK defines shared typed service and log interfaces mapping operations to native tooling on Linux, Windows and macOS. Arbora host-management consumer queries the interface registry and runs platform-native commands. Service start, stop, restart and log-read operations are enumerated with unified parameters and return schemas across platforms.

### R056.1-R056.6: EG attestation → AU orchestration consumer → Arbora invoke validation

EG produces final attestation decisions tied to decision request digests. AU consumes and acts only on accepted attestations. Existing the Arbora fleet row R034.7-.12 identity bindings carry tenant and actor facts. New rows link certification outputs to AU orchestration inputs with complete identity binding.

### R057.1-R057.6: SDK/AU declaration producers → Arbora host manifest composer → launcher validation

SDK and AU each export immutable environment-declaration sets listing settings, secrets and indirect reads their components require. Arbora launcher composes and validates the merged declarations during startup. No live environment read occurs during export. Dynamic reads require explicit binding entries.

### R058.1-R058.6: Arbora deployment → default vault endpoint and root-bundle → all components checked

Arbora guided deployment selects default vault storage and enterprise root certificate bundle. The bundle propagates and gets checked at every touched component during startup. Certificate checking is mandatory, never bypassed. Guided setup documents the complete propagation matrix.

### R059.1-R059.6: Arbora component configuration → health state → alert evaluation

Component health endpoint states explicitly separate unconfigured components from degraded or failing enabled ones. Alert evaluation checks component enabled flag before issuing alert. Configuration state and alert gating are served in the host health response.

### R060.1-R060.6: EG scaling proposal → Arbora capacity application → applied-state receipt

EG supplies scaled-hosting proposals based on load and headroom premises. Arbora applies the proposal and confirms accepted scaling in hosted application state. Scaling actuation loop closes when applied state is recorded and acknowledged by EG.

### Connector packs authored as Turtle (R067)

Every connector ships one OWL/RDF ontology pack. The pack holds the domain ontology, the ingest contract, and the connector's features, tools, prompts and skills. The engine imports it as native relationships (`the Medulla typed-packs row R101`, `the Medulla typed-packs row R102`). Selection is an engine decision over that ontology. The SDK authors the pack and does not decide.

One typed `ConnectorPackDeclaration` per connector is the single source of truth. `ontology/mappings/source.yaml` is a generated view of it. Call path: certification command → `ConnectorPackDeclaration` → `emit_pack_turtle` → engine `ShaclValidate` preflight → `build_connector_content_pack` (`scion_sdk/artifacts/pack.py:196`) → `ConnectorPackClient` import → engine `ConnectorPack.Import`. A runtime domain ontology revision goes through the engine's `ImportOntology` operation (`the Medulla typed-packs row R103`).

Current state: the SDK compiles manifest YAML into ontology classes only (`scion_sdk/manifest/pack_turtle.py:138`). Mappings, keys, cursors, access, privacy and provenance stay in YAML and JSON. The SDK keeps a separate `ac:` access vocabulary that R067.2 retires. The tool fingerprint domain at `scion_sdk/manifest/tool_schema.py:31` names another package; R067.3 replaces it.
### SCION-CONNECTOR-CONTROL-R068 — connect-time contract resources

References: [the Medulla typed-packs row R104](https://github.com/Knuckles-Team/medulla/blob/main/specs/typed-packs-and-catalog/spec.md), [the Arbora fleet row R036](https://github.com/Knuckles-Team/arbora/blob/main/specs/fleet-catalog-and-tools/spec.md), SCION-CONNECTOR-CONTROL-R019, SCION-CONNECTOR-CONTROL-R067

Call path: connector start -> `register_connector_content` (`content.py:288`) -> `connector://resources`, `ontology://`, `shapes://` and `seed://` resources -> arbora multiplexer reads them on first connect.

The SDK serves the resources and notifies on change. The engine validates and stores them. arbora forwards changed resources.

### SCION-CONNECTOR-CONTROL-R069 — connection-protocol transports

The typed transport declaration and Turtle read path are delivered together. A declaration is not evidence that a transport exists; registry, certification enforcement and served engine proof remain separate.

References: [the Medulla federated-query row R073.2](https://github.com/Knuckles-Team/medulla/blob/main/specs/federated-query-and-reasoning/spec.md), [the Arbora fleet row R038](https://github.com/Knuckles-Team/arbora/blob/main/specs/fleet-catalog-and-tools/spec.md), SCION-CONNECTOR-CONTROL-R014.17, SCION-CONNECTOR-CONTROL-R040, SCION-CONNECTOR-CONTROL-R041, SCION-CONNECTOR-CONTROL-R042, SCION-CONNECTOR-CONTROL-R043, SCION-CONNECTOR-CONTROL-R044

One protocol stack has one implementation per role (`the Arbora fleet row R038`). The SDK owns connector client transports and connector server scaffolding. arbora owns serving and the multiplexer client side.

MCP and A2A have two roles each. MCP serving by a connector uses the SDK `[mcp]` extra (`SCION-CONNECTOR-CONTROL-R014.17`). MCP consuming by a connector wraps an external MCP server (`SCION-CONNECTOR-CONTROL-R040`). A2A consuming treats an external agent as a source (`SCION-CONNECTOR-CONTROL-R041`). A2A serving and MCP platform serving belong to arbora.

| Protocol | Authentication | Paging or streaming | Pushdown | Contract term | SDK transport |
|---|---|---|---|---|---|
| REST with OpenAPI | API key, OAuth 2.0, mutual TLS | cursor, offset, page | filter, project, sort, limit | `http_endpoint` | `scion_sdk/http` |
| GraphQL | bearer token, OAuth 2.0 | connection cursors | filter, project, limit | `graphql_query` | `scion_sdk/mcp/graphql.py` |
| gRPC | mutual TLS, bearer token | server streaming | filter, limit | `grpc_method` | to add |
| OData | OAuth 2.0, basic | `$skip` and `$top` | filter, project, sort, limit, aggregate | `odata_entity_set` | to add |
| SOAP with WSDL | WS-Security, basic | declared page elements | filter | `soap_operation` | to add |
| JSON-RPC | bearer token | declared page parameters | filter | `jsonrpc_method` | to add |
| MCP, consuming | OAuth 2.0, bearer token | result pages | filter, limit | `mcp_tool` | `scion_sdk/transports/mcp.py`, `scion_sdk/adapters/mcp_tool.py` |
| A2A, consuming | OAuth 2.0, bearer token | task artifacts, streams | filter | `a2a_skill` | to add beside `scion_sdk/ports/transport.py` |
| SPARQL endpoint | basic, bearer token | bind-join batches | filter, project, join, limit, sort | `sparql_endpoint` | to add |
| openCypher or Gremlin endpoint | basic, bearer token | result pages | filter, project, join, aggregate, limit | `graph_endpoint` | to add |
| SQL through ODBC or JDBC, PostgreSQL wire, Arrow Flight SQL | password, mutual TLS, token | cursors, record batches | filter, project, join, aggregate, limit, time_range | `virtual_graph` | `SCION-CONNECTOR-CONTROL-R044` |
| AMQP, MQTT, Kafka-protocol streams | SASL, mutual TLS | stream offsets | time_range | `stream_topic` | to add |
| Change data capture | source credentials | change positions | time_range | `change_feed` | to add |
| Webhooks | HMAC signature | pushed events | none | `webhook_event` | `scion_sdk/adapters/event_feed.py` |
| WebSocket and server-sent events | bearer token | stream frames | time_range | `event_stream` | to add |
| HTTP object API, SFTP, WebDAV | access key, SSH key, basic | listing pages, range reads | filter, project | `file_store` | to add |
| LDAP | simple bind, SASL | paged results control | filter, project, limit | `directory` | to add |
| IMAP and SMTP | password, OAuth 2.0 | sequence ranges | filter, project, time_range | `mailbox` | to add |
| CalDAV and CardDAV | basic, OAuth 2.0 | sync tokens | filter, project, time_range | `calendar_collection` | to add |

### Parity rows R780 to R782

R780 maps each retired agent-utilities harness module to its SDK module: identity, exceptions, `http.client` with `http.retry`, `tls.resolve`, `utilities` with `config`. R780.6 lists what has no SDK equivalent. R781 and R782 compose existing engine methods into SDK helpers and add no engine method.

### Amendment 2026-10-18: current-plan boundary models

R070 supplies the SDK-owned request and snapshot models assigned by the ecosystem boundaries standard's current-plan example. It preserves the wire fields of Arbora `api.ops.runs` at `2d62cd8` and the migrated the Meristem harness row R014 contract retained by the Meristem boundary row R043.4 and R043.5.1. The module owns boundary validation only. It imports neither Arbora nor AU and does not duplicate an EG record contract.

Arbora's the Arbora ops row R021.4.5 remains responsible for authenticated tenant/principal binding, current-time validation and refusal. EG owns records and live run leases. AU owns the real run state. Consumer migration and publication/readback remain dependent changes; this DTO slice does not make a reader available. A syntactically valid historical snapshot is permitted by the DTO and must still be refused by a live reader. No validity duration or run lease is fabricated here.

### Never-drop splitter, successor parity and actor forwarding (R020.3, R020.4, R902)

SDK 0.3.4 split action-routed tools instead of dropping them. SDK 0.3.5 and 0.3.6 stopped split tools from colliding with operation tools (R020.2). R020.3 states the never-drop rule. R020.13 states the successor rule: a release may rename, join or drop tools, and declares for each gone name its successor or `none` (it replaces R020.4).

R902 lets a tool declare that it needs an acting user. arbora forwards a delegated token for such tools (the Arbora identity row R028). The transport binds the user before the tool body runs.

### Amendment: 2026-10-23 declared auth client factory (R028.4)

The fleet inventory found nine hand-written auth shapes across 63 `auth.py` files. The SDK keeps the best variant of each in `scion_sdk.auth.declare`.

Static, client-credentials and delegation auth already refresh and redact. This amendment adds a rotated-secret retry for static credentials, the refresh-token grant and a cookie-session login. It adds one declaration surface over the TLS profile resolver.

R028.3 requires a separate explicit contract for cookie-session login, and `SessionLogin` is that contract. API-key clients keep cookie isolation.

### Amendment: TLS identity for pinned addresses (R028.1)

The standalone pinned transport must retain the logical HTTPS hostname for TLS
server-name indication and certificate validation after replacing the dial
address. A caller SNI override cannot change that identity. Preserve
the original Host header, including a nondefault port. The served TLS test
uses a trusted test CA and rejects a certificate for a different hostname.

### Amendment: retain unenumerable action routers (R020.3)

When registration cannot list a router's actions, keep the router on the
served surface and record `actions_unenumerable` in its split decision. The
caller can inspect why the tool stayed whole. Served acceptance invokes each
split action and the retained router through MCP.

### Amendment: canonical loopback host names (R028.1)

The standalone egress check compares host names without case or trailing dots.
Normalize the configured allowlist by the same rule before checking it. A
`localhost` spelling is still loopback when its case or trailing dot varies.
The check remains syntactic; the governed transport checks resolved addresses.

### Amendment 2026-10-27: OpenBao outbound transport

The resolver creates its own client without ambient proxy settings. It disables
redirects on every credential read, even when the caller injects a client. A
caller-supplied transport remains part of trusted configuration. This does not
deliver the host grant and authority binding in R035.1 through R035.6.

# Amendment: successor tool identity evidence

For SCION-CONNECTOR-CONTROL-R020.13, certification may compare two live connector
listings supplied by the operator. The check requires the same connector
identity and exact predecessor tool names. It rejects duplicate names and any
gone name that has no declared successor or `none`. The connector release owner
must enforce the check against an authenticated predecessor release. R020.13
remains open.

# Canonical tool schema estimate

R045.3 counts UTF-8 bytes in the canonical tool body and rounds up by the named
divisor. The helper does not publish pack annotations. The generated annotation
fields and capture wiring remain under R045.6 and R045.8.

### 2026-10-27: deployed-workload contract evidence

R039 remains unverified by this repository's local evidence. The
container-manager contract selects `k8s_list_services`, which returns
deployment summaries. Its status is the source's `Available` condition; its
image field is the first container image reference. The fixture is generated
from a synthetic provider through the served MCP tool. It is not a recording
from a live cluster. The connector change landed in merge commit
`db08ad5123a1b12ef715d237d2d3aa6e49aac330` with green PR checks.

the Medulla cq-xsrc row R003.5 separately requires an approved virtual mapping to `:Service`
and `:ContainerImage`, shape validation and equal query rows. A connector
contract for `:Deployment` does not prove that engine acceptance.

### Resource descriptor admission

Pack capture validates each served data descriptor against the captured
connector ontology. It refuses unknown classes, access kinds, pagination
forms and literal credential values before building an archive. Derived
descriptors retain their proposed mapping status; validation does not approve
them.

### 2026-10-27: uptime monitor health evidence

The uptime-kuma-agent serves `uptime_kuma_service_health` and declares a
contract for `:UptimeMonitor` with name, latest status and last check. Its
fixture is generated through the served MCP tool using a synthetic provider,
not recorded from a live service. The owner change merged as
`1915fce3ef886c82ce17edbf9cb0d92bdfe50dfb` after green PR checks.
R038 remains open pending SDK-local evidence; the Medulla cq-xsrc row R003.4 separately
requires an approved mapping to `:Service` and engine query acceptance.
### Fresh-checkout CI evidence (SCION-CONNECTOR-CONTROL-R018)

The main-branch gate [run 40565896254](https://github.com/Knuckles-Team/scion-sdk/actions/runs/40565896254)
checked merge commit `406ffa4d92cbd2c83087547e12662eacae9f359a`. Its fresh
checkout passed strict mypy, the strict documentation build, and the full
test suite (1,921 passed and four skipped). The workflow contract test keeps
the main-branch all-files, type-check and documentation wiring visible.

### Release integrity is the pinned wheel digest (SCION-CONNECTOR-CONTROL-R650.1)

A connector release is checked by digest, not by key. The release pipeline
records the wheel, sdist and wheel content digests in the engine's sealed
release record; the runner compares the content digest a connector reports
against that record and refuses on any difference or absence. The content
digest covers every file in the wheel, so the live declaration and the
generated ontology need no separate signature.
No attestation leg is pending: digests are the only integrity mechanism. No key, signing token or operator-created file exists.

### Retry-After malformed header handling (SCION-CONNECTOR-CONTROL-R780.3)

Only ASCII decimal digits are valid delta-seconds. The client uses bounded
backoff for a non-ASCII digit. It does not raise while classifying the response.
The configured retry-after ceiling bounds oversized valid values.

### Exact tool coverage (SCION-CONNECTOR-CONTROL-R004.1)

The conformance kit compares the live tool names with the captured entries
before checking pins. Empty or non-unique collections and unequal membership
fail instead of reporting a vacuous pin match.

### Amendment: split read-class inheritance (R020.5)

A parent read-only hint does not prove that every router action is read-only.
A split inherits a read class when its name includes a known read verb. The action
name must also contain no known mutation verb. Mixed names such as
`get_and_update` remain unclassified. Unknown actions also remain unclassified
unless the connector declares an explicit per-action class. Split tool hints follow the
same conservative rule; the complete successor parity requirement remains open.

### Fleet scan completeness (R014.28)

The fleet import scan reports files or directories it did not inspect. An
empty or missing root, invalid source, traversal error or symbolic link cannot
prove migration. Duplicate package names refuse instead of overwriting results.

### Common dynamic imports (R014.29)

The fleet scan checks common `__import__` and `importlib.import_module` call
forms. A literal legacy package is an offending file. A nonliteral or relative
argument leaves the scan incomplete. Other runtime indirection remains outside
this static check and cannot establish fleet-wide migration by itself.

### Duplicate scan completeness (R015.1)

The duplicate-definition scan shares the fleet scanner's fail-closed source
traversal. It lists unscanned paths and reports clean only after a complete
scan finds no tracked definitions. The fleet-wide census remains open.

### Session origin and cookie scope (R028.5)

The session-login auth instance binds its first request origin. It refuses a
different scheme, host or port before login or dispatch, including redirects.
Governed sync and async transports enforce the origin on every request.
Unguarded HTTPX clients refuse session auth. The cookie jar applies domain,
path and secure rules.

### Amendment: air-gap governed transport (R780.7)

Both governed HTTP factories enforce `AIRGAP_MODE` at each request. They
accept local IP literals and localhost without DNS resolution. They reject
public destinations and configured proxies before a transport can send.
Malformed mode values also fail closed. An injected transport remains trusted
configuration. The other helpers in R780.6 remain open.

### Amendment: standard request headers (R780.8)

The SDK exports the standard User-Agent header from its HTTP client module.
The client merges a caller's headers without regard to header-name case.
A caller override replaces the standard value. The other missing R780.6
helpers remain open.


### Amendment: async callable retry (R780.10)

The async runner reuses the HTTP retry policy for bounded backoff. Callers
must affirm retry safety before repeated calls or fallbacks. Timeouts use
cooperative cancellation and never trigger another attempt. Permission and
validation failures also propagate without a fallback. Synchronous callable
timeout handling and the remaining R780.6 helpers stay open.

### Amendment: Requests session factory (R780.9)

A Requests-only SDK can use the optional Requests adapter. It returns a real
Session with TLS trust and finite timeouts. Each send enforces the air-gap
policy, including redirects. Callers select a resolved TLS profile.
The session ignores ambient proxies unless that profile permits them. The other
R780.6 helpers remain open.

### Explicit TLS settings (R780.13)

The existing resolver accepts an explicit mapping of TLS selector keys.
Profile selection reads only the mapping when present. Secret references
remain the credential resolver’s responsibility. This supports explicit config
without changing process state. Legacy AgentConfig projection remains open.


### Amendment: synchronous callable retry (R780.11)

The synchronous runner shares retry and fallback safety rules with the async
runner. It refuses a requested timeout before calling the operation. An
arbitrary blocking call cannot be stopped safely by the SDK. Other R780.6
obligations remain open.

### Amendment: explicit value expansion (R780.12)

The expansion helper reads only an explicit mapping. It never consults
the ambient environment. Existing coercion helpers continue to avoid implicit
expansion. This helper does not claim legacy automatic-expansion parity.

### A2A response correlation (R014.21.3)

The client checks each RPC envelope against its request ID and version before
reading the result. Polling remains bound to the task returned by the initial
send. A mismatch returns the fixed communication failure without peer content.

### Amendment: secret reference construction (R035.8)

`SecretReference` validates direct construction against its canonical target.
Its path, mount, field and version must match that target. The constructor
refuses traversal and malformed names before any resolver can run. The host
authority and served credential binding in R035 remain separate.

### Amendment: default payment limits (R049.7)

The existing X402 guard starts with zero per-payment and daily limits. A caller
must set both before it approves a positive challenge. This local guard does
not establish the served approval or durable accounting required by R049.
### Amendment: bounded readable rendering (R048.2)

The default renderer formats supplied fitted terms, effects and stated fit quality.
The caller may replace it, and `render_readable` enforces the declared character
bound on either renderer. Certification and pack wiring remain open.

### Request-local progress primitive (R050.8)

`OrderedProgress` serializes redacted notifications within the deadline.
The caller supplies the redactor and sender. Context authentication, request-cache
isolation and served binding remain the separate R050 obligations.

### Amendment: wheel content digest (R650.2)

The digest covers the files a wheel installs, from the wheel's `RECORD` at
release time and from the installed distribution at run time, which is also
hashed from disk. Installer files, bytecode and console scripts do not take part.

### Amendment: readable score bounds (R048.7)

A declared score is absent or a finite ratio from zero through one. This check
does not establish that any question was answered or close certification.

### Partial A–E fleet scan (R009)

A 2026-10-28 scan covered 22 connector repositories at the revisions below.
The package root comes from each connector entry point. A complete result means the static scanner found no retired import and left no
source unread. The scanner excludes `.venv`, `build` and `__pycache__`.
An incomplete result includes dynamic imports whose names are not resolved.
The scanner does not cover every possible form of runtime indirection.
This sample is not a full fleet census. It does not include per-package test
runs or proof of generated engine ingestion. R009 remains open.

| Repository | Revision | Package root | Repository root |
|---|---|---|---|
| `adguard-home-agent` | `a9175684cbc270ef8f367221789eb2c34ffc7363` | complete | incomplete |
| `ansible-tower-mcp` | `4c51708027e412ae28b662ee7471e09ad1f7c28a` | incomplete | incomplete |
| `archimate-mcp` | `ae40d92ecab999afc1867b3426f2c81cd8b7007c` | incomplete | incomplete |
| `archivebox-api` | `f5b57c8ff319b67c0b204f109061c49991427c52` | incomplete | incomplete |
| `aris-mcp` | `c5df897fa6e4ff561c21c5d57c74f513f0ff2e3d` | incomplete | incomplete |
| `arr-mcp` | `2a48e5d33f89014c7644b166ef329923f8997af1` | incomplete | incomplete |
| `atlassian-agent` | `c3366fa84def0e8dbec61c627cec1a6481222282` | incomplete | incomplete |
| `audio-transcriber` | `df6fc5e45a99ef6a573b57f58f73638ce565c188` | complete | incomplete |
| `audiobookshelf-mcp` | `28f426777c2c7fa4ba07bf78b377608285e990aa` | complete | complete |
| `bellwether-mcp` | `9bdbd54d36492f5bc447749c82b3d8f0ee639de0` | complete | incomplete |
| `caddy-mcp` | `0ab6f0e84bcf1060e2ed5c2c011ca1f2e33bd973` | incomplete | incomplete |
| `camunda-mcp` | `933b2f44838535b621b999b1499b076efe564978` | incomplete | incomplete |
| `ciso-assistant-api` | `6ff3f1eee2b772df793cc30f29855c31470d5730` | incomplete | incomplete |
| `clarity-api` | `797073611faf61be84858a414745a1ac1e45cff1` | incomplete | incomplete |
| `container-manager-mcp` | `db08ad5123a1b12ef715d237d2d3aa6e49aac330` | incomplete | incomplete |
| `craft-suite-api` | `3f05bac6fbf5fd32fd53ab2e04db96dae6ebd763` | incomplete | incomplete |
| `data-science-mcp` | `f03b94f79f4097d8153997311547a52ff9cca1e9` | complete | incomplete |
| `dockerhub-api` | `3bfb7b0471e8fab2d567641a1022d5b8ccf51c36` | incomplete | incomplete |
| `documentdb-mcp` | `cd5b4759974a002906ef85b5bc3480fbd1dd19c1` | incomplete | incomplete |
| `egeria-mcp` | `d6c0e954f2c21fcde036a5b5e98535927cf3f3d8` | incomplete | incomplete |
| `emerald-exchange` | `189fa9ad9eac34275ebfa6e364063d916668c586` | complete | incomplete |
| `erpnext-agent` | `9109962deb50c72b0315e022d3b4dbccf5a7c4d0` | incomplete | incomplete |

### Legacy token-key isolation (R046.9)

The file store hashes the complete key for its filename. Prior sanitized filenames cannot prove which key wrote them, so the store does not read them. Users of that legacy store must sign in again. Broker persistence remains open.

### Retry policy snapshot (R028.6)

The frozen policy copies the method and status sets at construction. It
requires an integer attempt count and boolean jitter. A caller cannot change
the admitted retry methods by mutating a set after validation.


### Upstream MCP registry (R914)

The registry is a generic SDK capability. A connector declares upstream MCP servers as data, and the SDK mounts them behind the connector's own server. The SDK names no vendor. Connectors do not reimplement the loader, the lifecycle, the health report or the drift check.

Live path: `run` calls `build_server`, which builds the server and the local tool surface, then calls `_serve_hooks`. `_serve_hooks` runs `attach_upstreams` when the `Connector` has `upstreams` or the overlay setting names a file. The loader validates each declaration, merges the overlay, and builds one transport per upstream. It adds one proxy provider per upstream to an aggregate provider with the namespace transform and the `ns:<namespace>` tag. Then it adds the aggregate provider to the server.

Reuse inventory: the framework's proxy, aggregate, namespace and visibility classes (verified in the locked framework version); `parse_secret_reference`, `resolve_tls_profile`, `validate_base_url_resolved`, `compatibility_fingerprint`, `elicitation_unavailable`, `serve_readiness`. New code is the `scion_sdk/mcp/upstreams/` package: `model`, `loader`, `overlay`, `stdio`, `http`, `bridge`, `tagging`, `gate`, `activation`, `pool`, `health`, `elicitation`, `drift`.

Decision, lifecycle: stdio upstreams are pooled per upstream and pool key, with `keep_alive` on the transport. A process per session would multiply processes by sessions and by upstreams. The upstream application keeps open-document state in its process, so the key includes the principal under authenticated HTTP. Idle reaping, a restart limit and a circuit bound the cost.

Decision, activation default: an upstream is `lazy` unless the setting `SCION_UPSTREAM_ACTIVATION` says `active`. A lazy start lists the local tools and four registry tools. A suite of 400 tools would swamp a model's context, and an unused upstream would hold a process. A gateway deployment sets `active`, because session-scoped activation may not survive a gateway that opens a new upstream session for each call.

Decision, namespacing: `<namespace>_<tool>` with a lowercase alphanumeric namespace, so the first underscore splits the name. Resource URIs carry the namespace as the first path segment.

Decision, confirmation: the registry is a pass-through. The upstream owns its own prompts, and a fleet gateway owns policy. A second gate in the middle would ask twice or hide a refusal.

Risk: a hidden provider still answers list calls in the framework. The gate subclass returns empty lists while no session has the namespace active, and `test_activation_is_per_session_lazy_and_capped` proves no process starts.

Decision, artifact exchange (R914.13): the proxy wraps each bound call in the exchange of `SCION-CENTRALIZED-CAPABILITIES-R043`. A pooled child receives its roots once, at spawn. So the exchange passes one input tree and one output tree as roots. Each call then works in its own run directory under those trees. The proxy rewrites relative path arguments into the run's output directory. The child writes there, and the exchange publishes what it finds. An absolute path passes through; the child's own roots still govern it.

Decision, declared tools (R914.14): a pinned release of an upstream always serves the same tools, so its list is data of the connector. The server lists it without the upstream, which makes the list complete at the first moment and in the pack. Activation served a model that reads the whole list; a caller that searches a catalog needs the list to be complete. The running upstream is compared with the declaration tool by tool, because one changed tool should not take the others with it.

### Connector surface contracts (R916)

Every connector accounts for its whole MCP surface, and its ontology records how the surface is used. The SDK owns the shared parts, so a connector writes declarations only.

Live path: `run` calls `build_server`, which calls `create_mcp_server` and then `register_connector_content`. That function adds the file resources of `ontology/` and, when `connector_contracts.py` exists, the rendered `ontology://<connector>/contracts.ttl`. The pack builder captures it as an `ontology` entry by its URI scheme. The pytest plugin runs `surface_complete` in every connector's test run; it builds the same server and checks the listings.

Reuse inventory: `register_connector_content`, the prompt meta of `SCION-CONNECTOR-CONTROL-R075.4`, the skills provider of `R075.5`, `build_server`, `orphan_classes` and the conformance `CHECKS`. New code: `surface_contracts`, `_surface_agents`, `_surface_complete`, `testing/surface_check` and one vocabulary file.

Decision, declarations in code: the contracts are Python values, not hand-written Turtle (`SCION-CENTRALIZED-CAPABILITIES-R027`). The SDK renders the Turtle when the resource is read, so no generated file is committed. The pipelines gate reads the same calls statically.

Decision, vocabulary rollup: each class extends an existing core class (`Procedure`, `TaskStep`, `ErrorDetail`, `SourceBackend`, `Role`). Individuals take the core types `Task`, `Tool`, `Prompt` and `Skill`. Neither the vocabulary nor the rendered file imports the core ontology.

Decision, backfill: `complete` drafts entries from what the server serves, so closing the gaps of an existing connector is mostly mechanical. It keeps every hand-written entry by value and never overwrites a prompt file.

Decision, prompts as agents: the `agent` object travels in the prompt meta under `team.knuckles/prompt`, so arbora builds an agent from `prompts/list` alone. The SDK prompt `connector-status` is platform-owned and needs no link.

### 2026-12-05: signing-key rotation and post-quantum migration (SCION-CONNECTOR-CONTROL-R901.7, R901.8)

The datapoint signature of R901 binds one process key for the life of the
catalog. Rotation and the migration extend the same module without changing
today's wire. `sign_envelope` wraps a datapoint, its signature, a `key_id`
and an `epoch` into one envelope; `verify_envelope` resolves the `key_id`
against the key table of `ARD_SIGNING_KEY_TABLE`. The table is the rotation
window: a retiring key verifies until it leaves the table, and a new key
joins before the switchover. Verification stays fail-closed, so an unknown
key, epoch or scheme refuses as `False`.

The migration adds the second signature of FIPS 204-class ML-DSA during the
transition. Each table entry names its scheme, `ed25519` by default, so a
consumer verifies either scheme per key and epoch while both are in the
window. The knob `ARD_SIGNING_PQ_SCHEME` stays on the classical scheme until
the pinned crypto dependency offers the primitive; its absence refuses with
`SIGNING_PQ_UNAVAILABLE` rather than weakening the signature.

Both rows are filed spec-only: the envelope, the key table and the refusal
codes are the contract, and the bound tests land in the commits that
implement them.

### First connector, executable tutorial and coverage report (SCION-CONNECTOR-CONTROL-R952, R953 and R954)

Pre-untangled design, one line per answer.

- Owner. This repository, unit `connector` for the command and the generator, unit `testing` for the coverage report, and `scripts/` for the two CI commands.
- Cohesion. The generator, its templates and its declaration parser sit together in `scion_sdk/connector/` because they change together; the coverage report sits beside the conformance checks it grades with.
- Dependency direction. The command imports the declaration and generator modules downward, the generated package imports `scion_sdk.connector` and `scion_sdk.testing`, and nothing in the SDK imports the generated package.
- Interface depth. One function `scaffold(decl, target)` hides the templates and the file layout; one function `build_report(roots)` hides the grading.
- Special cases. None. An OpenAPI input and a TOML declaration meet in the one `ConnectorDecl` and the generator never branches on which came in.
- State. None in the generator; the tutorial runner holds the loop position and the scratch folder for one run.
- Environment. The scaffold needs no network. The scripted ten-minute run needs a package index and runs only in the release CI job; the tutorial run needs local loopback only.

Choices made in the rows. The declaration is TOML because the interpreter floor reads it without a dependency. A single generator for both inputs is chosen over two. A generated package carrying its own tests is chosen over a post-hoc test harness, so the package passes its checks anywhere it is copied. A second generator that writes only a skeleton for hand completion is rejected: the ten-minute target needs zero hand edits. Running the tutorial through a markdown-extraction library is rejected: three marker comments and a 60-line parser keep the runner free of a dependency.

### Amendment: deterministic verb-derived effects (SCION-CONNECTOR-CONTROL-R960)

Pre-untangled design, one line per answer.

- Owner. This repository: unit `mcp` for the derivation (`scion_sdk/mcp/method_tools.py`), the table loader (`scion_sdk/mcp/effect_table.py`, new), the declaration merge (`scion_sdk/mcp/declared_effects.py`) and the served digest (`scion_sdk/mcp/data_resources.py`, `scion_sdk/mcp/declaration_resource.py`). The exceptions live in the declaration file of each connector.
- Cohesion. The verb machine, the exception table and the credential predicate change together and sit in `scion_sdk/mcp/`; the digest rides the existing `surfaces` map instead of a new schema field.
- Dependency direction. `method_tools` imports `effect_table` downward; `effect_table` imports only `scion_sdk.version` and the stdlib; nothing imports `pipelines_hooks` (the gate stays the consumer).
- Special cases. An absent `effects` list is an empty table. An unknown verb asks and is marked, and it stops the release of a connector with a declaration file, never its start (R960.7, R960.8). `EFFECTS` (hand-written tools, R943) and the exceptions (operation tools) are disjoint, and an overlap refuses `EFFECT_TABLE_ENTRY_INVALID`.
- Interface depth. `load_effect_table(package)` hides the schema, the codes and the merge; `operation_annotations(name, verb, ...)` keeps its signature and holds no name-token branch; `declared_effects(package)` keeps its return type and gains the operation-tool reads.
- State. None at runtime beyond the loaded table; the loader result is cached per package for the server lifetime.
- Environment. Everything runs offline; the gate builds the server in the connector's own interpreter (`scion_sdk.connector.build_server`), as it does today.
- Choices made in the rows. The exceptions are part of the declaration file, because one fact has one place. The digest uses canonical JSON, because `SurfaceDigest` is already a SHA256 digest over canonical members. The `write` middle state is retired for operation tools and kept for hand-written tools, because the verb machine has exactly two outcomes for each operation.
### Amendment: reads for the caller only (SCION-CONNECTOR-CONTROL-R968)
- Owner. This repository, unit `mcp`: the declaration (`scion_sdk/mcp/caller_only.py`, new). The filter sits in `scion_sdk/manifest/resource_derivation.py`, the check in `scion_sdk/certify/pack_check.py` (new).
- Dependency direction. The derivation reads the tool metadata and imports nothing from `mcp`. The check imports `connector` and `artifacts` downward.
- Special cases. A list tool and a get tool of one resource are declared separately; a mapped sibling keeps its own descriptor.
- State. None.
- Choices made in the rows. A code declaration beside the method is chosen over an entry in `effect_table.yml`, because that table admits exceptions to the verb rule and this is no effect. A silent skip of unmapped reads is rejected, because it hides a missing class.
- Release. The first release after 0.18.0. The connector changes follow that release.
### Amendment: agent coverage (SCION-CONNECTOR-CONTROL-R961)
Pre-untangled design, one line per answer.
- Owner. This repository: `scion_sdk/surface_contracts/coverage.py` (new) owns the table, its canonical form and its digest. `scion_sdk/surface_contracts/_agents.py` owns the findings. The builder owns the rendering of roles.
- Cohesion. The table, the acting-agent rule and the digest change together and sit in one module.
- Dependency direction. `_agents.py`, `scion_sdk/mcp/data_resources.py` and the builder import `coverage`; `coverage` imports the frozen declaration types only.
- Interface depth. Four functions: `agent_coverage`, `coverage_document`, `coverage_digest` and `load_agent_coverage`. Two call sites today: `scion_sdk/testing/surface_check.py` and `scion_sdk/mcp/data_resources.py`.
- Special cases. None. A mounted tool, a condensed tool and an operation tool are all one `ToolCoverage` line.
- State. None. The live table is computed on read; the packed document is a file in the wheel and never in the repository.
- Environment. Offline; the server is built in process with no upstream call.
The verb rule of R960.1 reads only statements (R960.6). A connector is rebuilt with it after it has its statements; until then it keeps its image. The verb trace is a tool of the build (R960.12) and not part of the server; the check (R960.8) and the library entries (R960.9) belong to it. The stop in the check (R960.7) comes with the declaration file (R963.1). Two reasons decide this. A connector without the file has no complete place to state an effect. About 1,000 tools stay unresolved in the first measurement, so a stop for all would hold back every connector that has one. The library entries come next, ordered by the number of tools that one entry resolves.
### Runtime of a declared connector (SCION-CONNECTOR-CONTROL-R963, SCION-CONNECTOR-CONTROL-R964)
- Owner: this repository, `scion_sdk/connector/` for the declaration and the runtime and `scion_sdk/testing/` for the comparison.
- Cohesion: the declaration models, the description reader and the call path change together. The builder stays apart and only writes declarations.
- Dependency direction: `scion_sdk/connector/runtime.py` imports `http`, `auth`, `config` and `mcp`. Nothing below imports it.
- Interface depth: a connector imports `run` and nothing else. Code modules get a bound client.
- Special cases: none for one system. A connector with one system is a map with one entry.
- State: the clients, limits, breakers and the last status of each system live in the server process. Nothing is written to disk.
- Environment: the start needs no setting and no network.
The order of the work follows the risk: `R963.1`, `R963.2`, `R963.6` and `R963.13` first, because every other row uses their shape. The fixture connector with two small made-up interfaces is the first proof. The comparison of `R964` comes before the first real connector moves.
A connector that has no `connector.yml` keeps its present form. The change that adds the file removes the former files, so no connector has two forms.
### Connector channels (SCION-CONNECTOR-CONTROL-R962)

Pre-untangled design for the rollup `SCION-CONNECTOR-CONTROL-R962`.

- Owner. The SDK owns the channel declaration, the server runtime and the client adapter. Connectors own their handlers. Arbora owns admission and relay.
- Cohesion. The package `scion_sdk/channel/` holds the spec, the session, the replay ring and the client. The handshake builder stays in `scion_sdk/mcp/declaration_resource.py`.
- Dependency direction. The channel package imports the scope registry of `SCION-CONNECTOR-CONTROL-R045.12`. It imports no connector and no arbora module.
- Interface depth. A connector calls `declare_channel` and writes one handler. The runtime owns numbering, replay, limits and heartbeats.
- Special cases. None. Every kind uses the same framing, resume and limits.
- State. The session machine is `channel-session` in `data-model.md`. The SDK stores nothing durable.
- Environment. Limits are fields of the `ChannelSpec`, not settings.

## Phase 2: Task approach

The rows `SCION-CONNECTOR-CONTROL-R936`, `SCION-CONNECTOR-CONTROL-R936.1`, `SCION-CONNECTOR-CONTROL-R936.7` and `SCION-CONNECTOR-CONTROL-R937` are part of the current release train: the current medulla release depends on them.

tasks.md holds one task line per active row, ordered producer first; rows that share no file are marked parallel by their order.

## Complexity Tracking

none

### Ranked call (SCION-CONNECTOR-CONTROL-R006.1)

Pre-untangled design, one line per answer.

- Owner. This repository, unit `decide`, as the client adapter. The order is medulla's choice.
- Cohesion. `ranked_choice` sits beside `bounded_choice` and `propose_writeback`: all three pass a question id and a received fallback.
- Dependency direction. `decide` imports `ports` types downward; callers import `scion_sdk.decide`.
- Interface depth. One function and one record; the runner method stays private to the unit.
- Special cases. None. A tool, a skill and an operation differ only by the question id.
- State. None; the call is stateless and evaluate-only.
- Environment. None.

## Build contract

Gates are the repository pre-commit and pre-push hooks (`uvx pre-commit run -c .config/pre-commit.yaml --hook-stage manual --all-files`): KISS limits from `.config/kiss.toml`, duplicate scans, type check, orphan-module and public-API-tested checks, and the spec hook. No scanner gaming and no duplicate implementation.

Rows R952 to R954 add pytest files and two scripts. Their time targets are starting defaults; the receipt of each run records the wall clock and the hardware class, and a measurement on this platform replaces the number in the same change.

## Production caller chain

Console scripts and connector imports reach the owners below; each row's Caller chain names its own path.

- `scion_sdk/__init__.py` (line 18): cited by 44 rows; its importers are named in each row's Caller chain.
- `scion_sdk/artifacts/pack.py` (line 58): cited by 29 rows; its importers are named in each row's Caller chain.
- `scion_sdk/connector/_serve.py` (line 23): cited by 26 rows; its importers are named in each row's Caller chain.
- `scion_sdk/testing/fleet_migration.py` (line 40): cited by 26 rows; its importers are named in each row's Caller chain.
- `scion_sdk/artifacts/tool_facts.py` (line 40): cited by 26 rows; its importers are named in each row's Caller chain.

### Connector lifecycle state machine

`scion_sdk/connector_lifecycle.py::transition` is the one function for connector readiness (SCION-CONNECTOR-CONTROL-R917). It owns the closed states `Unconfigured`, `CredentialsPending`, `Warming`, `Ready`, `Degraded`, `Backoff` and `Stopped` (terminal), and the edge table of R917.1. Every other pair raises `LifecycleTransitionRefused` (R917.2). `ConnectorHealth.lifecycle_state` is the one stored field. `ready` is derived: only `Ready` answers 200, and `Warming` answers 503 until the first proven cycle.

Entry points to attach points:

- Sync loop → `scion_sdk/runner/supervisor.py` (cycle outcome) → `RunnerHealth.record_cycle_success` and `record_cycle_failure` in `scion_sdk/runner/health_state.py` → `transition` with `cycle_ok` and `cycle_fail(n)`.
- Credential check → `RunnerHealth.record_credentials` → `transition` with `creds_ok` and `creds_bad`.
- Registry reload → `RunnerHealth.sync_registry` → `transition` with `registry_loaded` and `removed`.
- `GET /health/ready` → `health_server.py::_handler_factory` → `RunnerHealth.readiness` → renders `lifecycle_state`; `serve_readiness` in `scion_sdk/connector_hooks.py` and `scion_sdk/host/component_health.py` read the same field.
- Upstream registry → `UpstreamRegistry.readiness` in `scion_sdk/mcp/upstreams/health.py` → one machine per upstream (R917.6).
- `scion_sdk/resilience.py::CircuitBreaker.transition` (R918) → `cycle_fail` on `Open` and `cycle_ok` on `Closed`, wired in R918.3.

Wiring row: R917.3 and R917.4. Hot-path proof row: R917.7. `scion_sdk/ontology/connector_lifecycle.ttl` describes the states, events, guards and the refusal as subclasses of the core `StateMachine`, `State`, `Transition`, `Event`, `Guard` and `TransitionRefused` classes, with no `owl:imports` bridge. The breaker machine (R918) has states `Closed`, `Open` and `HalfOpen`, one stored field `CircuitBreaker.state` and one `transition` in `scion_sdk/resilience.py`; `before_call` is called from `scion_sdk/http/retry.py`.

The `scion-connector` console script reaches `scion_sdk/connector/scaffold_cli.py`; `scripts/run_tutorial.py` and `scripts/connector_coverage_report.py` are reached from the `ci` and `release` workflows; each row names its own chain.

## Cross-repo seams

- Agent coverage read by the coverage gate: `SCION-CONNECTOR-CONTROL-R961.1` to `R961.6`, consumer `PIPE-GATES-R134`; see [contracts/agent-coverage.md](contracts/agent-coverage.md).
- Agent coverage read at onboarding: `SCION-CONNECTOR-CONTROL-R961.6`, and `R961.9`, consumer `ARBORA-FLEET-R137`; see [contracts/agent-coverage.md](contracts/agent-coverage.md).
- The core property of the acting agent: `MEDULLA-ORCH-VOCAB-R002.6`, consumer `SCION-CONNECTOR-CONTROL-R961.9`; see [contracts/acting-agent-term.md](contracts/acting-agent-term.md).
- Preparation step of the fleet propagation: `RM-RELEASE-R015`, consumer `SCION-CONNECTOR-CONTROL-R961.8`; see [contracts/propagation-prepare.md](contracts/propagation-prepare.md).
- Connector SDK import boundary with meristem (`SCION-CONNECTOR-CONTROL-R067`, consumer `MERISTEM-RUN-R016`): counterpart contract [meristem specs/run/contracts/scion-sdk.md](https://github.com/Knuckles-Team/meristem/blob/main/specs/run/contracts/scion-sdk.md); local document `contracts/meristem.md`.
- Connector consumer of the upstream registry: `SCION-CONNECTOR-CONTROL-R914`, consumer `CONN-CRAFT-SUITE-API-APPS-R002`; see [contracts/upstream-registry.md](contracts/upstream-registry.md).
- Release digest seam with the release workflow and the arbora host (`SCION-CONNECTOR-CONTROL-R650.1.2`, consumers `PIPE-RELEASE-R019` and `ARBORA-HOST-R037`); see [contracts/release-digest.md](contracts/release-digest.md).
- Release record read by the runner: `ARBORA-HOST-R037`, consumer `SCION-CONNECTOR-CONTROL-R650.1.4`; see [contracts/release-record.md](contracts/release-record.md).
- Surface contracts read by the connector surface gate: `SCION-CONNECTOR-CONTROL-R916.2`, consumer `PIPE-GATES-R014` (its surface-gate children); see [contracts/surface-gate.md](contracts/surface-gate.md).
- Surface contracts generated by the connector scaffold: `SCION-CONNECTOR-CONTROL-R916.2`, consumers `US-CONNECTOR-BUILDER-R011.15` to `US-CONNECTOR-BUILDER-R011.18` (its surface children); see [contracts/surface-scaffold.md](contracts/surface-scaffold.md).
- Served contracts ingested by the engine: `SCION-CONNECTOR-CONTROL-R916.3`, consumers `MEDULLA-CQ-ORCH-R012` and `MEDULLA-SRC-AUTH-R001` (their surface-contract children); see [contracts/surface-engine.md](contracts/surface-engine.md).
- Block renditions and promotion, consumer `SCION-CONNECTOR-CONTROL-R937`; see [contracts/kv-renditions-and-promotion.md](contracts/kv-renditions-and-promotion.md).
- Portable ontology form recorded by the codec, providers `SCION-CONNECTOR-CONTROL-R936.1` and `R936.7`; see [contracts/portable-ontology.md](contracts/portable-ontology.md).
- Connector coverage report read by the pages site: `SCION-CONNECTOR-CONTROL-R954`, consumer `PIPE-PAGES-R105.2`; see [contracts/connector-coverage-report.md](contracts/connector-coverage-report.md).
- Served effect declarations read by the connector-effects gate: `SCION-CONNECTOR-CONTROL-R960.1` to `R960.3`, consumers `PIPE-GATES-R133.1` to `PIPE-GATES-R133.4` (the `connector-effects` gate of `pipelines_hooks/connector/effects.py`, enforced on pipelines main); the gate reads `scion_sdk.mcp.declared_effects.declared_effects` and builds the server with `scion_sdk.connector.build_server`, so the admitted POST reads and the refused table codes travel through those two seams without a pipelines change to the rule engine; see [contracts/served-effect-declarations.md](contracts/served-effect-declarations.md).
- Fleet rebuild carrying the effect tables without a connector commit: `SCION-CONNECTOR-CONTROL-R960.5`, provider `PIPE-RELEASE-R001.14` (`connector_sdk_rebuild_pipeline.yml`, `sdk-release` dispatch and daily check), consumer of `SCION-CONNECTOR-BUILDER-R043` (`sdk_pin`) and `SCION-QUALITY-RELEASE-R007`; see [contracts/effect-table-rebuild.md](contracts/effect-table-rebuild.md).
- Connector pack check run by the connector gates: `SCION-CONNECTOR-CONTROL-R968.2`, consumer `PIPE-GATES-R133`, whose child row for this check is not written yet; see [contracts/connector-pack-check.md](contracts/connector-pack-check.md).
- Governed actions (R955, R956, R957, R958, R958.1): the engine record `MEDULLA-ORCH-VOCAB-R821.4` provides the one approval record; see [contracts/governed-actions.md](contracts/governed-actions.md). New package `scion_sdk/governed/` holds the kind declarations (`kinds.py`), the executor (`executor.py`) and the client (`client.py`). The three kinds are `connector.effect` (R955), `connector.destructive` (R956) and `connector.payment` (R957). The SDK proposes and reads. Arbora approves, sends `begin` and records the result; the connector sees a signed proof at the gate of R944.
- Case lookup for the verifier port: `MEDULLA-DECISION-ENGINE-R911.8` provides, `SCION-CONNECTOR-CONTROL-R951` consumes; see [contracts/case-lookup-verifier.md](contracts/case-lookup-verifier.md).
- Instance data ships as the seed catalog, and contracts have one place to be read: `SCION-CONNECTOR-CONTROL-R999` to `SCION-CONNECTOR-CONTROL-R999.8` and `SCION-CONNECTOR-CONTROL-R999.10`, consumer `MEDULLA-TYPED-PACKS-R823`; see [contracts/pack-seed-catalog.md](contracts/pack-seed-catalog.md).
