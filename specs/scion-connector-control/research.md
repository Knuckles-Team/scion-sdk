# SCION-CONNECTOR-CONTROL research: upstream MCP registry

This file records what the registry rows (`SCION-CONNECTOR-CONTROL-R914`) rely on. It describes capabilities, not products.

## Capabilities of the MCP framework the SDK pins

- A proxy provider takes a client factory and forwards tool, resource, template and prompt calls to another MCP server. It caches component lists for 300 seconds by default and can disable the cache.
- An aggregate provider combines providers. It adds a namespace to a provider's components. Its error strategy is `warn` (log and skip) or `raise` (fail the operation).
- The namespace transform prefixes a tool with `<namespace>_` and puts the namespace in resource URIs after the scheme.
- A visibility transform hides components by tag, name or key. A request context can enable or disable components for one session and then notifies that session of the list change.
- The proxy client forwards elicitation, sampling, roots, logging and progress from the upstream to the connected client. By default it opens a fresh upstream session for each request.
- The stdio client transport keeps its subprocess alive between sessions unless `keep_alive` is off.

## Findings

- A hidden provider is still asked to list its components. Without a gate, one list call would start every stdio upstream. The registry needs a gate that answers empty until a session activates the namespace.
- The framework's elicitation forwarding raises when the front client cannot elicit. The registry must turn that into an explicit `decline`, so the upstream returns its own refusal.
- Tool names collide across upstreams (`execute`, `save`, `export`, `screenshot`), so a namespace is required, not optional.
- The SDK already owns the pieces the registry reuses: secret references, TLS profiles, egress checks, the tool fingerprint and readiness. The registry adds no parallel copy.

## Registry decisions

See the decision paragraphs in `plan.md` under "Upstream MCP registry (R914)": pooled lifecycle, lazy activation, `<namespace>_<tool>` naming, pass-through confirmation.

## Kerberos SPNEGO library for outbound Negotiate auth (R028.4.1)

Surveyed 2026-12-11 against the PyPI JSON API and the packages' sources. The row needs a
maintained SPNEGO Negotiate client for `httpx` clients, usable from a keytab or a credential
cache, with mutual authentication.

- `httpx-gssapi` 0.6: an `httpx.Auth` SPNEGO implementation, but it requires `httpx<0.29` and
  this SDK pins `httpx>=0.29.0`. Installing it would break the SDK's own pin. Rejected.
- `requests-gssapi` 1.4.0: the same handshake over `requests`, not `httpx`. Rejected.
- `pyspnego` 0.13.0: a token-level SPNEGO state machine. On Linux it still delegates to
  `gssapi` plus the system Kerberos libraries, so it adds a layer without removing a
  dependency. Rejected.
- `kerberos` 1.3.1: last release 2021, unmaintained. Rejected.
- `gssapi` (python-gssapi) 1.12.0, released 2026-08-26: the maintained GSSAPI binding this
  ecosystem's host Kerberos development packages already carry. It exposes `Credentials`
  acquisition from a keytab or credential cache store and a `SecurityContext` step loop for
  the Negotiate exchange, which is the whole of what the row needs. Chosen as the `kerberos`
  extra at `gssapi>=1.12.0`.

The SDK implements the Negotiate handshake itself over `gssapi` rather than adopting a
wrapper, because every wrapper it surveyed either conflicts with the SDK's `httpx` pin or
is a redundant layer over `gssapi`. The GSSAPI import stays lazy inside the helper so the
extra remains optional: without it, construction refuses with a named error instead of
failing at import time.

## Linear token masking for the ontology lexer (R022.1)

Recorded 2026-12-11 from a profile of one connector content pack build. The
character-by-character scan dominated the Python-side pack build: the delimiter
probe ran once per character with two prefix checks per step, and the mask walk
accounted for most of the build's CPU time on the largest ontology bodies.

- Keep the character scan: the step count grows with the character count. Rejected.
- `str.find`-driven jumps: linear, but the escape walk still loops per pair and
  the closing search re-scans from every position. Rejected in favour of one
  compiled pass.
- One compiled token alternation over comments, IRIs, quoted literals and plain
  runs: chosen. One `re` pass tiles the body, each step consumes one token, and
  the step count tracks the token count, not the character count. Masking uses
  one slice fill per token kind.

Every literal branch ends at the closing delimiter, at the end of the text, or
at a trailing backslash, so an unclosed literal masks to the end exactly as the
character scan did. A differential test over every TTL fixture plus the
recorded connector ontology bodies proves the masked view stays byte-identical.
A work-bound test counts scan steps with no clock.

## Open items

None.

## Grounding

