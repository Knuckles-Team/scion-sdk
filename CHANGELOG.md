# Changelog

## 0.18.0

### Fixed

- `scripts/release_build.sh <commit> <out-dir>` builds the wheel and sdist from `git archive <commit>` and
  `scripts/check_distribution_files.py` fails a distribution that holds an untracked file such as bytecode
  (SCION-QUALITY-RELEASE-R008).
- The routed test site takes a `clock`, and `check_web_source` takes `arrival_times`, so a connector checks request spacing
  on the virtual clock its rate limiter uses (SCION-SOURCE-INGEST-R005.40.2).
- `EngineCompute.select_algorithms` reads the engine's typed SPARQL result (variables and typed terms) instead of an
  untyped list of dicts, so ontology-driven algorithm selection works against the 3.3.6 client (SCION-CONNECTOR-CONTROL-R014.23).
- The routed test server stamps a request when its connection arrives, so the web-source conformance spacing check does
  not depend on handler thread scheduling (SCION-SOURCE-INGEST-R005.40.2).

### Added

- The SDK's own ontology classes ship SHACL shapes generated from the ontology files (`python -m scion_sdk.ontology.shapes`),
  and `render_state_machine_shapes` and the scaffold give a generated machine ontology its shapes (SCION-CONNECTOR-CONTROL-R948).
- The connector builder moves into the SDK: the `scion-connector` command (`new`, `scaffold`, `regenerate`, `check`,
  `readme`, `brief`, `tool`, `name`) behind the optional `builder` extra, and the `connector-builder` skill shipped
  with the package (SCION-CONNECTOR-BUILDER).
- A connector states what its front page says in typed code: `PROFILE = ConnectorProfile(...)` in
  `<package>/connector_declaration.py` holds the sentence, three questions, one example call, the purposes and the
  settings. The README is rendered from it and the served tools, names every tool that changes or removes data, and
  `check` and the generated suite refuse a README that drifts (SCION-CONNECTOR-BUILDER-R047).
- A connector declares the effect of each hand-written tool (`EFFECTS` in `connector_contracts.py`); a dispatch call
  takes the effect of what is inside it, a declaration beats the verb, and a served tool with no declared effect fails
  certification (SCION-CONNECTOR-CONTROL-R941, R942, R943).
- Every generated connector declares what it provides (`DECLARATION`), ships a certification test and a lock file, and
  passes every contract validator on every repository `check` runs against.

### Security

- An approval for an effect-gated call is a structured proof bound to that exact call (tool, argument digest, caller and
  expiry), checked and spent once by the verifier port the host supplies. Any non-empty string used to pass; it is now
  refused `approval_unbound`, and with no verifier configured the call refuses `approval_verifier_unconfigured`
  (SCION-CONNECTOR-CONTROL-R944).
- An anonymous caller never redeems an approval (`approval_caller_anonymous`), and a tool reached without the serving gate
  refuses `approval_gate_required` instead of redeeming for itself, so a proof binds the served tool name on the one path.
- The verifier port returns the approver principal; an approval the caller gave themselves is refused `approval_self_approved`.
  The `approval_verifier` pytest fixture (`scion_sdk.testing.approval`) issues bound proofs for a connector's own tests.
- The browser sign-in ceremony is an explicit machine: a code is exchanged at most once and never after its deadline
  (SCION-CONNECTOR-CONTROL-R945). A source checkpoint has typed states and its cursor moves only with a committed batch
  (SCION-SOURCE-INGEST-R929).

### Changed

- The medulla floor is 3.3.6, the engine release the shipped core catalog is for, and every call site follows the 3.3.6 client: a
  submission answers a tagged outcome, so a quarantined batch raises `SourceQuarantinedError` (reason, rule, replay disposition; the
  evidence stays behind its reference) and never returns a receipt or moves a checkpoint; an identifier enumeration is sent as the
  engine's typed pages with its digest; a governed approval must be proposed under the change's own tenant; a pack preflight reads
  the typed validation report (SCION-SOURCE-INGEST-R004.47, R805.2).
- A source batch extension is a typed model, an index file outcome reports its `verdict`, and a pack import receipt carries
  the content digest.

### Fixed

- The engine capability check names what the medulla 3.3.6 client exports, so it no longer refuses `DescribeContract`,
  `VerifySourceQueryApproval` and `MeetingTranscriptRevision`, which the engine serves (SCION-CONNECTOR-CONTROL-R045.13).
- A `SKILL.md` nested under a skill's folder (a scaffold template in its assets) is no longer captured as a skill of its own, so a
  pack of such a skill builds.
