# SCION-CENTRALIZED-CAPABILITIES research

Governing plan: [plan.md](plan.md). This file records the decisions behind rows R042 and R043.

## 1. Where the storage backends live

Decision: the SDK owns one backend protocol and every backend, in `scion_sdk/storage/`.

Rationale: two connectors serve overlapping stores. The object-store connector carried four backends, and the file-share connector carried its own WebDAV calls. A third consumer, the artifact exchange, needs the same backends. One copy keeps the error taxonomy, key validation and egress rules in one place.

Rejected: the exchange imports the object-store connector. A connector must depend on the SDK only, so that dependency points the wrong way.

Rejected: a thin adapter over each connector's client. Each adapter duplicates the protocol in its connector.

The move is a hard cutover. The object-store connector deletes its copy in the same release that pins the SDK version with the backends.

## 2. A per-call working directory for a pooled child

Decision: the exchange passes one input tree and one output tree as the child's roots, once, at spawn. Each call works in its own run directory under those trees. The proxy rewrites relative path arguments into the run's output directory.

Rationale: a pooled child keeps open-document state across calls and receives its roots only at spawn. A new root per call needs a new process per call.

Rejected: one process per run. Start-up cost and lost document state rule it out.

Rejected: a scan of the whole write root after each call. Two concurrent calls then claim each other's outputs.

The read and write trees stay disjoint, because the registry refuses overlapping roots.

## 3. Input forms and egress

Decision: an input is either `exchange://<sink>/<key>` or an `https` URL. Plain `http` is allowed for loopback only. A URL download uses the governed client with address pinning, so a private address refuses.

Rationale: an explicit scheme makes the input unambiguous. A bare path cannot be told apart from a local path that the child reads under its own roots.

Rejected: a sink prefix such as `files:<path>`. It collides with drive letters and with URL schemes.

## 4. Lineage without a new engine type

Decision: the exchange writes one change set through the existing ingest facade. It uses the core classes `MediaFile` and `Action` and the relations `participatedIn`, `hasInput` and `derivedFrom`.

Rationale: the core ontology already holds a content-identity key, `contentSha256`, on `MediaFile`. It also holds an action class and the input and derivation relations. A new class duplicates them.

Rejected: an engine blob upload of every output. The bytes already live in the sinks, and a second copy doubles the storage.

## Comparison with a Linked Data operation algebra and a knowledge platform (rows R052 to R055)

Web-Algebra implements `GET`, `PUT`, `POST` and `PATCH` of RDF resources over HTTP. It also implements the SPARQL forms `SELECT`, `CONSTRUCT` and `DESCRIBE`, and schema extraction from an endpoint. Its reconciliation call targets a service that follows the W3C Entity Reconciliation Service API. It signs requests to its companion hub with a client certificate. TrustGraph has an embedding client, document decoders and tool services that register external tools.

| Capability | Spec row | State |
|---|---|---|
| Read and write RDF resources over HTTP with media-type negotiation | `SCION-CENTRALIZED-CAPABILITIES-R055` | New |
| Reach host services and logs on every supported operating system through one interface | `SCION-CENTRALIZED-CAPABILITIES-R056` | New |
| Query and update a remote SPARQL endpoint | `SCION-CENTRALIZED-CAPABILITIES-R052` | New |
| Induce an ontology profile from the instance data of an endpoint | `SCION-CENTRALIZED-CAPABILITIES-R053` | New |
| Entity reconciliation against a service that follows the W3C API | `SCION-CENTRALIZED-CAPABILITIES-R054` | New |
| Client certificate for outbound calls | `SCION-CENTRALIZED-CAPABILITIES-R008` (TLS profiles) | Covered |
| Governed HTTP, egress guard, retry, redaction | `SCION-CENTRALIZED-CAPABILITIES-R001`, `R002`, `R006` | Covered |
| GraphQL, MCP and A2A client transports | `SCION-CENTRALIZED-CAPABILITIES-R014`, `R016`, `R017` | Covered |
| Embedding client | `SCION-CENTRALIZED-CAPABILITIES-R025` | Covered |
| Document decoders and OCR in the ingest runner | `SCION-SOURCE-INGEST-R908` | Covered |
| External tool services registered with the platform | `SCION-CENTRALIZED-CAPABILITIES-R015`, `R028`, `R029` (tool surface, declaration, certification) | Covered |
| Ontology pack generation from typed declarations | `SCION-CENTRALIZED-CAPABILITIES-R027` | Covered |
| Hub-specific operations for one product (container, view, chart blocks) | none | Not adopted in the SDK. A connector repository for that product must own them (`CONN-<REPO>-`), and none exists. |