- Pack sink: `scion_sdk/sinks/medulla.py:127` (`_import_pack`) submits the pack through the generated facade and retries one head conflict (`SCION-CONNECTOR-CONTROL-R001`).
- Server factory: `scion_sdk/mcp/server.py:109` (`create_mcp_server`) registers tools and content (`SCION-CONNECTOR-CONTROL-R019.1`).
- Typed refusal: `scion_sdk/mcp/middleware.py:41` (`TypedRefusalErrorHandlingMiddleware`) maps `RefusalError` to its code (`SCION-CONNECTOR-CONTROL-R025.9`).
- Signing: `scion_sdk/signing.py:253` (`sign_envelope`) and `scion_sdk/signing.py:323` (`verify_envelope`) carry key rotation (`SCION-CONNECTOR-CONTROL-R901.7`).
- Read-only certification: `scion_sdk/certify/read_only_check.py:39` (`check_read_only`) grades a read-only claim (`SCION-CONNECTOR-CONTROL-R045.9`).
- Upstream registry: `scion_sdk/mcp/upstreams/stdio.py:65` (`build_stdio_command`) and `scion_sdk/mcp/upstreams/health.py:223` (`has_fatal`) back `SCION-CONNECTOR-CONTROL-R914`.
- Import boundary: `scion_sdk/testing/_fleet_scan.py:66` (`scan_for_meristem_imports`) backs `SCION-CONNECTOR-CONTROL-R067`.
- Boundary rows: `SCION-CONNECTOR-CONTROL-R037` to `R044` record the cross-repo prerequisites in `plan.md`.
- Channel rows `SCION-CONNECTOR-CONTROL-R945` to `R945.4` use these anchors. Handshake resource `scion_sdk/mcp/declaration_resource.py` and descriptors `scion_sdk/mcp/descriptors.py` (`SCION-CONNECTOR-CONTROL-R045.12`); connector client `client_factory` (`SCION-CONNECTOR-CONTROL-R940`); lifecycle pattern `scion_sdk/connector_lifecycle.py` (`SCION-CONNECTOR-CONTROL-R917.1`); contract `contracts/connector-channels.md`. Cross-repository rows: `CONN-WORKSPACE-CONNECTOR-PROCESSES-R006.1` and `ARBORA-OPS-R996.2`.

## Assumptions

- A-1: The SDK raises typed exceptions and lowercase reason strings more often than upper-snake codes. Status: resolved-by-fact `scion_sdk/exceptions.py:35`. Decision: rows that raise no upper-snake code say `Refuses: none.` and name the reason in the Outcome.
- A-2: A row marked planned may already have code. Status: decided D-2. Decision: a planned marker is removed where its test or code exists, because status is computed, and a remaining difference is listed under Contradictions.
- A-3: Seam contracts under `contracts/` already name the cross-repo rows the clauses cite. Status: resolved-by-fact `plan.md:1061`. Decision: cite the contract rows from the matrix and the seams list.
- A-4: The failure-mode matrix lives in `test-spec.md`. Status: resolved-by-fact `test-spec.md:676`. Decision: keep one matrix in `test-spec.md`.
- A-5: A browser-facing door cannot hold a connector connection per message. Status: decided D-6. Decision: one SDK channel per admitted client channel, with numbered messages and a replay ring on the connector side.
- A-6: A resumed client may ask for a sequence number that left the ring. Status: decided D-7. Decision: the session closes and the client sees `CHANNEL_RESUME_EXPIRED`.
- A-7: The 1 MiB default and 8 MiB ceiling suit the workspace kinds. Status: decided D-8. Decision: the limits are fields of `ChannelSpec`, so a kind may set a lower bound.

## Gap sweep

- crud: SCION-CONNECTOR-CONTROL-R001
- consumers: SCION-CONNECTOR-CONTROL-R914
- config: SCION-CONNECTOR-CONTROL-R016
- docs: SCION-CONNECTOR-CONTROL-R018
- observability: SCION-CONNECTOR-CONTROL-R065.1
- security-privacy: SCION-CONNECTOR-CONTROL-R035.2
- performance: SCION-CONNECTOR-CONTROL-R050.9
- deploy: SCION-CONNECTOR-CONTROL-R650.1.2
- non-goals: SCION-CONNECTOR-CONTROL-R067
- Rows `SCION-CONNECTOR-CONTROL-R945` to `R945.4`: crud SCION-CONNECTOR-CONTROL-R945.2; consumers SCION-CONNECTOR-CONTROL-R945.3; config SCION-CONNECTOR-CONTROL-R945.1; observability SCION-CONNECTOR-CONTROL-R945.2; security-privacy SCION-CONNECTOR-CONTROL-R945.1; performance SCION-CONNECTOR-CONTROL-R945.2; deploy n/a: the rows add a library package and no service; non-goals n/a: the SDK serves no listener and holds no connector logic.

## Upstream status refusals (R940)

Finding. `client_factory` returned a client that retried under its policy but returned the final 4xx or 5xx response unchanged. A connector that called `.json()` on the reply turned an upstream failure into an empty or misleading answer. Transport failures (timeouts, connection loss, TLS) already raised typed errors; only statuses did not.

Options.

1. The governed client raises a stable refusal on a final status of 400 or above (chosen).
2. One checked-response helper (`ensure_success` already exists) that every connector must call.

Decision. Option 1. A helper only protects code that remembers to call it, and the failure it prevents is silent. The survey of the fleet found response reads with no status check in 30 of 93 connectors, and the one-shot builder's generated `_result` (`response.json()` when the body is non-empty) has none. A client that raises protects all of them without touching a connector, and a connector that wants statuses opts out by building its client without the option.

Why not a transport or an httpx response hook. A hook runs before the auth flow sees the response, so a refresh-on-401 auth would never get to retry; a transport would break the 402 payment and cookie-session transports that inspect statuses above it. The check therefore lives in the client's `send`, after the whole auth and transport stack has run.

Scope. Only the client built by `open_client` and `client_factory` raises; `build_http_client` keeps returning responses unless `raise_on_status` is set, so the token and login clients, the OIDC probes and the SDK adapters that map statuses themselves are unchanged. Statuses below 400 (including redirects the client does not follow) are returned.

Mapping. 429 `RATE_LIMITED`; 400 and 422 `INVALID_ARGUMENT`; 401 and 403 `UNAUTHORIZED` (the existing `HttpUnauthorizedError`, still an `UnauthorizedError`); every other status `UPSTREAM_UNAVAILABLE` naming the status; a timeout `TIMEOUT`. Error messages come from the SDK's own status text; the upstream body is never echoed.