- The shipped core catalog is regenerated for the medulla 3.3.6 engine (1583 classes, 904 properties) and records the medulla commit it
  was read from, so connectors are validated against the ontology the engine loads. `scripts/gen_core_catalog.py` follows the moved
  schema-sources crate and takes `--rev` and `--release`.
- The SDK's own ontology pack no longer has orphan classes: the access-contract classes extend `Specification` and the lifecycle
  guards (and generated guards) extend `Policy`, so the engine accepts the pack at provisioning (SCION-CONNECTOR-BUILDER-R011.8).

### Changed

- A generated source reads its typed tool by arguments (`params_style` args).
- The FastMCP skills provider is imported from `fastmcp.skills.provider`.
- A tool is named by a prompt only as a whole word.

## 0.17.1

### Fixed

- A connector that declares a link contract edge serves its `connector://resources` declaration again: the resource
  re-validates only the fields the declaration set, so a contract edge no longer carries its default target fields
  (SCION-SOURCE-INGEST-R926.3).
- Each link contract accepts the record types connectors actually declare, matched exactly and case-sensitively
  (SCION-SOURCE-INGEST-R926.1).
- No key is minted from a value that names no real thing: a URL without a network host, a loopback or unspecified
  address, a placeholder word, an all-zero hardware address or digest, or a no-reply mailbox refuses that one edge
  with `LINK_KEY_INVALID` (SCION-SOURCE-INGEST-R926.7).
- `person_key` strips a `mailto:` scheme (SCION-SOURCE-INGEST-R926.13).

### Changed

- `repository_key` keys only an `owner/name` path on a host listed in `LINK_FORGE_HOSTS`; with no hosts configured
  it mints no repository key (SCION-SOURCE-INGEST-R926.14).
- An incident id that is not a shared change-management number is namespaced by its emitting system,
  `incident:<system>:<id>`, through the new contract-edge `key_namespace` (SCION-SOURCE-INGEST-R926.5).

### Added

- An edge path selects one list entry by a field: `field[key=value].leaf` (SCION-SOURCE-INGEST-R926.3).

## 0.17.0

### Added

- Cross-connector link contracts: `scion_sdk.links` (`LinkContract`, `LINK_CONTRACTS`, `get_contract`,
  `normalize_key`, `make_normalizer`) and the 16 shipped contracts with their key functions and recorded
  fixture pairs (SCION-SOURCE-INGEST-R926.1 to R926.20).
- `EdgeSpec.contract` and `EdgeSpec.role` mint the shared `linkkey:<contract>:<key>` node; certification reports
  `link_edges` verdicts; a source report counts refused link keys (`link_refusals`, `link_refusal_samples`)
  (SCION-SOURCE-INGEST-R926.3, R926.4, R926.21).
- The core catalog's object properties (`declared_properties`, `resolve_property`) and the generated core
  catalog for connector parent selection.
- The Kerberos SPNEGO Negotiate auth helper (SCION-CONNECTOR-CONTROL-R028.4.1).

### Changed

- The connector client built by `client_factory` raises a stable refusal on an error status after its retries:
  429 `RATE_LIMITED`, 400 and 422 `INVALID_ARGUMENT`, 401 and 403 `UNAUTHORIZED`, other statuses `UPSTREAM_UNAVAILABLE`,
  timeouts `TIMEOUT` (SCION-CONNECTOR-CONTROL-R940). A connector that read an error reply as data now receives the
  refusal; one that maps declared error statuses must catch `HttpStatusError`.
- A source's `id_field` is read as a dotted path, and each source keeps its own field map; sources of one record
  type that disagree no longer share a record-type mapping, so a reference to that type refuses
  (SCION-SOURCE-INGEST-R927, R928).

### Fixed

- A GraphQL mutation retries only with a caller idempotency key.
- The extraction worker reads the unit's text and the engine's slice through the engine client.

## 0.16.0

### Added

- `scion_sdk.exceptions.RefusalError(reason, message)`: a connector raises its declared refusal and the caller
  receives the stable code, `"<reason>: <message>"` and `data={"reason": <reason>}`, not a plain
  `-32602 Invalid params` (SCION-CONNECTOR-CONTROL-R025.9).
- Runner jobs for ontology extraction, derived text and induction (SCION-SOURCE-INGEST-R921, R922, R923).
- A portable ontology schema codec with closed refusal codes (SCION-CONNECTOR-CONTROL-R936).
- The inference KV session applies the engine's promotion plan (SCION-CONNECTOR-CONTROL-R937).
- Signing-key rotation envelopes and a FIPS 204-class post-quantum transition window
  (SCION-CONNECTOR-CONTROL-R901.7, R901.8).