Decisions. The clients raise categories without server text, because the project's errors surface raw server responses. The default result cap of the SPARQL client is the value that Arbora already uses for its endpoint (`ARBORA-OPS-R857.1`). The profile thresholds are the starting defaults of `MEDULLA-INGEST-WORKER-R002.8`.

## Shared dependencies and the extras that carry them (row R059)

The extras were computed from every package that two or more ecosystem repositories declare in `[project].dependencies`, an optional extra, a dependency group or a uv override list. Ecosystem-internal packages (`scion-sdk`, `medulla`, `meristem`, `arbora`, `universal-skills` and the connector packages) are versioned by their own releases and are not extras. The `fastmcp-slim` override that many connectors carry is removed by the rollout: the SDK floor of `fastmcp` carries it.

Test-order plugins are their own extra, `testing-randomized`, because installing `pytest-randomly` reorders the run of every consumer.

## Dependency exceptions

One package family is held below its newest release by an upstream cap that no consumer can port around. The upstream exact pins of `ccxt` (the `market` extra) force `cryptography` below 51 and hold `cffi`, `pycparser`, `multidict`, `propcache` and `uvloop` at the versions it names; its metadata caps `cryptography<51,>=50`. The base floor of `cryptography` stays at `>=50.0.2` until the upstream releases a version without the cap.