Known cost and the one decision about it. The default is global: there is no per-connector opt-out. A connector that reads declared non-2xx responses as data (an OpenAPI runtime that maps documented 404 or 409 answers) now sees the refusal first and must change in one of two ways, its choice per case:

1. Catch `HttpStatusError`, `HttpInvalidArgumentError` or `HttpRateLimitedError` around the call, read `error.problem.status`, and map that status to the operation's declared response exactly as it maps a returned response today.
2. Stop treating declared error statuses as data: let the refusal reach the caller as the stable code and return only declared 2xx bodies as results.

The one connector found that does this is `immich-api`: `immich_api/openapi_runtime.py` passes every response through `require_response_status(operation, response.status_code)` and `immich_api/openapi_response.py` maps declared statuses. Its declared non-2xx answers must be mapped from the refusal (option 1), or its runtime must stop reading declared error statuses as data (option 2). That change is its own connector packet; this SDK change does not touch it.

## Contradictions

- same-repo: C-1, C-2, C-3, C-4, C-5, C-6, C-7, C-8, C-9, C-10, C-11
- cross-repo-index: none found; every cited row of another repository is in the index and the seam contracts name it
- constitution: none found against the SDK articles
- ecosystem-boundaries: none found; the SDK owns connector contracts and transports and no row serves an engine or UI
- C-1: Rows cited stale line numbers, paths and names, for example `SCION-CONNECTOR-CONTROL-R050.3`, `R074.3`, `R074.4`, `R045.9`, `R045.10`, `R046.3`, `R065.1`, `R065.3`, `R780.3` and `R009` to `R014.29`. Resolution: decided D-2.
- C-2: Rows called code planned or new that exists, for example `SCION-CONNECTOR-CONTROL-R025.7.1`, `R050.4`, `R901.7`, `R906` and `R914.1` to `R914.13`. Resolution: decided D-2.
- C-3: Code does less than a row. `SCION-CONNECTOR-CONTROL-R001` derives no idempotency key and `R914.9` answers 503 only for Backoff or an open circuit, not for every Degraded upstream. Resolution: decided D-2.
- C-4: `SCION-CONNECTOR-CONTROL-R046.3` names a PKCE handler for a missing connector credential that `register_tool_surface` does not install. Resolution: decided D-2.
- C-5: `SCION-CONNECTOR-CONTROL-R049.5` asks for one payment record type, and `scion_sdk/http/payments.py` and `scion_sdk/payments/_models.py` each define `PaymentRecord`. Resolution: decided D-2.
- C-6: `SCION-CONNECTOR-CONTROL-R050.3` names a `ctx_report_progress` helper that `scion_sdk/mcp/context.py` does not define. Progress runs through `ToolContextMiddleware`. Resolution: decided D-2.
- C-7: `SCION-CONNECTOR-CONTROL-R035.2` requires a grant for every resolution, and `CredentialProvider.get_secret` checks the grant only when an authority port is set. Resolution: decided D-2.
- C-8: `SCION-CONNECTOR-CONTROL-R020.4` names a `TOOL_LOST` code, and the release check names each lost tool in plain problem text. Resolution: decided D-3.
- C-9: `SCION-CONNECTOR-CONTROL-R017.1` asks that evidence log the CA bundle SHA-256, and `scion_sdk/tls/` records no digest. Resolution: decided D-2.
- C-10: `SCION-CONNECTOR-CONTROL-R014.10` and `R014.5` require the second outbound-client copies to fold into the governed client, and `scion_sdk/httpsupport/` and `scion_sdk/source_connectors/http_safety.py` still exist. Resolution: decided D-2.
- C-11: `SCION-CONNECTOR-CONTROL-R045.12` declares scopes and descriptors in the handshake and no stream. `SCION-CONNECTOR-CONTROL-R945.1` adds `channels` beside `scopes` and reuses the scope registry for `required_scope`. Resolution: resolved SCION-CONNECTOR-CONTROL-R945.1

## Decisions

- D-1: A `Refuses:` code must contain an underscore. A one-word code goes in the Outcome and the matrix cells, and the row says `Refuses: none.`.
- D-2: A row states what the code does for every fact (path, name, line, planned marker). Where the code does less than a requirement, the row keeps the requirement and the gap is listed as a C-n, which the owning lane closes in its next change.
- D-3: A `Refuses:` code that no code path raises is written as `none`, and the reason is named in the Outcome or the body. This covers `R020.4`, `R048.5`, `R048.6`, `R068.4` and `R932.1`.
- D-4: The `Planned` and `Landed` labels in the acceptance tables of `test-spec.md` are owner-written and stay as they are. A named file that does not exist stays marked planned in its row.
- D-5: Grounding and row cites are verified line by line against the source during review; a cite that lands on a blank or wrong line, or on a symbol another repository never held, is corrected in place without changing the row's requirement.
- D-6: One SDK channel per admitted client channel, relayed by the door.
- D-7: A resume outside the ring closes the session with `CHANNEL_RESUME_EXPIRED`.
- D-8: Message limits are `ChannelSpec` fields with a 1 MiB default and an 8 MiB ceiling.
- D-9: A session has a `session_id` bound to its principal. A resume through a new door connection reaches the same ring, and no other caller can. A detached session closes after `idle_timeout_s`.
- D-10: `secret_bearing` is a required `ChannelSpec` field. The four exec kinds must declare it true, and the runtime and adapter then log no payload.