- The geospatial live-feed family: records, hint resolution, and its honesty and ethics refusals
  (SCION-SOURCE-INGEST-R018, R018.1).

### Fixed

- The extraction prompt carries the unit's source text, and a fact is kept only when it cites a span of that
  text (SCION-SOURCE-INGEST-R921.1, R921.3).
- The geospatial contract carries the seam's wire shape, refusals and owners.
- The signing rotation and post-quantum environment reads are declared.

## 0.15.1

### Changed

- The base install requires `httpx>=0.29.0` again. 0.15.0 held the floor at 0.28.1 because the arbora consumer
  installed a Telegram client that capped `httpx` below 0.29; arbora now takes `httpx` through `scion-sdk`, so
  the hold and its dependency exception are gone.

## 0.15.0

### Added

- The `agents` and `acp` extras pin the pydantic-ai stack once, and capability extras (`workspace`,
  `validation`, `system`, `terminal`, `graph`, `browser`, `media`, `observability`, `testing`,
  `testing-randomized`, `lint`, `release`, `docs`, `dataframes`) declare every shared dependency once at its
  newest release (SCION-CENTRALIZED-CAPABILITIES-R058, R059).
- Every fixture-fleet profile serves the scion-sdk release evidence (SCION-CONNECTOR-CONTROL-R932.1).

### Changed

- External dependency floors lift to the latest releases. `yfinance` stays below 1.8, which needs a `cffi`
  that `ccxt` excludes; the hold is recorded under the dependency exceptions of the centralized-capabilities
  research.
- The pinned import graph and its provenance are re-recorded for the new lock.

### Fixed

- The changelog carries the 0.14.2 section its version bump lacked, and the recorded import graph matches the
  lock again.

## 0.14.2

### Fixed

- A declared record class decides redaction before a field subject, so a web page entity keeps its location
  fields redacted while an unclassified endpoint record keeps its endpoint URL.
- Person names are classified by the owning record's semantic type, and organizational and infrastructure URLs
  stay unredacted.
- A dry-run preview of a destructive tool needs no approval.

## 0.14.1

### Fixed

- A connector served over a network transport with an auth provider no longer refuses to start. The build-time
  secret-redaction scan listed tools through the served-security middleware and was refused as an anonymous
  caller (`access denied: authenticated identity is required`); it now reads the tool list directly.
- The call ledger keys a request by tenant, session and request id. A JSON-RPC id is only unique within one
  client's session, so a second session's first call was refused with `recovery_unavailable`.
- Secret redaction keeps a typed refusal an error (`is_error`) and passes an input-required confirmation round
  trip (`InputRequiredToolResult`) through untouched, so a client that can confirm is asked and the call resumes.

## 0.14.0

### Added

- `scion_sdk.machine`: one helper links a connector record to the machine it describes.
  `observes_machine(record_id, kind, raw)` builds the `observes` relationship to the key anchor of a
  machine key (`uuid`, `serial`, `bmc` or `host`); `machine_key_anchor` returns the anchor id the engine
  derives; `OBSERVES_RELATION` declares the relation on a connector resource; `MachineKeyRefused`
  carries the kind and the reason (`malformed`, `placeholder` or `empty`) of a refused key
  (SCION-CENTRALIZED-CAPABILITIES-R057). The anchor id is derived by the engine wheel's
  `machine_key_ref`, never recomputed in the SDK.

## 0.13.2

### Fixed

- The runner reads a release's pinned digests from the `release_record` text property the engine's
  `RecordRelease` stores. It read a top-level `artifact_digests` property the engine never writes, so
  every recorded release refused with `RELEASE_PIN_MISSING`. It also decodes the MessagePack bytes the engine
  answers a node read with (SCION-CONNECTOR-CONTROL-R650.1.4).

## 0.13.1

### Fixed

- The wheel content digest ignores `uv_cache.json`, an installer file `uv` writes into `.dist-info`. A connector
  installed with `uv` reported a different digest from its wheel, so the runner refused it with
  `RELEASE_DIGEST_MISMATCH` (SCION-CONNECTOR-CONTROL-R650.2).

## 0.13.0

### Changed

- Connector releases are no longer key-signed. A connector serves the content digest of the wheel it
  runs from at `connector://release`, and the runner refuses it unless that digest is among the digests
  the release pipeline recorded in the engine's sealed release record (SCION-CONNECTOR-CONTROL-R650).
  The refusal codes are `RELEASE_DIGEST_UNREPORTED`, `RELEASE_EVIDENCE_INVALID`,
  `RELEASE_PIN_UNAVAILABLE`, `RELEASE_PIN_MISSING` and `RELEASE_DIGEST_MISMATCH`.
