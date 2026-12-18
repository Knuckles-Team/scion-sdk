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

## Assumptions

- A-1: The SDK raises typed exceptions and lowercase reason strings more often than upper-snake codes. Status: resolved-by-fact `scion_sdk/exceptions.py:35`. Decision: rows that raise no upper-snake code say `Refuses: none.` and name the reason in the Outcome.
- A-2: A row marked planned may already have code. Status: decided D-2. Decision: a planned marker is removed where its test or code exists, because status is computed, and a remaining difference is listed under Contradictions.
- A-3: Seam contracts under `contracts/` already name the cross-repo rows the clauses cite. Status: resolved-by-fact `plan.md:1061`. Decision: cite the contract rows from the matrix and the seams list.
- A-4: The failure-mode matrix lives in `test-spec.md`. Status: resolved-by-fact `test-spec.md:676`. Decision: keep one matrix in `test-spec.md`.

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

## Contradictions

- same-repo: C-1, C-2, C-3, C-4, C-5, C-6, C-7, C-8, C-9, C-10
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

## Decisions

- D-1: A `Refuses:` code must contain an underscore. A one-word code goes in the Outcome and the matrix cells, and the row says `Refuses: none.`.
- D-2: A row states what the code does for every fact (path, name, line, planned marker). Where the code does less than a requirement, the row keeps the requirement and the gap is listed as a C-n, which the owning lane closes in its next change.
- D-3: A `Refuses:` code that no code path raises is written as `none`, and the reason is named in the Outcome or the body. This covers `R020.4`, `R048.5`, `R048.6`, `R068.4` and `R932.1`.
- D-4: The `Planned` and `Landed` labels in the acceptance tables of `test-spec.md` are owner-written and stay as they are. A named file that does not exist stays marked planned in its row.

## Alternatives

- Rewrite every disagreeing row to match the code, including requirements the code does not meet. Rejected: status is computed from tests, so a rewrite would hide the gap. Stale facts are corrected and unmet requirements stay as C-n.
- Invent upper-snake codes for the lowercase reasons. Rejected: a code that the code does not raise would be a false claim.
- Split the directory into smaller specs. Rejected: the rows share one SDK surface and a split would break their `Depends:` links.

## Review

- Author: spec-readiness author agent SC-A
- Reviewer: spec-readiness reviewer agent REV-SCC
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