- `cryptography`: capped below 51 by ccxt, https://github.com/ccxt/ccxt/issues/29514
- `cffi`: pinned to 2.0.0 by ccxt, https://github.com/ccxt/ccxt/issues/31121
- `pycparser`: pinned by ccxt together with cffi, https://github.com/ccxt/ccxt/issues/31121
- `multidict`: pinned by ccxt, https://github.com/ccxt/ccxt/issues/29514
- `propcache`: pinned by ccxt, https://github.com/ccxt/ccxt/issues/29514
- `uvloop`: pinned by ccxt, https://github.com/ccxt/ccxt/issues/29514
- `yfinance`: held below 1.8 in the `market` extra. Release 1.8.0 needs `curl-cffi` 0.17, which needs `cffi` 2.1.1 or newer, while ccxt pins `cffi` to 2.0.0 (https://github.com/ccxt/ccxt/issues/31121). The floor stays `>=0.2.50` until ccxt lifts the cffi pin.

## Grounding

- Http client entry: `scion_sdk/http/client.py:271` (`build_http_client`). Row SCION-CENTRALIZED-CAPABILITIES-R001.
- Retry policy: `scion_sdk/http/retry.py:90` (`RetryPolicy`). Row SCION-CENTRALIZED-CAPABILITIES-R001.
- Storage backends: `scion_sdk/storage/factory.py` (`endpoint_decision`). Rows SCION-CENTRALIZED-CAPABILITIES-R042.1 and SCION-CENTRALIZED-CAPABILITIES-R042.7.
- A2A app: `scion_sdk/a2a/app.py:612` (`create_a2a_app`) with storage at `:56`. Rows SCION-CENTRALIZED-CAPABILITIES-R017.1 and SCION-CENTRALIZED-CAPABILITIES-R017.2.
- Batch submit: `scion_sdk/repository/indexing.py:123` (`submit_repository_batch`). Row SCION-CENTRALIZED-CAPABILITIES-R036.
- Conformance checks: `scion_sdk/testing/conformance.py:170` (`CHECKS`). Row SCION-CENTRALIZED-CAPABILITIES-R038.
- Redaction check: `scion_sdk/testing/_conformance_static.py:115` (`check_error_redaction`). Row SCION-CENTRALIZED-CAPABILITIES-R006.2.
- GraphQL transport: `scion_sdk/transports/graphql.py:201` (`execute`). Rows SCION-CENTRALIZED-CAPABILITIES-R006.4 and SCION-CENTRALIZED-CAPABILITIES-R006.5.
- Compute client: `scion_sdk/compute/engine.py:215` (`connect_compute`). Row SCION-CENTRALIZED-CAPABILITIES-R018.
- Backoff: `scion_sdk/ingest/backoff.py:27`. Row SCION-CENTRALIZED-CAPABILITIES-R032.
- Instance profile: `scion_sdk/ontology/instance_profile.py` (`build_instance_profile`). Row SCION-CENTRALIZED-CAPABILITIES-R053.1.
- Store: none in this spec beyond the backends of SCION-CENTRALIZED-CAPABILITIES-R042; the clients hold bounded in-memory caches.

## Assumptions

- A-1: Most failures in this spec are typed exceptions or lowercase reasons. Status: decided D-1. Decision: a row with no upper-snake code says `Refuses: none.` and names the error in its Outcome.
- A-2: A row that calls code planned may already be built. Status: resolved-by-fact `scion_sdk/a2a/app.py:612`. Decision: the clauses follow the code and the disagreements are reported.
- A-3: The storage codes are upper-snake constants. Status: resolved-by-fact `scion_sdk/storage/factory.py:1`. Decision: the storage rows name them in Refuses.

## Gap sweep

- crud: SCION-CENTRALIZED-CAPABILITIES-R042.1
- consumers: SCION-CENTRALIZED-CAPABILITIES-R043
- config: SCION-CENTRALIZED-CAPABILITIES-R042.7
- docs: SCION-CENTRALIZED-CAPABILITIES-R046.2
- observability: SCION-CENTRALIZED-CAPABILITIES-R041
- security-privacy: SCION-CENTRALIZED-CAPABILITIES-R006.2
- performance: SCION-CENTRALIZED-CAPABILITIES-R001
- deploy: SCION-CENTRALIZED-CAPABILITIES-R059
- non-goals: n/a: product-specific hub operations are not adopted in the SDK, as the comparison table states

## Contradictions

- same-repo: C-1
- cross-repo-index: none found beyond the cited rows, which the index lists where they exist
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the SDK owns shared connector capabilities
- C-1: several rows call built code planned and cite stale lines, listed in the lane disagreement file. Resolution: decided D-2.

## Alternatives

- A coded refusal for every typed error. Rejected: the code raises typed exceptions and a code would be new behaviour.
- A per-connector copy of each backend. Rejected: section 1 above requires one backend set in the SDK.

## Decisions

- D-1: A row whose failures are typed exceptions or lowercase reasons says `Refuses: none.` and names the error.
- D-2: Row text is not rewritten except to fix a checker finding. The clauses follow the code.
- D-3: The failure-modes matrix is rewritten row by row from the code, one hand edit per row; rows without a draft (R008.1 and R059.1 to R059.6) are written from the code and their tests.

## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- R-1: 24 Refuses clauses listed codes the code never raises as upper-snake codes or dropped typed refusals. Checked against the upper-snake codes raised in the source and each module's exception classes. 23 rows now say `Refuses: none.` under D-1, and R015 says TOOL_APPROVAL_FLAG_MISSING, which the tool surface raises under the scion-scm precedent. Closed by: decided D-1
- R-2: The Outcome clauses of R002, R006.1, R009, R014, R018, R022, R023, R027 and R029 carried two sentences or a semicolon. Each is now one sentence verified against the code, for example the StreamBus history cap and subscriber isolation, the OpenBao timeout with no redirect, the 64 KiB error body cap and the certify exit codes 0, 1 and 2. Closed by: decided D-2
- R-3: Thirteen file:line cites pointed at lines that do not hold the cited symbol: connector_name and connector_point in connector_identity, parse_access_contracts, RunnerHealth, sanitize_for_persistence, submit_repository_batch, the certify main, WritebackClientMixin, attach_upstreams, CHECKS, MedullaSink, _merged_headers, and the R032 Backoff cite that named runner/backoff.py instead of ingest/backoff.py:27. All repointed to the definition lines. Closed by: decided D-2
- R-4: The R006.2 Test cell cited tests/test_error_redaction_conformance.py, which does not exist. Repointed to the two tests in tests/test_conformance_plugin.py that carry the row marker. Closed by: decided D-2
- R-5: R042.1 listed 8 of the 11 STORAGE_* codes and called create_backend planned. It now lists all 11 codes of scion_sdk/storage/base.py and cites factory.py:138. Closed by: decided D-2
- R-6: The R042.5 Refuses listed only STORAGE_TOO_LARGE and STORAGE_UNSUPPORTED, while the WebDAV backend also raises STORAGE_NAME_INVALID, STORAGE_NOT_FOUND and STORAGE_BUCKET_NOT_EMPTY. Closed by: decided D-2
- R-7: The R043.3 caller chain cited resolve_input(value, staging, exchange); the code defines resolve_input(value, staging, settings, backends). Closed by: decided D-2
- R-8: The R056 Refuses listed only UNSUPPORTED_PLATFORM; host_services.py also raises COMMAND_FAILED and INVALID_ARGUMENT. Closed by: decided D-2
- R-9: The old R025 clause named a third-party product; the row now describes the provider-neutral embedding capability the code implements. Closed by: decided D-2
- R-10: 51 failure-modes matrix rows were unrefined drafts or script-made boilerplate. Each row was rewritten by hand from the code and its tests; R008.1 and R059.1 to R059.6, which had no draft, were written from the code and tests/test_dependency_extras.py. Closed by: decided D-3

## Eval transports and connector contract fixtures (R061)

The owner direction of 2026-12-13 routes the mock and fault-injecting transports and the connector
contract fixtures to this repository: eval runs need tool calls that fail in a controlled way
(injected errors, timeouts, rate limits, schema-invalid responses) and answers that come from a
pinned corpus. R061 adds the fault transport (R061.1), the deterministic mock and the tool-call
facade (R061.2), the golden wire vectors (R061.3), the factory exports (R061.4) and the hot-path
journey (R061.5). The three public guides below drove the design (mocked tools with schema
validation and injected failures, deterministic grading, datasets and fixtures pinned by digest).

Sources:
- https://developers.openai.com/api/docs/guides/evaluation-best-practices
- https://developers.openai.com/api/docs/guides/agent-evals
- https://developers.openai.com/blog/eval-skills

### Grounding

- Entry point: the `Transport` port (`scion_sdk/ports/transport.py:14`) and the `McpSession` port
  (`scion_sdk/ports/session.py`); the new modules land in `scion_sdk/connector/` beside the
  connector declaration and serve modules.
- Existing code: `scion_sdk/ports/` (the transport and session protocols),
  `scion_sdk/connector/_decl.py` (the connector declaration carrying the tool schemas the
  schema_invalid fault violates).
- Existing rows: the centralized-capabilities family owns the connector-facing ports and the
  conformance evidence; the governed live caller stays arbora's (the meristem
  `specs/run/contracts/governed-tool-caller.md` seam is unchanged).