- `connector-release-digest` replaces `connector-release-sign`. `default_services` takes
  `release_pins` and otherwise reads the pins through the verified engine client.

### Removed

- The release signing, key lock and identity modules, `RunnerSettings.release_lock`, and the
  `release.json` file a signed wheel carried. There is no compatibility path.

## 0.12.1

### Fixed

- `rdflib` is a base dependency. The Linked Data client is exported from `scion_sdk.transports` and used
  by ingest, so a base install failed to import them without the `integrity` extra, and the release
  consumer gate failed on every pinned consumer. The `integrity` extra remains. 0.12.0 was tagged but
  never published.

## 0.12.0

### Added

- Host service and log provider interface: `HostServiceProvider`, the closed `HOST_SERVICE_ADAPTERS`
  table for Linux, macOS and Windows, and `HostServiceError` with redacted log lines
  (SCION-CENTRALIZED-CAPABILITIES-R056).
- Transport clients for Linked Data resources, SPARQL, entity reconciliation and an approved SQL client,
  with engine verification at every boundary.
- Connector control: environment declarations exported from a static census, the connector pack
  contract authored as Turtle, the connector seed graph served with digest metadata, operation
  descriptors and the scope registry in the handshake, caller-scoped tool context and call receipts,
  a registry of admitted connector transports, and a fleet census receipt.
- Runner and adapters: paper intake dispatch with citation edges, harness-session sync over the
  approved manifest, validated media tags, EVM trade log decoding, a delta repository index, and
  signed release verification with component health.
- Write-back: wallet prepare-then-sign with proof evidence, and wallet-proof sinks that verify an
  envelope through the engine trust record.
- Scoped credential provider boundary and a PKCE auth manager.

### Changed

- The MCP tool contract fingerprints use the SDK-owned labels `scion-sdk:mcp-tool-contract` and
  `scion-sdk:mcp-tool-contract-compat` (SCION-CONNECTOR-CONTROL-R067.3). Recorded pins are recomputed;
  the fleet recertifies against them.
- The rollout command moved to the testing layer.

### Fixed

- The agent card derives its streaming capability from the wired storage.
- Unauthenticated MCP calls run in the anonymous tenant scope.

## 0.11.3

### Fixed

- The condensed-tool finding no longer flags an upstream request body field named `action` that is a
  tagged union: object variants plus a unit variant serialized as a bare string. A union with any
  object variant is a payload, not an operation selector; local `$ref`s in the tool schema are
  resolved first. A scalar `action`, or a union of scalars, is still a condensed tool
  (SCION-CONNECTOR-CONTROL-R916.4).

## 0.11.2

### Fixed

- A connector pack's prompt entries are canonical prompt blueprints, which the engine requires
  (MEDULLA-DECISION-ENGINE-R814.8). Each entry is the connector's declared blueprint file, read by the
  loader the serving path uses, with `schema_version`, `task`, `type` and `source` completed from
  provenance when the file omits them (SCION-CONNECTOR-CONTROL-R023).
- The pack build refuses a served prompt that has no declared blueprint file, a capture-shaped body and
  any file that breaks a blueprint rule, naming the prompt and the field paths. The old capture document
  is removed with no compatibility path (SCION-CONNECTOR-CONTROL-R024).

## 0.11.1

### Fixed

- The condensed-tool finding looks for an `action` that selects an operation (a string or enum);
  an `action` that is the upstream API's own object payload no longer counts as routing
  (SCION-CONNECTOR-CONTROL-R916.4).
- A `connector_sources` entry may name a tool the connector declares in `UPSTREAM_TOOLS`: the
  declaration builder and the conformance `connector_sources` check now accept the declared
  upstream names next to the registered tools, so a proxy connector no longer fails with
  "declares unknown tool" (SCION-CONNECTOR-CONTROL-R916.9).
- The rendered surface contracts are written with prefixed names and served in self-contained
  shards (`contracts.ttl`, `contracts-2.ttl`, ...) of at most 1.5 MB, so a connector with hundreds
  of tools stays under the connector pack's 2 MiB body bound (SCION-CONNECTOR-CONTROL-R916.3).

## 0.11.0

### Changed

- Every vocabulary the SDK publishes now lives under one ontology base, defined once in
  `scion_sdk.ontology_namespaces`. Consumers derive their namespace constants from that
  module instead of hand-typing IRIs. The namespaces changed, so this is a minor release.
- The release consumer gate keeps a consumer's scion-sdk extras when it installs the candidate
  wheel, and records real-run evidence.