## Alternatives

- Rewrite every disagreeing row to match the code, including requirements the code does not meet. Rejected: status is computed from tests, so a rewrite would hide the gap. Stale facts are corrected and unmet requirements stay as C-n.
- Invent upper-snake codes for the lowercase reasons. Rejected: a code that the code does not raise would be a false claim.
- Split the directory into smaller specs. Rejected: the rows share one SDK surface and a split would break their `Depends:` links.
- A per-connector stream protocol. Rejected: each connector would repeat numbering, replay and limits. One runtime holds them once.
- Let arbora hold the replay ring. Rejected: the ring belongs beside the producer, so a lost door connection needs no replay at the door.
- A second listener per connector. Rejected: it would need a second admission path. The channel rides the existing connector transport.

## Review

- Author: spec-readiness author agent SC-A
- Reviewer: reviewer-scion-sdk
- Hand-checked rows (155, all 40 rows of chunk 04 among them): SCION-CONNECTOR-CONTROL-R001, SCION-CONNECTOR-CONTROL-R005, SCION-CONNECTOR-CONTROL-R006.1, SCION-CONNECTOR-CONTROL-R007.2, SCION-CONNECTOR-CONTROL-R007.4, SCION-CONNECTOR-CONTROL-R007.5, SCION-CONNECTOR-CONTROL-R007.6, SCION-CONNECTOR-CONTROL-R009, SCION-CONNECTOR-CONTROL-R010, SCION-CONNECTOR-CONTROL-R011, SCION-CONNECTOR-CONTROL-R012, SCION-CONNECTOR-CONTROL-R013, SCION-CONNECTOR-CONTROL-R014.1, SCION-CONNECTOR-CONTROL-R014.27, SCION-CONNECTOR-CONTROL-R014.28, SCION-CONNECTOR-CONTROL-R014.29, SCION-CONNECTOR-CONTROL-R016, SCION-CONNECTOR-CONTROL-R017.1, SCION-CONNECTOR-CONTROL-R020, SCION-CONNECTOR-CONTROL-R020.1, SCION-CONNECTOR-CONTROL-R020.4, SCION-CONNECTOR-CONTROL-R023, SCION-CONNECTOR-CONTROL-R024, SCION-CONNECTOR-CONTROL-R025.7.1, SCION-CONNECTOR-CONTROL-R025.7.2, SCION-CONNECTOR-CONTROL-R025.7.3, SCION-CONNECTOR-CONTROL-R025.7.4, SCION-CONNECTOR-CONTROL-R025.8, SCION-CONNECTOR-CONTROL-R025.9, SCION-CONNECTOR-CONTROL-R028.1, SCION-CONNECTOR-CONTROL-R028.3, SCION-CONNECTOR-CONTROL-R030.1, SCION-CONNECTOR-CONTROL-R031, SCION-CONNECTOR-CONTROL-R032, SCION-CONNECTOR-CONTROL-R033, SCION-CONNECTOR-CONTROL-R035.2, SCION-CONNECTOR-CONTROL-R035.4, SCION-CONNECTOR-CONTROL-R035.8, SCION-CONNECTOR-CONTROL-R045.9, SCION-CONNECTOR-CONTROL-R045.10, SCION-CONNECTOR-CONTROL-R046.3, SCION-CONNECTOR-CONTROL-R047.3, SCION-CONNECTOR-CONTROL-R047.4, SCION-CONNECTOR-CONTROL-R047.6, SCION-CONNECTOR-CONTROL-R047.9, SCION-CONNECTOR-CONTROL-R048.4, SCION-CONNECTOR-CONTROL-R048.5, SCION-CONNECTOR-CONTROL-R048.6, SCION-CONNECTOR-CONTROL-R049.3, SCION-CONNECTOR-CONTROL-R049.4, SCION-CONNECTOR-CONTROL-R049.5, SCION-CONNECTOR-CONTROL-R049.6, SCION-CONNECTOR-CONTROL-R050.2, SCION-CONNECTOR-CONTROL-R050.3, SCION-CONNECTOR-CONTROL-R050.4, SCION-CONNECTOR-CONTROL-R051.1, SCION-CONNECTOR-CONTROL-R051.2, SCION-CONNECTOR-CONTROL-R051.3, SCION-CONNECTOR-CONTROL-R052.1, SCION-CONNECTOR-CONTROL-R052.3, SCION-CONNECTOR-CONTROL-R052.4, SCION-CONNECTOR-CONTROL-R053.2, SCION-CONNECTOR-CONTROL-R054.2, SCION-CONNECTOR-CONTROL-R054.3, SCION-CONNECTOR-CONTROL-R060, SCION-CONNECTOR-CONTROL-R650.1.3, SCION-CONNECTOR-CONTROL-R650.1.5, SCION-CONNECTOR-CONTROL-R932.1, SCION-CONNECTOR-CONTROL-R901.7, SCION-CONNECTOR-CONTROL-R901.8, SCION-CONNECTOR-CONTROL-R905, SCION-CONNECTOR-CONTROL-R906, SCION-CONNECTOR-CONTROL-R907, SCION-CONNECTOR-CONTROL-R909, SCION-CONNECTOR-CONTROL-R911, SCION-CONNECTOR-CONTROL-R912, SCION-CONNECTOR-CONTROL-R913, SCION-CONNECTOR-CONTROL-R916.1, SCION-CONNECTOR-CONTROL-R916.3, SCION-CONNECTOR-CONTROL-R916.6, SCION-CONNECTOR-CONTROL-R930.1, SCION-CONNECTOR-CONTROL-R930.2, SCION-CONNECTOR-CONTROL-R930.3, SCION-CONNECTOR-CONTROL-R931.1, SCION-CONNECTOR-CONTROL-R936.1, SCION-CONNECTOR-CONTROL-R937, SCION-CONNECTOR-CONTROL-R074.1, SCION-CONNECTOR-CONTROL-R074.2, SCION-CONNECTOR-CONTROL-R074.3, SCION-CONNECTOR-CONTROL-R074.4, SCION-CONNECTOR-CONTROL-R074.5, SCION-CONNECTOR-CONTROL-R780.3, SCION-CONNECTOR-CONTROL-R780.5, SCION-CONNECTOR-CONTROL-R065.1, SCION-CONNECTOR-CONTROL-R065.2, SCION-CONNECTOR-CONTROL-R065.3, SCION-CONNECTOR-CONTROL-R065.4, SCION-CONNECTOR-CONTROL-R065.5, SCION-CONNECTOR-CONTROL-R065.6, SCION-CONNECTOR-CONTROL-R026.1, SCION-CONNECTOR-CONTROL-R026.2, SCION-CONNECTOR-CONTROL-R014.2, SCION-CONNECTOR-CONTROL-R014.3, SCION-CONNECTOR-CONTROL-R014.4, SCION-CONNECTOR-CONTROL-R014.5, SCION-CONNECTOR-CONTROL-R014.6, SCION-CONNECTOR-CONTROL-R014.7, SCION-CONNECTOR-CONTROL-R014.8, SCION-CONNECTOR-CONTROL-R014.9, SCION-CONNECTOR-CONTROL-R014.10, SCION-CONNECTOR-CONTROL-R014.11, SCION-CONNECTOR-CONTROL-R014.12, SCION-CONNECTOR-CONTROL-R014.13, SCION-CONNECTOR-CONTROL-R014.14, SCION-CONNECTOR-CONTROL-R014.15, SCION-CONNECTOR-CONTROL-R014.16, SCION-CONNECTOR-CONTROL-R014.17, SCION-CONNECTOR-CONTROL-R014.18, SCION-CONNECTOR-CONTROL-R014.19, SCION-CONNECTOR-CONTROL-R014.20, SCION-CONNECTOR-CONTROL-R014.22, SCION-CONNECTOR-CONTROL-R014.23, SCION-CONNECTOR-CONTROL-R014.24, SCION-CONNECTOR-CONTROL-R014.25, SCION-CONNECTOR-CONTROL-R014.26, SCION-CONNECTOR-CONTROL-R068.1, SCION-CONNECTOR-CONTROL-R068.2, SCION-CONNECTOR-CONTROL-R068.3, SCION-CONNECTOR-CONTROL-R068.4, SCION-CONNECTOR-CONTROL-R068.5, SCION-CONNECTOR-CONTROL-R068.6, SCION-CONNECTOR-CONTROL-R069.1, SCION-CONNECTOR-CONTROL-R069.2, SCION-CONNECTOR-CONTROL-R069.3, SCION-CONNECTOR-CONTROL-R069.4, SCION-CONNECTOR-CONTROL-R914.1, SCION-CONNECTOR-CONTROL-R914.2, SCION-CONNECTOR-CONTROL-R914.3, SCION-CONNECTOR-CONTROL-R914.4, SCION-CONNECTOR-CONTROL-R914.5, SCION-CONNECTOR-CONTROL-R914.6, SCION-CONNECTOR-CONTROL-R914.7, SCION-CONNECTOR-CONTROL-R914.8, SCION-CONNECTOR-CONTROL-R914.9, SCION-CONNECTOR-CONTROL-R914.10, SCION-CONNECTOR-CONTROL-R914.11, SCION-CONNECTOR-CONTROL-R914.12, SCION-CONNECTOR-CONTROL-R914.13, SCION-CONNECTOR-CONTROL-R915, SCION-CONNECTOR-CONTROL-R917.1, SCION-CONNECTOR-CONTROL-R917.2, SCION-CONNECTOR-CONTROL-R917.3, SCION-CONNECTOR-CONTROL-R917.4, SCION-CONNECTOR-CONTROL-R918.1, SCION-CONNECTOR-CONTROL-R918.2.
- R-1: Rows of `R065` described a `state` enum of healthy, degraded, unavailable and not_configured and a `component_states(now)` call. The code holds `lifecycle_state` (R917), `component_states()` takes no argument and `component_id_missing` covers an empty id only. Closed by: SCION-CONNECTOR-CONTROL-R065.1
- R-2: `R026.1` omitted the caller's own `confirm=true`, which is explicit acceptance in `ctx_confirm_destructive`. Closed by: SCION-CONNECTOR-CONTROL-R026.1
- R-3: The shape and caller-chain clauses of `R014.2` to `R014.7` named files that hold none of the code, and `file_lock` and `paths` are packages. Closed by: SCION-CONNECTOR-CONTROL-R014.2
- R-4: `R014.10` named a module `http.support` that does not exist, and the second client copies remain. Closed by: decided D-2 (C-10)
- R-5: `R068.4` listed `SEED_TOO_LARGE`, which only the pack capture raises. The emitter raises `seed_too_large` and `seed_bulk_data`. Closed by: SCION-CONNECTOR-CONTROL-R068.4
- R-6: `R069.2` to `R069.4` listed too few codes, and the `R069.2` matrix cells mixed in the duplicate registration of `R069.4`. Closed by: SCION-CONNECTOR-CONTROL-R069.2
- R-7: `R914.9` named an `inactive` state, omitted `reason` from the status, cited a stale line and promised 503 for every Degraded upstream. Closed by: SCION-CONNECTOR-CONTROL-R914.9
- R-8: `R914.11` set a state `drifted` and `R915` said "Today". The code sets a reason and a failed cycle. Closed by: SCION-CONNECTOR-CONTROL-R914.11
- R-9: `R914.13` could raise `UPSTREAM_DECL_INVALID` at startup, outside its trigger. Closed by: SCION-CONNECTOR-CONTROL-R914.13
- R-10: `R914.1` to `R914.13` called their tests planned in `test-spec.md` while the tests exist. Closed by: SCION-CONNECTOR-CONTROL-R914.1
- R-11: `R025.7.1` to `R025.7.4` called `secret_redaction.py` and its types planned, and `R025.7.3` named a test that does not exist. Closed by: SCION-CONNECTOR-CONTROL-R025.7.3
- R-12: The `R025.7.4` first matrix cell and the `R025.9` authorization cell were copied from a neighbouring row. Closed by: SCION-CONNECTOR-CONTROL-R025.7.4
- R-13: `R009` to `R013` shared four identical matrix cells and named `scan_for_agent_utilities_imports`, which does not exist. The scanner is `scan_for_meristem_imports`. Closed by: SCION-CONNECTOR-CONTROL-R014.1
- R-14: `R020.1` and `R020` cited line numbers and tests that do not exist. Closed by: SCION-CONNECTOR-CONTROL-R020
- R-15: `R020.4` listed `TOOL_LOST`, which no code raises. Closed by: decided D-3 (C-8)
- R-16: `R045.9` and `R045.10` described `certify_connector` as pin-only and a `pins.py` that does not exist. The gate is `_gate_read_only` in `verdicts.py`. Closed by: SCION-CONNECTOR-CONTROL-R045.10
- R-17: `R046.3` said `_oidc_auth` builds client credentials only and named a test file that does not exist. Closed by: SCION-CONNECTOR-CONTROL-R046.3
- R-18: `R046.3` also needs a PKCE handler for a missing connector credential that the code lacks. Closed by: decided D-2 (C-4)
- R-19: `R047.3` described `_collect_cards` as taking inline cards only. Closed by: SCION-CONNECTOR-CONTROL-R047.3
- R-20: `R048.4` named `question_set_ref`, and `R048.5` and `R048.6` listed `UNSCORED_READABLE_FORM`, which their triggers cannot reach. Closed by: SCION-CONNECTOR-CONTROL-R048.4
- R-21: `R049.3` named `create_http_client` and `R049.5` required one `PaymentRecord` while two exist. Closed by: decided D-2 (C-5)
- R-22: `R050.3` and `R050.4` said `ToolRefusal` and the registrar context reads are new or planned. They exist in `call_context.py`, and the registrars do not read the context themselves. Closed by: SCION-CONNECTOR-CONTROL-R050.3
- R-23: `R050.3` names `ctx_report_progress`, which does not exist. Closed by: decided D-2 (C-6)
- R-24: `R060` omitted the `focus_changed` refusal and `R909` called `desktop.py` new. Closed by: SCION-CONNECTOR-CONTROL-R060
- R-25: `R035.2` cited a stale line and `R035.4` and `R035.8` cited a planned `release_signature.py`. Closed by: SCION-CONNECTOR-CONTROL-R035.4
- R-26: `R035.2` also requires a grant that the code skips without an authority port. Closed by: decided D-2 (C-7)
- R-27: `R017.1` named the key `SCION_CA_BUNDLE` and a bundle digest log that does not exist. Closed by: decided D-2 (C-9)
- R-28: `R780.3` named `create_http_client` and `create_async_http_client`. The function is `build_http_client`. Closed by: SCION-CONNECTOR-CONTROL-R780.3
- R-29: `R030.1` refuses a mutation only when `read_only` is set, which is off by default. Closed by: SCION-CONNECTOR-CONTROL-R030.1
- R-30: `R932.1` listed gate codes that its server trigger never raises. Closed by: SCION-CONNECTOR-CONTROL-R932.1
- R-31: `R074.3` and `R074.4` named a test file and line numbers that do not exist. Closed by: SCION-CONNECTOR-CONTROL-R074.3
- R-32: `R906` said the `provisioning` package does not exist, `R006.1` named `QUESTION_UNPUBLISHED` and a `runner.py`, `R936.1` and `R937` called existing files new. Closed by: SCION-CONNECTOR-CONTROL-R906
- R-33: `R001` and `R005` carried a caller chain of unrelated files, and `R001` requires a derived key that the sink does not compute. Closed by: decided D-2 (C-3)
- R-34: The `R033` timeout cell cited a retry row. Closed by: SCION-CONNECTOR-CONTROL-R033
- R-35: The rows `R007.2` to `R007.6`, `R650.1.3`, `R650.1.5`, `R901.7`, `R901.8`, `R905`, `R907`, `R911` to `R913`, `R917.1` to `R918.2` and `R936.1` match their refusal tables and tests. Closed by: SCION-CONNECTOR-CONTROL-R007.4