- Cross-repo consumer (named in prose, bound by `contracts/eval-transports.md`): the meristem
  in-run harness binds the facade through its tool-caller port for fault-injected tool evals.

### Assumptions

- A-1: the fault script and the corpus are received values; the SDK stores no eval state and
  holds no policy. Status: open.
- A-2: the facade's `(server, tool, arguments, task_id)` signature matches the harness port
  structurally; the SDK imports nothing from the harness. Status: open.
- A-3: the golden vectors are committed files per tool; a changed vector names a new corpus
  digest. Status: open.

### Gap sweep

- crud: R061.3 (one committed vector set; no second fixture source)
- consumers: the meristem eval harness (fault-injected tool evals), the connector conformance
  tests
- config: no knob; the script and corpus are arguments of the factories (R061.4)
- docs: the seam contract `contracts/eval-transports.md`
- observability: the call log carries digests and elapsed milliseconds, never payloads beyond the
  scripted variants
- security-privacy: no network and no tenant data; the transports never reach a live connector
- performance: n/a: the mock never waits; the timeout fault obeys the session deadline
- deploy: n/a: SDK library code
- non-goals: n/a: the SDK grades nothing and runs no agent

### Contradictions

- same-repo: none found for R061; the transports implement the existing `Transport` port instead
  of a second session shape.
- cross-repo-index: none found; the meristem harness references the facade and never re-implements
  a transport.
- constitution: none found; the SDK stays a library and holds no state.
- ecosystem-boundaries: none found; transports and fixtures are the SDK's, the harness is
  meristem's.

### Alternatives

- Injecting faults inside the harness. Rejected: the addendum routes the transports to the SDK so
  every consumer (harness, conformance tests, contract tests) shares one fault grammar.
- A recording proxy over live connectors. Rejected: eval runs must be deterministic and offline;
  a proxy would make the suite depend on a live tenant.

### Review

- Author: the eval-specs lane
- Reviewer: pending