### Added

- `UpstreamTool` and the `UPSTREAM_TOOLS` tuple in a connector's contracts module: a proxy
  connector declares the tools its upstream serves, and the surface check treats each as
  served and validates its name, description, input schema and destructive flag
  (SCION-CONNECTOR-CONTROL-R916.9).

## 0.10.2

### Added

- `scion_sdk.mcp.destructive`: the one destructive-operation declaration and guard. A
  hand-written action-routed tool declares its destructive actions with
  `destructive_actions(*actions)`; each becomes a per-action tool with the MCP
  `destructiveHint` annotation and the standard `confirm` argument, and a call is refused
  unless the live caller confirmed it. `SCION_ALLOW_DESTRUCTIVE` is the single operator
  setting for unattended use. A served client method declares itself with
  `destructive_operation` (SCION-CONNECTOR-CONTROL-R930).

## 0.10.1

### Added

- A GraphQL query error now carries a closed `category` (`not_found`, `forbidden`,
  `invalid_input`, `conflict`, `server_error` or `unknown`) and an `error_count` on
  `GraphQLExecutionError` and its `payload()`. The category comes from `extensions.code`,
  else the HTTP status, else an optional connector-supplied `error_classifier` on
  `GraphQLClient`. Server message text is still never returned or logged
  (SCION-CENTRALIZED-CAPABILITIES-R006.6).

## 0.10.0

### Added

- `scion_sdk.connector_lifecycle`: the connector lifecycle as one explicit state machine
  (`Unconfigured`, `CredentialsPending`, `Warming`, `Ready`, `Degraded`, `Backoff`,
  `Stopped`) with one `transition` function and the typed `LifecycleTransitionRefused`
  (SCION-CONNECTOR-CONTROL-R917.1, R917.2, R917.5).
- `CircuitBreaker` in `scion_sdk.resilience`: `Closed`, `Open` and `HalfOpen`, a typed
  `CircuitOpen` before any network call, and `RetryPolicy(breaker=...)`
  (SCION-CONNECTOR-CONTROL-R918).
- `scion_sdk.state_machine`: `StateMachineDescriptor`, `next_state`,
  `StateTransitionRefused` and `render_state_machine_turtle` for connectors that declare the
  lifecycle of an external record (SCION-GOVERNED-WRITEBACK-R007.1, R007.2, R007.4).
- `WebSocketStreamAdapter.state` with `retry()`; `StreamTransitionRefused`
  (SCION-REPOSITORY-TRANSPORT-R008).

### Changed