### Re-review (REV-SCC, 2026-12-10, after the rebase onto origin/main)

- R-36: `R045.5` and `R045.8` carried stale line cites: `_annotations_from_mcp` is at `scion_sdk/artifacts/annotations.py:91` (the row said :94), the `readOnlyHint` mapping of `_TOOL_HINTS` is at `:17` (the row said :15), the conflicting-annotation `MalformedArtifactError` raise is at `:54` (the row said :55), `_EG_ANNOTATIONS_KEY` is at `:15` (the row said :13), `_tool_entry` is at `scion_sdk/artifacts/tools.py:41` (the row said :34) with its annotations pass at `:58` (the row said :47), `build_content_pack` is at `scion_sdk/artifacts/pack.py:154` (the row said :127) and the `entry.annotations` forward at `:119` (the row said :92). Corrected in place. Closed by: SCION-CONNECTOR-CONTROL-R045.5
- R-37: `R051` cited `arbora/api/ops/agents.py:55`, a `ChildMessageParams` field, as the served `agents.run` entry, and cited `arbora/control_plane/runs/admission.py::NativeWorkItemAdmissionProtocol` (admission.py:105), a file and symbol arbora main does not hold. The `agents.run` OpSpec is registered at `arbora/api/ops/agents.py:515` and the run provisioning step is `_provision_for_run` at `:294`; both anchors are fixed. Closed by: SCION-CONNECTOR-CONTROL-R051
- R-38: `R051.3` said `register_sandbox_tools` uses `register_method_tools` (method_tools.py:194) and `dispatch_async` (action_dispatch.py:196). The helper in `scion_sdk/mcp/sandbox_tools.py:23` registers `sandbox_provision`, `sandbox_reconcile` and `sandbox_release` directly on the MCP server with `mcp.tool`, and the named definitions are at `scion_sdk/mcp/method_tools.py:255` and `scion_sdk/mcp/action_dispatch.py:218`. The clause now states what the code does. Closed by: SCION-CONNECTOR-CONTROL-R051.3
- R-39: `R052.3` and `R054.3` cited `register_tool_surface` at `scion_sdk/mcp/tool_surface.py` line 176 and 121, `dispatch_async` at `scion_sdk/mcp/action_dispatch.py:196`, `create_mcp_server` at `scion_sdk/mcp/server.py:101` and `register_method_tools` at `scion_sdk/mcp/method_tools.py:194`. The definitions are at `tool_surface.py:164`, `action_dispatch.py:218`, `server.py:109` and `method_tools.py:255`. Corrected in place. Closed by: SCION-CONNECTOR-CONTROL-R052.3
- R-40: Further stale anchors corrected in place: `JsonTagLoaderEntry` and `loader_parity_problems` are at `scion_sdk/testing/fleet_migration.py:168` and `:182` (`R054` said :91 and :103); arbora's `capture_server_pack` is at `arbora/fleet/onboarding_capture.py:218` (the pack-capture row said `onboarding.py:290`); `ActivationGate.get_tool` is at `scion_sdk/mcp/upstreams/gate.py:129` (`R914.13` said :126); and `plan.md` anchored `tools.py:38`/`:47` at `:41`/`:58`, `annotations.py:15` at `:17`, `action_dispatch.py:88` at `:112`, `certification.py:75` at `:123`, `cli.py:169` at `:201`, `tool_surface.py:121` at `:164`, the nonexistent `scion_sdk/manifest/ontology_pack.py:190` at `scion_sdk/manifest/pack_turtle.py:138`, and `content.py:163` at `scion_sdk/mcp/content.py:288`. Closed by: decided D-5
- R-41: A test-existence sweep of every `tests/...::test_...` cite in the spec docs found nine refs with no test behind them; each was verified against the tree and corrected. The `R014` root Test cell cited `tests/test_fleet_migration_scan.py::test_full_fleet_census_is_clean` as an existing L3 proof; no such test exists anywhere. The full-fleet census proof is not written yet, so the ref now carries `(planned, L3)` and the row keeps its requirement. Closed by: SCION-CONNECTOR-CONTROL-R014
- R-42: `R035`'s Test cell cited `test_credential_provider.py::test_both_schemes_scope_denial_no_secret_in_logs` and `test_source_credentials.py::test_env_resolves_with_addr_set_and_token_ref_blank`; neither exists. The real coverage is `test_resolves_env_and_in_scope_openbao_reference`, `test_out_of_scope_openbao_reference_denied` and `test_resolved_value_never_logged` in `tests/test_credential_provider.py`, plus `tests/test_credentials.py::test_openbao_addr_without_token_ref_falls_back_to_env` for the blank-token-ref fallback. All four are cited now. Closed by: SCION-CONNECTOR-CONTROL-R035
- R-43: `R045.8` cited `tests/test_pack.py::test_tool_entry_pack_carries_contract_facts` in its caller chain, its Test cell and `CC-22`. The test lives in `tests/test_tool_facts.py:142`; all three entries repoint to it. Closed by: SCION-CONNECTOR-CONTROL-R045.8
- R-44: `CC-25` (`R045.11`) cited `tests/test_certify_read_only.py::test_manifest_and_pack_carry_equal_facts`, which does not exist. The row's own Test cell binds `tests/test_single_declaration.py::test_certify_reads_the_declaration_and_checks_tools_live` (exists at :227, and `certify_connector` writes no file); the entry now cites that test with the row's outcome. Closed by: SCION-CONNECTOR-CONTROL-R045.11
- R-45: The `R069` and `R069.6` hot-path proofs cited `test_transport_contract_served.py::test_declared_transports_serve_virtual_reads`, which does not exist. The file's one test, `test_declared_transports_certify_and_pack`, proves the passing report with three matrix entries and the three access kinds in the pack contract; the engine side of each read stays the `MEDULLA-FEDERATED-QUERY-R722` seam. Both entries repoint and the claim now matches what the test proves. Closed by: SCION-CONNECTOR-CONTROL-R069.6
- R-46: The `R782` entry cited `tests/test_stream_adapter.py`, which does not exist, although the row is retired. The entry now states the retirement and names the owners `MEDULLA-UNIFIED-DATA-PLANE-R710` and `MEDULLA-UNIFIED-DATA-PLANE-R711` as the requirements row does. Closed by: SCION-CONNECTOR-CONTROL-R782
- R-47: The `R074.5` entry cited `tests/test_resource_descriptor.py::test_build_refuses_unmapped_unknown_unpaged_and_secret_descriptors`, which does not exist. The refusal test is `tests/test_resource_descriptor_pack_refusal.py::test_pack_refuses_invalid_served_resource_descriptors` (:30), the same test the requirements row binds; the entry repoints to it. Closed by: SCION-CONNECTOR-CONTROL-R074.5
- R-48: The `R931` Landed entry cited `tests/test_fixture_mode.py::test_fixture_mode_is_never_implicit`, which does not exist. The real test is `test_fixture_mode_is_explicit_and_never_implied` (:100); the entry repoints and its claim now describes what that test proves: without the flag the live tool runs, so nothing but the flag selects fixture mode. Closed by: SCION-CONNECTOR-CONTROL-R931
- R-49: The review sweep corrected the remaining stale code cites the re-review had left: `ctx_confirm_destructive` is at `scion_sdk/mcp/confirmation.py:159` (the plan cited `context.py:49`, a blank line), `_build_tool` at `scion_sdk/mcp/method_tools.py:141`, `ctx_log` at `:136`, `dispatch_async` at `scion_sdk/mcp/action_dispatch.py:218`, the egress factory is `build_http_client` (`scion_sdk/http/client.py:288`; the plan named a `create_http_client` that no code holds), the R053 anchors are `scion_sdk/config/__init__.py:35` and `:75` (the plan cited a `scion_sdk/config.py` that does not exist), `scan_many_packages` at `fleet_migration.py:93`, `ToolArtifactKind.list_entries` at `scion_sdk/artifacts/tools.py:74`, `run` and `_serve_hooks` at `scion_sdk/connector/_serve.py:148` and `:100`, `contracts_resource` at `scion_sdk/mcp/content.py:179` with its server call site at `scion_sdk/mcp/server.py:192`, `render_surface_turtle` and `surface_findings` at `scion_sdk/surface_contracts/__init__.py:421` and `:638`, `CHECKS` at `scion_sdk/testing/conformance.py:170` with `check_surface_complete` at `:150`, `build_connector_content_pack` at `scion_sdk/artifacts/pack.py:196`, `_oidc_auth` at `scion_sdk/certify/options.py:35` invoked from `scion_sdk/certify/cli.py:142`, and the `eg.annotations` key at `annotations.py:15`. All corrected in place. Closed by: decided D-5
- R-50: `ChannelSpec` lacked `secret_bearing` (IDE-DESIGN decision 2), so terminal and language server frames had no log rule. R945.1 adds it, R945.2 and R945.3 log no payload, and R945.4 vectors check it. Closed by: decided D-10
- R-51: The wire had `resume{from_seq}` and no session identity. A new door connection could not name its session, and any caller could in principle attach. R945.2 adds `session_id` bound to the principal and R945.3 sends it. Closed by: decided D-9
- R-52: A Detached session had no timeout, so a lost terminal client leaked a session for ever. The table listed Detached+IdleTimeout as illegal. The table now closes it after `idle_timeout_s`. Closed by: SCION-CONNECTOR-CONTROL-R945.2
- R-53: `replay_bytes` and `idle_timeout_s` had no default or ceiling, so no test could fail on them. R945.1 sets 1 MiB and 16 MiB, and 60 s and 3600 s. The spec test checks the build refusals. Closed by: SCION-CONNECTOR-CONTROL-R945.1
- R-54: R945.3 resumed once for the whole channel, so a phone that lost the network twice lost its terminal. It now makes one attempt per loss, and a failed attempt closes the channel. Closed by: SCION-CONNECTOR-CONTROL-R945.3
- R-55: `CHANNEL_STATE_ILLEGAL` was emitted by R945.2 but absent from the R945.4 vectors, so the conformance suite could not detect its removal. R945.4 lists it. Closed by: SCION-CONNECTOR-CONTROL-R945.4
- R-56: The refusal codes of the workspace and IDE work lived in prose lists in each repository. Two repositories could name one code differently (`PATH_ESCAPES_ROOT` and `PATH_ESCAPE`), and no owner existed. Closed by: SCION-CONNECTOR-CONTROL-R025.10 (one registry with code, owner, meaning and class, and a conformance command).
- R-57: `R025.8` and `R025.9` fixed the refusal data to `{reason}` only, so a caller could not branch on a typed class. Closed by: SCION-CONNECTOR-CONTROL-R025.10 (additive `class` for a registered code; both rows now say so).
- R-58: A conformance test that reads only this repository's `specs/` cannot see the codes of the other repositories. Closed by: SCION-CONNECTOR-CONTROL-R025.10 (the command takes spec directories, and each owner repository runs it over its own `specs/`).
- R-59: A code emitted by several repositories had one arbitrary owner, and a code could have no listed emitter. Closed by: SCION-CONNECTOR-CONTROL-R025.10 (each entry lists its emitters, `CAPABILITY_ABSENT` is owned by the SDK, and the command checks the owner and the emitter list). The same row adds `CONFIGURATION_MISSING`.