- Breaking, hard cutover (`SCION-CENTRALIZED-CAPABILITIES-R045`): `create_http_client` and `create_async_http_client` are one `build_http_client(options, async_=False)`; `configure_oauth_proxy` and `configure_oidc_proxy` are one `configure_proxy(inputs, flow)`; the four repeated write-back sink `_run` bodies are a `passes` table run by `run_sink`. The old names are removed with no alias; update imports.
- Breaking, hard cutover (`SCION-CENTRALIZED-CAPABILITIES-R046`): the layered unit moves ship with no alias. One line per unit, old path to new path; update imports:
  - `scion_sdk.credentials.provider_profile` → `scion_sdk.auth.provider_profile`.
  - `scion_sdk.credentials.source` → `scion_sdk.auth.source_credentials`.
  - `scion_sdk.testing.successor_parity` → `scion_sdk.certify.successor_parity`.
  - `scion_sdk.certify.rollout` → `scion_sdk.testing.rollout`.
  - `scion_sdk._connector_decl` → `scion_sdk.connector._decl`.
  - `scion_sdk._connector_serve` → `scion_sdk.connector._serve`.
  - `scion_sdk._connector_metadata` → `scion_sdk.connector_identity._metadata`.
  - `scion_sdk._contract_fields` → `scion_sdk.contract_fields`.
  - `scion_sdk.data_prep._classification` → `scion_sdk.data_prep.classification`.
  - `scion_sdk.ports.decide_runner` → `scion_sdk.decide.runner`.
  - `scion_sdk._embedding_providers` → `scion_sdk.embeddings._providers`.
  - `scion_sdk._extras` → `scion_sdk.extras`.
  - `scion_sdk._lock_unavailable` → `scion_sdk.file_lock._unavailable`.
  - `scion_sdk._file_lock_windows` → `scion_sdk.file_lock._windows`.
  - `scion_sdk.http._bounded_provider` → `scion_sdk.http.bounded_provider`.
  - `scion_sdk.http.support` → `scion_sdk.httpsupport.api_client`.
  - `scion_sdk.http.support_mixins` → `scion_sdk.httpsupport.api_client_mixins`.
  - `scion_sdk.http.support_rate` → `scion_sdk.httpsupport.api_client_rate`.
  - `scion_sdk.runner.backoff` → `scion_sdk.ingest.backoff`.
  - `scion_sdk.ingest._stream_checkpoint` → `scion_sdk.ingest.stream_checkpoint`.
  - `scion_sdk.certify.fingerprints` → `scion_sdk.manifest.fingerprints`.
  - `scion_sdk.ingest.for_each` → `scion_sdk.manifest.for_each`.
  - `scion_sdk.artifacts.resource_derivation` → `scion_sdk.manifest.resource_derivation`.
  - `scion_sdk.artifacts.resource_descriptor` → `scion_sdk.manifest.resource_descriptor`.
  - `scion_sdk.artifacts.resource_descriptor_model` → `scion_sdk.manifest.resource_descriptor_model`.
  - `scion_sdk.ingest.sources` → `scion_sdk.manifest.sources`.
  - `scion_sdk._platform_paths` → `scion_sdk.paths._platform`.
  - `scion_sdk._payment_guard` → `scion_sdk.payments._guard`.
  - `scion_sdk._payment_models` → `scion_sdk.payments._models`.
  - `scion_sdk.writeback.models` → `scion_sdk.ports.writeback_models`.
  - `scion_sdk._privacy_urls` → `scion_sdk.privacy._urls`.
  - `scion_sdk.ports.connector_registry` → `scion_sdk.runner.connector_registry`.
  - `scion_sdk._stream_bus` → `scion_sdk.streaming._bus`.
  - `scion_sdk._stream_types` → `scion_sdk.streaming._types`.
  - `scion_sdk._stream_websocket` → `scion_sdk.streaming._websocket`.
  - `scion_sdk._surface_agents` → `scion_sdk.surface_contracts._agents`.
  - `scion_sdk._surface_complete` → `scion_sdk.testing.surface_draft`.
  - `scion_sdk._turtle` → `scion_sdk.turtle_reader`.
  - `scion_sdk._utc_records` → `scion_sdk.utc_records`.
  - `scion_sdk._version` → `scion_sdk.version`.
- `connector_tool` and `triage_event` in the decide helpers are one
  `bounded_choice(question_id, ...)` (SCION-CENTRALIZED-CAPABILITIES-R046).
- The surface-drafting command is `python -m scion_sdk.testing.surface_draft complete <package>`; the old `python -m scion_sdk._surface_complete` form is gone (SCION-CENTRALIZED-CAPABILITIES-R046).
- `ConnectorHealth.lifecycle_state` replaces `credentials_ok`; `/health/ready` answers 200 only
  when every connector is `Ready`, so a connector that has not proven a cycle is not ready.
- `WebSocketStreamAdapter.connect` outside `Idle`, `listen` outside `Open` and a second
  `disconnect` raise `StreamTransitionRefused`.

## 0.9.1

### Fixed

- The standard error handler no longer turns a typed refusal into `-32603 Internal error`.
  A `ToolError` a tool raised on purpose, a `PermissionError` subclass, and an exception that
  names an integer `code` and a string `reason` reach the caller with their message and code;
  only an unexpected exception is an internal error (SCION-CONNECTOR-CONTROL-R025.8).

## 0.9.0

### Added

- `scion_sdk.surface_contracts`: tool-use contracts, surface links, data locations and
  business roles declared in `connector_contracts.py`, served as
  `ontology://<connector>/contracts.ttl` with a vocabulary whose classes extend core
  classes (SCION-CONNECTOR-CONTROL-R916.1 to R916.3).
- `surface_findings` and `python -m scion_sdk.testing.surface_check <package>`; the
  conformance plugin runs the new `surface_complete` check in every connector
  (SCION-CONNECTOR-CONTROL-R916.4, R916.5).
- `python -m scion_sdk.surface_contracts complete <package> [--write]` drafts the
  missing contracts, links, locations, roles and prompts of an existing connector
  (SCION-CONNECTOR-CONTROL-R916.7).
- Prompts carry an `agent` definition in their served meta and are validated by
  `prompt_agent_findings` (SCION-CONNECTOR-CONTROL-R916.8).

### Changed

- Every connector now needs a complete surface declaration to pass conformance.

## 0.8.2

### Fixed

- A bound exchange no longer appends its staging trees to a sandbox side whose flag is
  `None`; 0.8.1 refused such a declaration at load (SCION-CONNECTOR-CONTROL-R914.13).

## 0.8.1

### Fixed

- `SandboxRoots` flag names may be `None` for an upstream whose CLI has no root flags;
  the loader passes none, and roots on a flagless side refuse with
  `UPSTREAM_DECL_INVALID` (SCION-CONNECTOR-CONTROL-R914.2).

## 0.8.0

### Added

- `scion_sdk.storage`: one storage backend protocol with S3-compatible, two hosted
  cloud object stores, local filesystem and a new WebDAV backend; a store registry
  whose credentials are secret references only; endpoints pass the egress guard.
  Extras `storage-s3`, `storage-gcs`, `storage-azure`
  (SCION-CENTRALIZED-CAPABILITIES-R042).
- `scion_sdk.exchange`: the artifact exchange. Per-run staging directories, inputs
  from `exchange://<sink>/<key>` or `https` URLs, outputs published to every
  configured sink with signed URLs, MCP resource links and `scion/artifacts`
  metadata in tool results, size limits, retention and optional lineage records
  (SCION-CENTRALIZED-CAPABILITIES-R043).
- `UpstreamDecl.exchange`: a declared upstream runs each call through the exchange
  (SCION-CONNECTOR-CONTROL-R914.13).

## 0.7.1

### Added

- A connector can declare upstream MCP servers as data and serve them behind its own
  server: namespaced `<namespace>_<tool>` proxies, fail-closed stdio roots, credentials
  and TLS by reference only, pooled lifecycle with a restart circuit (#589).

## Unreleased

### Changed

- The SDK requires `medulla>=3.3.5,<4.0.0` and follows its client contracts. The in-memory
  conformance sink builds `SourceIngestionReceipt` with `classes`, `governance`, `report`
  and `stream_object_id`.

### Fixed

- A destructive tool called by a client that did not advertise elicitation no longer
  fails the call at the protocol level ("Elicitation not supported", surfaced by hosts
  as "failed to connect"). Every destructive generated tool takes an explicit
  `confirm` flag, `dispatch_async` and `ctx_confirm_destructive` take the same flag, and
  an unconfirmed call from such a client returns a named refusal that points at
  `confirm=true`. Works with or without authentication, on stdio and HTTP
  (SCION-CONNECTOR-CONTROL-R026.1).

## 0.6.4

### Fixed

- The SDK is Windows-portable. `library_state.file_lock` uses the shared
  `scion_sdk.file_lock` primitives instead of a module-level `import fcntl`; the OAuth
  token store no longer needs `os.fchmod`, `O_NOFOLLOW` or `O_NONBLOCK` (it refuses
  symlinks by path check instead); TLS runtime roots fall back to the login name when
  `os.getuid` is missing; paper artifact and bookmark reads fall back from `dir_fd` to
  resolve-confine-refuse-symlink via the new `scion_sdk.adapters.safe_dir`
  (SCION-CONNECTOR-CONTROL-R034.1).

## 0.6.3

### Fixed

- The MCP rate limiter runs after the actor binding and keys on the bound actor, so
  stdio and every HTTP mode share one middleware stack and one identity decision. The
  trusted local principal (`SYSTEM_ACTOR`: stdio, in-process, `--auth-type none`) is not
  throttled; other principals keep 10 requests/s, burst 20, each in their own bucket
  (SCION-CONNECTOR-CONTROL-R025.6).
- New `scion_sdk.privacy.sanitize_tool_response` redacts only secrets from tool results
  and errors and keeps local paths visible; connectors use it instead of
  `sanitize_for_persistence` for responses (SCION-CONNECTOR-CONTROL-R025.7).

## 0.6.2

### Fixed

- `--auth-type none` (or `AUTH_TYPE=none`) over streamable HTTP starts and serves, on
  loopback or any address; a non-loopback listener logs one warning. Every request is
  `SYSTEM_ACTOR`, the same principal as stdio. An unset auth type still refuses HTTP
  (SCION-CONNECTOR-CONTROL-R025.3).
- One token-to-actor resolution (`actor_binding.token_actor`) serves both the request
  binding and the served security profile. A token without a tenant claim is in its
  issuer's tenant, so an IdP client-credentials token is no longer refused with an
  opaque `access denied`; refusals now read `access denied: <reason>`
  (SCION-CONNECTOR-CONTROL-R025.2, R014.18).
- `CONNECTOR_PRINCIPAL_GRANTS` entitles a token principal by config
  (SCION-CONNECTOR-CONTROL-R025).

## 0.6.1

### Fixed

- A server started with `--auth-type none` binds `SYSTEM_ACTOR` to every HTTP request,
  the same as stdio, so a no-auth deployment behind a gateway reaches its resources
  again. `ANONYMOUS_ACTOR` stays for a tokenless request to a server with auth
  configured. The auth mode comes from the network serving config
  (SCION-CONNECTOR-CONTROL-R025.3).
- Entitlement refusals name their cause: `anonymous_caller`, `authentication_required`,
  `tenant_required` or `not entitled to <namespace>:<resource>`. New
  `scion_sdk.entitlements.require_entitled` raises `EntitlementError` with that reason
  (SCION-CONNECTOR-CONTROL-R025).

## 0.6.0

### Changed

- **Breaking (0.6.0):** the import package moves from `agent_connector_sdk`
  to `scion_sdk`. Each entry-point group now starts with `scion_sdk.`. The pytest plugin
  is `scion_sdk.testing.plugin`. The pyproject table is `[tool.scion_sdk]`. The bundled
  skill is `scion-sdk-development`. Config lives in `$XDG_CONFIG_HOME/scion-sdk`.
  No alias module exists. Wire identifiers keep their values: the access ontology IRI,
  the tool-contract fingerprint domains and the problem-type URN prefix.

- `current_actor()` needs no prior `use_actor(...)` call. With no bound actor, it
  resolves the caller from the request transport. A request without HTTP gets
  `SYSTEM_ACTOR`. An authenticated HTTP request gets its token actor. An unauthenticated
  HTTP request gets `ANONYMOUS_ACTOR`. Remove any `use_actor(SYSTEM_ACTOR)` bootstrap.
  `use_actor` stays as an explicit override (SCION-CONNECTOR-CONTROL-R025.5).

- The OAuth file store now uses complete-key digests. Its old filenames
  collided, so existing file-store users must sign in again.

- Manual OAuth completion now requires the complete redirect URL. A raw code
  has no state binding and is refused.

### Removed

- The `agent-connector-sdk` forwarder distribution (`compat/`) and its build and publish
  jobs are gone. Depend on `scion-sdk>=0.6.0,<0.7.0` directly.
- `scion_sdk.paths` no longer reads `GRAPH_OS_CONFIG_DIR`, `AGENT_UTILITIES_CONFIG_DIR`, `~/.config/graph-os` or `~/.config/agent-utilities`; the platform config lives under `ARBORA_CONFIG_DIR` / `~/.config/arbora` only. `legacy_platform_config_dir(s)` are removed.

## 0.5.5

### Added

- Declared sources carry edges (SDK-SOURCE-INGEST-R004.36). `EdgeSpec` and
  `IngestSourceSpec.edges` declare, in `source_meta(edges=...)`, the
  relationship from each record to the record a reference field names (owner,
  steward, assignment group, assignee). `SourceSyncRunner` emits the referenced
  target records and the relationships with the record batch. The pack
  ontology must declare each relationship as an object property whose domain
  is the source record type.

## 0.5.4

### Fixed

- `scion_sdk.artifacts.pack` no longer maps `manifest://` resources
  to `PackEntryKind.MANIFEST`, which `medulla` 2.27.6 removed. The SDK
  imported with `AttributeError` on a fresh install. A `manifest://` resource
  now has no pack entry kind and `build_content_pack` refuses it
  (SDK-CONNECTOR-CONTROL-R075.7).

### Changed

- The `medulla` floor is now `>=2.27.6`. The lock, the release pin and
  the pinned import-graph fixtures resolve `medulla` 2.27.6.

## 0.5.3

### Added

- `Connector` declares typed bootstrap hooks (SDK-CONNECTOR-CONTROL-R019.2):
  `tool_registry`, `action_tools` with `action_prefixes`, `inline_tools`,
  `routes` (`Route`), `readiness` (`Readiness` at `GET /ready`) and
  `content_root`. `build_server` applies each through the fastmcp API.
- `RegistrationContext` in `scion_sdk.connector_hooks`. It carries
  the server, the fleet name, the version and the parsed settings. It also
  carries the client factory and the authentication provider.
- `register_action_tools(mcp, entries, prefixes=...)` and a `prefix` argument
  on `split_action_tool`.
- `scion_sdk.config_mounts` holds the schema and the validation of
  `[[tool.pipelines.container.config_mounts]]` (SDK-CONNECTOR-CONTROL-R019.3).
  The `config_mounts` conformance check runs it.
- `ConnectorContentDirs.content`, the directory that holds the content kinds.

### Changed

- `Connector.extra_registrations` callables receive a `RegistrationContext`
  instead of the bare server, and `ingest_registration` returns such a
  callable. The pipelines central connector codemod migrates connector
  repositories, so no connector needs a hand edit.
