# Test specification: connector control

| ID | Fixture/action | Required assertion |
|---|---|---|
| CC-01 | Register a manifest-backed connector entry point | Check group, name, distribution, and version independently. Direct construction matches served server identity. |
| CC-02 | Change input schema, output schema, entry-point version, or server identity one at a time. | Certification refuses each mismatch before tool execution. |
| CC-03 | Publish same canonical pack twice through a fake generated client | Same idempotency key and result. Changed content yields new digest/key. |
| CC-04 | Feed duplicate entries, bad URI scheme, undeclared kind, literal credential, or oversized body | Deterministic named refusal. No pack call and no secret in output. |
| CC-05 | Request event/tool-choice proposal | Proposal can be logged and rejected; it cannot call write-back or grant an action. |
| CC-06 | Build the wheel. Install it in isolation with the locked published graph wheel. | Generated DTO imports and client/pack calls work without source path overlays. |
| CC-07 | Scan every migrated connector batch | No runtime import or declared dependency on `agent_utilities`; SDK conformance suite and connector's own tests pass. |
| CC-08 | Submit one synthetic pack to a contributor-owned running graph service | Receipt binds tenant, connector, digest, and retry identity. Wrong tenant and stale contract pin refuse. |
| CC-09 | Submit SQL change page with generated SourceIngest client | Typed receipt binds table/key/schema/checkpoint and advances only on accepted result; mismatched tenant or schema refuses. |
| CC-10 | Certify an annotated multi-modal pack | Capability, schema digests, modality, cost/latency units and provenance round-trip. Missing estimate is unknown. Malformed annotation refuses. |

Pull requests run `uv sync`, focused `pytest`, Ruff, mypy, wiring checks, CCCC, jscpd, Dupehound, and KISS through the repository's reproducible hooks. CC-08 is an acceptance probe, not a cloud-PR prerequisite. When the optional live environment is absent, record that the probe did not run. Do not infer a source-gate result.

| ID | Fixture/action | Required assertion |
|---|---|---|
| CC-11 | Parse a fake connector ontology with one `ac:AccessContract` and one `ac:PropertyBinding` (SCION-CONNECTOR-CONTROL-R021) | The parser returns one typed contract and its `VirtualMapping` fields. It refuses a literal secret, an unknown pushdown, pagination or access kind, a missing operation, and a non-integer hint. No error text contains the secret. |
| CC-11A | Parse each access kind in a source contract (SCION-CONNECTOR-CONTROL-R040 to R044). | Each kind preserves the entity, key, operation, bindings and pushdown declarations. The parser refuses unknown kinds and literal credentials. |
| CC-12 | Scope a fake ontology that imports `https://knuckles-team.github.io/ontology/core` and a sibling pack ontology. Prove the hub import leaves the body and appears in `requires_capabilities`. Prove an in-pack body keeps its bytes. (`tests/test_pack_ontology_imports.py`) | SCION-CONNECTOR-CONTROL-R022 |
| CC-13 | Build the fixture connector pack. Complete a file that has no envelope fields. Mirror each engine rule with its reason, alone and together. (`tests/test_prompt_content.py::test_pack_prompt_entry_is_the_declared_blueprint`) | SCION-CONNECTOR-CONTROL-R023. The entry equals the declared file, an omitted envelope is filled from provenance with the body unchanged, and each violation names its field path and reason string and no value. |
| CC-14 | Validate a capture-shaped body. (`tests/test_prompt_content.py::test_capture_shaped_body_is_refused_at_build_time`) | SCION-CONNECTOR-CONTROL-R024. The build raises with all five required-field reasons. |
| CC-14b | Serve a prompt with no declared blueprint file. (`tests/test_prompt_content.py::test_served_prompt_without_blueprint_source_names_the_prompt`) | The build raises and names the prompt; nothing is synthesized. |
| CC-14c | Declare a file with a top-level `content`, and a non-slug name with no `task`. (`tests/test_prompt_content.py::test_blueprint_with_top_level_body_is_refused_naming_the_prompt`, `tests/test_prompt_content.py::test_non_slug_name_without_declared_task_is_refused`) | Each build raises naming the prompt and the field path. |
| CC-15 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.1. (`tests/test_tool_facts.py::test_facts_model_is_frozen_and_typed`) | Type `ToolContractFacts` holds as the row states. |
| CC-16 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.2. (`tests/test_tool_facts.py::test_side_effect_set_is_closed_and_read_only_is_consistent`) | Close the `SideEffect` set holds as the row states. |
| CC-17 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.3. (`tests/test_tool_facts.py::test_schema_tokens_uses_canonical_body_and_named_divisor`) | Compute `schema_tokens` from the existing canonical tool body holds as the row states. |
| CC-18 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.4. (`tests/test_tool_facts.py::test_undeclared_tool_defaults_to_not_read_only`) | Default to the safe value when a connector declares nothing holds as the row states. |
| CC-19 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.5. (`tests/test_tool_facts.py::test_mcp_read_only_hint_is_recorded_as_self_declared`) | Map MCP annotations as self-declared hints holds as the row states. |
| CC-20 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.6. (`tests/test_tool_facts.py::test_side_effects_round_trip_through_generated_pack_annotations`) | Read `side_effects` from `eg.annotations`, and gate on the generated type holds as the row states. |
| CC-21 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.7. (`tests/test_tool_facts.py::test_destructive_action_is_never_read_only`) | Reuse the destructive classification holds as the row states. |
| CC-22 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.8. (`tests/test_pack.py::test_tool_entry_pack_carries_contract_facts`) | Attach the facts to the captured tool entry holds as the row states. |
| CC-23 | Exercise SCION-CONNECTOR-CONTROL-R045.9 through `tests/test_certify_read_only.py::test_mcp_hint_requires_matching_write_free_fixture`. | An observed write refuses certification. The fixture is supplied by the host; the SDK does not independently observe its effects. |
| CC-24 | Exercise SCION-CONNECTOR-CONTROL-R045.10 through `tests/test_certify_read_only.py`. | Missing or stale observations are unproven and carry no pin, including tools outside the preset list. |
| CC-25 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R045.11. (`tests/test_certify_read_only.py::test_manifest_and_pack_carry_equal_facts`) | Generate the manifest facts and prove the path end to end holds as the row states. |
| CC-26 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R046.1. (`tests/test_auth_pkce.py::test_config_is_frozen_and_holds_reference_only`) | The model row holds as stated. |
| CC-27 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R046.2. (`tests/test_auth_pkce.py::test_authorize_exchanges_code_with_verifier`) | The behavior row holds as stated. |
| CC-28 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R046.3. (`tests/test_certify_options.py::test_pkce_option_selects_manager`) | The wiring row holds as stated. |
| CC-29 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R046.4. (`tests/test_auth_pkce.py::test_refusals_are_typed_and_leak_no_secret`) | The refusal row holds as stated. |
| CC-30 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R046.5. (`tests/test_auth_pkce.py::test_trace_record_has_no_secret_fields`) | The evidence row holds as stated. |
| CC-31 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R046.6. (`tests/test_certify_pkce_flow.py::test_certify_run_authenticates_through_pkce`) | The hot-path proof row holds as stated. |
| CC-32 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R047.1. (`tests/test_a2a_discovery.py::test_discovered_card_is_frozen_and_typed`) | The model row holds as stated. |
| CC-33 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R047.2. (`tests/test_a2a_discovery.py::test_fetch_uses_well_known_path_and_etag`; `tests/test_a2a_discovery_deadline.py::test_trickling_card_cannot_exceed_total_deadline`; `tests/test_a2a_discovery_deadline.py::test_stalled_dns_is_bounded_and_cannot_cache_late_result`) | The behavior row holds as stated. |
| CC-34 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R047.3. (`tests/test_vendor_extractors_archer_infra_a2a.py::test_base_url_entry_is_fetched_into_cards`) | The wiring row holds as stated. |
| CC-35 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R047.4. (`tests/test_a2a_discovery.py::test_refusals_write_nothing`) | The refusal row holds as stated. |
| CC-36 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R047.5. (`tests/test_a2a_discovery.py::test_entity_carries_fetch_provenance`) | The evidence row holds as stated. |
| CC-37 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R047.6. (`tests/test_vendor_extractors_archer_infra_a2a.py::test_extract_discovers_card_from_base_url`) | The hot-path proof row holds as stated. |
| CC-37A | Fill the card cache, access one card, and insert another. | The least recently used entry is evicted and the cache stays within its bound. (SCION-CONNECTOR-CONTROL-R047.7) |
| CC-37B | Mutate returned nested card data before a 304 response. | The cached observation retains the original JSON and ETag. (SCION-CONNECTOR-CONTROL-R047.8) |
| CC-38 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R048.1. (`tests/test_readable_form.py::test_model_is_frozen_and_optional_on_facts`) | The model row holds as stated. |
| CC-39 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R048.2. (`tests/test_readable_form.py::test_render_is_bounded_plain_text`) | The behavior row holds as stated. |
| CC-40 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R048.3. (`tests/test_pack.py::test_tool_entry_carries_readable_form`) | The wiring row holds as stated. |
| CC-41 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R048.4. (`tests/test_certify_readable_form.py::test_unscored_form_is_refused`) | The refusal row holds as stated. |
| CC-42 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R048.5. (`tests/test_certify_readable_form.py::test_verdict_records_question_counts`) | The evidence row holds as stated. |
| CC-43 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R048.6. (`tests/test_certify_readable_form.py::test_certify_run_scores_form_and_pack_carries_it`) | The hot-path proof row holds as stated. |
| CC-44 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R049.1. (`tests/test_http_payments.py::test_models_are_frozen_and_typed`) | The model row holds as stated. |
| CC-45 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R049.2. (`tests/test_http_payments.py::test_decide_applies_named_limits`) | The behavior row holds as stated. |
| CC-46 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R049.3. (`tests/test_http_payments.py::test_client_hook_gates_402_through_approval`) | The wiring row holds as stated. |
| CC-47 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R049.4. (`tests/test_http_payments.py::test_refusals_send_no_payment_header`) | The refusal row holds as stated. |
| CC-48 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R049.5. (`tests/test_http_payments.py::test_every_attempt_emits_a_record`) | The evidence row holds as stated. |
| CC-49 | Exercise the behaviour of SCION-CONNECTOR-CONTROL-R049.6. (`tests/test_http_payments_flow.py::test_served_operation_pays_within_budget_and_refuses_over`) | The hot-path proof row holds as stated. |


- `SCION-CONNECTOR-CONTROL-R046.8`: `tests/test_oauth_token_file_safety.py` covers symlink refusal and owner-only writes.

## Served context acceptance

All cases below bind to SCION-CONNECTOR-CONTROL-R050 and its six children.
The planned test module is `tests/test_tool_context_served.py`.

| ID | Fixture/action | Required assertion |
|---|---|---|
| CC-50 | Construct context and progress models with malformed fields. | Unknown state, missing identity, NaN, negative completion and excessive message length refuse. |
| CC-50B | Use two request-local caches, then close or expire one. | Values stay scoped and bounded. Denied values do not enter the cache. (SCION-CONNECTOR-CONTROL-R050.9) |
| CC-51 | Two concurrent producers report completion `1`; after both finish, report `2`. Repeat with unknown total. Separately omit the token. | Emitted completion values are exactly `[1, 2]`; sequence strictly increases and completion never exceeds total. Equal-value updates may change the internal terminal summary. No token yields zero notifications and retains the terminal summary. |
| CC-52 | Start the SDK server with condensed and method registrars; call both over MCP | Each handler receives the authenticated context. Its dispatch, logs, progress and result retain one request identity. |
| CC-53 | Deny EG approval, expire deadline, cancel, and break progress delivery after a source effect. Reconnect after losing the terminal response. | Pre-effect refusal calls no backend. An uncertain result identifies the existing receipt. Governed reconciliation and retries produce at most one effect. Missing reconnect mapping returns `recovery_unavailable`, no reconstructed result and no second effect. |
| CC-54 | Run concurrent calls for two tenants and inspect logs, caches and results | No state or token crosses requests. Each event carries provenance; secrets, raw arguments and cached values are absent. |
| CC-55 | Run `test_served_context_progress_and_approval` against a running server and controlled backend | The client receives push notifications before terminal metadata. Backend counters prove allowed effects and zero denied effects. Direct helper invocation is insufficient. |

The served test must include stale and wrong-operation approval, mismatched tenant,
reused effect key with changed arguments. Also exercise duplicate requests and notification loss.
The served reconnect case must preserve the original request and effect identity across the disconnected sessions.
Exercise it with no authenticated producer mapping and assert the typed refusal before any repeated backend call.
Do not accept a helper-only refusal or an effect receipt as proof of terminal result retrieval.
Approval tests assert Arbora returns EG's decision unchanged and the SDK refuses a mismatched binding.
Use bounded barriers to prove notification arrival before the backend completes.
Assert no messages arrive after terminal completion and cache state is cleared.
Record server revision, transport, exact command, result and redacted trace receipt.
These are implementation acceptance requirements; specification checks do not run them.


- `SCION-CONNECTOR-CONTROL-R046.7`: `tests/test_oauth_loopback_state.py::test_loopback_callback_requires_exact_state` exercises real loopback requests with matching, missing, duplicate and invalid state or code.
- `SCION-CONNECTOR-CONTROL-R046.10`: `tests/test_oauth_manual_state.py` tests TTY and file fallback against invalid targets and state.

## Scoped credential and inline authorization acceptance

CC-56 through CC-61 bind SCION-CONNECTOR-CONTROL-R035.1 through R035.6 in tests/test_scoped_credential_transport.py.
Use a real served SDK connector, controlled local OIDC/provider servers and the qualified host challenge/vault fixture.
Enter tools/call with one granted client; assert exactly one credential resolution and authenticated provider request.
Repeat with a co-located unrelated client, wrong tenant, expired grant and revoked authority; assert zero resolver/provider calls.
Test environment and vault references equally; a failed vault grant cannot fall back to process-visible credentials.
For R046, invoke the actual certify command and the served connector's credential-missing path, not only PkceAuthManager directly.
Complete an S256 challenge through a real HTTP callback and read the host persistence receipt before observing the resumed request.
Test browser opening failure, callback failure, absent input, input timeout, cancellation, replay and wrong-client redirect submission.
Each case returns the named bounded outcome and creates no token exchange or resumed effect after invalidation.
Fail vault persistence after exchange; readiness must remain false. Restart and retry through current host authority without duplicating the pending operation.
Inspect transport and logs for codes, verifier, raw tokens, pasted responses and credential values. No public output may contain them.
These integration tests have not run. Helper tests and spec checks do not establish runtime completion.


### Served connector and token-profile acceptance

Extend the existing named served credential/PKCE tests through actual REST/MCP ingress, connector dispatch and controlled provider exchanges.
Grant connector A and prove its authorized call succeeds. Keep tenant, principal/client, provider, audience and scopes unchanged, then target connector B.
The SDK refuses caller-forged connector A metadata on B before secret resolution or exchange. It also refuses a genuine B identity that holds only A's grant.
An explicit B grant permits B without changing A's authority. Assert challenge, vault receipt and transport evidence contain the admitted connector.
Use an OIDC provider returning a signed ID token plus opaque access and refresh tokens; the declared mixed profile must succeed.
Separately prove the JWT access-token profile succeeds with valid signatures, audiences, expiry and resource bindings.
Bad JWT signature, nonce, audience, issuer or expiry refuses; a JWT failure must never retry under an opaque profile.
For exchange-bound opaque tokens, validate authenticated provider/client/PKCE and required resource/account/consent evidence without manufacturing JWT claims.
For introspection-required opaque tokens, active and correctly bound evidence succeeds; inactive, unavailable or missing required fields refuses.
An opaque token without provider expiry may use only the explicit bounded host lease. Assert evidence distinguishes the two validity sources.
Forged profile selection, wrong connector, cross-tenant binding, excess scopes and unapproved resource audience all refuse with zero resumed effects.
The outbound opaque profile must not admit an unsigned Arbora API bearer or remove its required tenant claim.
Inspect responses and logs for token/code leakage. These acceptance cases have not run. They require the runtime wiring.

<!-- spec-definition-patch:sdk5-r007-major-version-tests -->
## Major-version compatibility and pre-pin rollout acceptance (R007.1-R007.6)

`tests/test_major_version_models.py` checks inventory digests and receipt bindings.

These future tests have not run. The producer, gate, and writer attachments are not implemented; no VERIFIED evidence exists.

- **Model and inventory:** Assert stable canonical sorting and digest. Refuse duplicate, unidentifiable, or incomplete package inventories.
- **Receipt production:** Test every inventoried package against the exact artifact in isolation. Assert one complete bound receipt per package and unchanged dependency-file bytes.
- **Positive hot path:** Enter the production rollout command and exercise real pin writers. Assert the all-pass set authorizes only bound packages across R009-R013.
- **Incompatible hot path:** Fail one package check through the same entry point. Assert refusal before the first pin write and unchanged manifests and lockfiles.
- **Missing and stale evidence:** Remove a receipt or change the source, pin preimage, inventory, or artifact. Assert typed refusal and no pin changes.
- **Invalid receipt sets:** Test failed, incomplete, cancelled, duplicate, extra, and cross-package receipts. Assert preflight refusal before any write and byte-identical pins.
- **CC-105 / R007.4:** `tests/test_major_version_compatibility_served.py::test_fleet_preflight_refusal_preserves_all_pins` proves preflight refusal preserves every pin byte-for-byte. (planned: the test file does not exist yet.)
- **CC-106 / R007.6:** `tests/test_major_version_compatibility_served.py::test_writer_b_preimage_race_reports_partial_rollout` races B after A writes. It proves B does not write and requires reconciliation. It identifies A as applied and B as refused. (planned: the test file does not exist yet.)
- **Existing acceptance:** Retain R007 fingerprint and live-contract comparison and R009-R013 package migration and import-scan tests.
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-consolidated-primary-20261012-tests -->
## Consolidated SDK future acceptance
- **CC-81 / SCION-CONNECTOR-CONTROL-R051.1:** Validate all identity fields and actual instance IDs. Proposed: `tests/test_sandbox_port.py::test_models_round_trip_and_reject_blank_identity`.
- **CC-82 / SCION-CONNECTOR-CONTROL-R051.2:** A replay returns the reconciled allocation without duplication. Proposed: `tests/test_sandbox_port.py::test_replay_returns_reconciled_allocation`.
- **CC-83 / SCION-CONNECTOR-CONTROL-R051.3:** Exercise the served route, adapter, and result consumer. Proposed: `tests/test_sandbox_provisioner_served.py::test_registered_tool_reaches_provisioner`.
- **CC-84 / SCION-CONNECTOR-CONTROL-R051.4:** Negative cases observe zero unsupported or unauthorized allocations. Proposed: `tests/test_sandbox_port.py::test_refusals_make_zero_provider_calls`.
- **CC-85 / SCION-CONNECTOR-CONTROL-R051.5:** Independent readback matches the bound allocation receipt. Proposed: `tests/test_sandbox_port.py::test_receipt_binds_digests_without_secrets`.
- **CC-86 / SCION-CONNECTOR-CONTROL-R051.6:** The served acceptance proves actual allocation and zero duplicate effects. Proposed: `tests/test_sandbox_provisioner_served.py::test_agents_run_allocates_once_and_reads_back`.
- **CC-87 / SCION-CONNECTOR-CONTROL-R052.1:** Reject absent or malformed provenance and unbounded payloads. Proposed: `tests/test_visual_observation_served.py::test_rejects_unbound_or_unbounded_envelopes`.
- **CC-88 / SCION-CONNECTOR-CONTROL-R052.2:** The next step reads the committed same-run observation only. Proposed: `tests/test_visual_observation_served.py::test_next_step_reads_committed_same_run_reference`.
- **CC-89 / SCION-CONNECTOR-CONTROL-R052.3:** A served two-step test observes matching IDs at result, state, and consumer. Proposed: `tests/test_visual_observation_served.py::test_tools_call_forwards_observation_to_eg_and_au`.
- **CC-90 / SCION-CONNECTOR-CONTROL-R052.4:** Each refusal produces zero provider effects. Proposed: `tests/test_visual_observation_served.py::test_invalid_scope_refuses_before_provider_effect`.
- **CC-91 / SCION-CONNECTOR-CONTROL-R052.5:** EG readback confirms provenance without returning raw content. Proposed: `tests/test_visual_observation_served.py::test_readback_excludes_visual_payload`.
- **CC-92 / SCION-CONNECTOR-CONTROL-R052.6:** The observed path proves reuse and zero effects on refusal. Proposed: `tests/test_visual_observation_served.py::test_two_step_reuse_isolation_and_stale_refusal`.
- **CC-93 / SCION-CONNECTOR-CONTROL-R053.1:** Reject duplicate declarations, literals, and unknown components. Proposed: `tests/test_environment_manifest_served.py::test_model_rejects_duplicates_and_credential_defaults`.
- **CC-94 / SCION-CONNECTOR-CONTROL-R053.2:** Undeclared reads and missing required declarations block startup. Proposed: `tests/test_environment_manifest_served.py::test_missing_and_undeclared_inputs_block_export`.
- **CC-95 / SCION-CONNECTOR-CONTROL-R053.3:** The served launcher consumes the SDK declaration set. Proposed: `tests/test_environment_manifest_served.py::test_host_startup_consumes_sdk_declaration_set`.
- **CC-96 / SCION-CONNECTOR-CONTROL-R053.4:** A secret canary is absent from every refusal diagnostic. Proposed: `tests/test_environment_manifest_served.py::test_refusal_diagnostics_redact_secret_values`.
- **CC-97 / SCION-CONNECTOR-CONTROL-R053.5:** Independent readback reproduces the declaration set and decision. Proposed: `tests/test_environment_manifest_served.py::test_digests_reproduce_from_pinned_inputs`.
- **CC-98 / SCION-CONNECTOR-CONTROL-R053.6:** The healthy case serves; each negative case refuses before admission. Proposed: `tests/test_environment_manifest_served.py::test_served_startup_accepts_declared_and_refuses_invalid`.
- **CC-99 / SCION-CONNECTOR-CONTROL-R054.1:** Planned `tests/test_json_tag_loader_migration_served.py::test_inventory_finds_every_source_loader` validates complete entries, ordering, duplicate rejection and changed source digests.
- **CC-100 / SCION-CONNECTOR-CONTROL-R054.2:** Planned `tests/test_json_tag_loader_migration_served.py::test_registered_operations_match_source_schemas` detects missing loaders, hidden dynamic paths, unmapped operations and every schema/tag difference.
- **CC-101 / SCION-CONNECTOR-CONTROL-R054.3:** Planned `tests/test_json_tag_loader_migration_served.py::test_tools_list_and_call_reach_backend` enters the served wire methods and observes the controlled backend.
- **CC-102 / SCION-CONNECTOR-CONTROL-R054.4:** Planned `tests/test_json_tag_loader_migration_served.py::test_denied_malformed_and_unknown_calls_have_zero_effects` covers each refusal on both source and replacement servers.
- **CC-103 / SCION-CONNECTOR-CONTROL-R054.5:** Planned `tests/test_json_tag_loader_migration_served.py::test_parity_receipt_reconstructs_from_digests` repeats the fixture and compares canonical receipts after excluding declared observation timestamps.
- **CC-104 / SCION-CONNECTOR-CONTROL-R054.6:** The served transport, registration, authorization, dispatch and controlled backend must all participate. Helper-only or import-scan-only checks cannot satisfy this row.

These are required future tests. None ran during definition authoring.
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-consolidated-r054-root-test-20261012 -->

- **CC-80 / SCION-CONNECTOR-CONTROL-R054:** Compare every inventory entry with its served Python surface. Cover each parity and refusal child. Require independent readback before completion.
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-consolidated-r054-binding-marker-20261012 -->

<!-- # spec: SCION-CONNECTOR-CONTROL-R054; planned acceptance link only. -->
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-consolidated-trailer-bindings-20261012 -->
<!-- # spec: SCION-CONNECTOR-CONTROL-R051; planned acceptance link only; proposed CC-81 through CC-86. -->
<!-- # spec: SCION-CONNECTOR-CONTROL-R052; planned acceptance link only; proposed CC-87 through CC-92. -->
<!-- # spec: SCION-CONNECTOR-CONTROL-R053; planned acceptance link only; proposed CC-93 through CC-98. -->
<!-- /spec-definition-patch -->

<!-- spec-definition-patch:sdk-confirmation-r026-1 -->
## Request actor binding (SCION-CONNECTOR-CONTROL-R025-R025.8)

- `SCION-CONNECTOR-CONTROL-R025`: `tests/test_actor_binding_served.py::test_every_transport_gets_the_same_binding_stack`.
- `SCION-CONNECTOR-CONTROL-R025.1`: `tests/test_actor_binding_served.py::test_local_transport_binds_the_system_actor`.
- `SCION-CONNECTOR-CONTROL-R025.2`: `tests/test_actor_binding_served.py::test_authenticated_http_binds_the_token_actor_with_inherited_roles`, `::test_a_service_principal_is_entitled_by_config` and `::test_a_jwt_server_answers_a_tokenless_request_401` and `::test_a_tenantless_token_is_in_its_issuers_tenant`.
- `SCION-CONNECTOR-CONTROL-R025.3`: `tests/test_actor_binding_served.py::test_a_no_auth_http_server_binds_the_trusted_local_actor`, `::test_an_implicit_auth_mode_still_refuses_http`, `::test_unauthenticated_http_binds_the_anonymous_actor` and `tests/test_network_serving.py::test_an_exposed_no_auth_listener_serves_with_one_warning`.
- `SCION-CONNECTOR-CONTROL-R025.4`: `tests/test_actor_binding_served.py::test_a_mutation_without_authentication_is_a_typed_refusal` and `::test_the_binding_middleware_refuses_typed_on_a_bare_server`.
- `SCION-CONNECTOR-CONTROL-R025.5`: `tests/test_actor_binding_served.py::test_current_actor_resolves_system_outside_any_request`, `::test_a_bare_no_auth_server_serves_without_use_actor` and `::test_a_bare_authenticated_server_uses_the_token_identity_and_denies`.
- `SCION-CONNECTOR-CONTROL-R025.6`: `tests/test_actor_binding_served.py::test_the_rate_limiter_runs_after_the_binding_and_keys_on_the_bound_actor`, `::test_the_trusted_local_principal_is_not_throttled_on_stdio`, `::test_the_trusted_local_principal_is_not_throttled_on_http_none` and `::test_an_untrusted_actor_keeps_its_rate_limit`.
- `SCION-CONNECTOR-CONTROL-R025.7`: `tests/test_tool_response_redaction.py::test_a_tool_error_keeps_the_local_path_that_caused_it` and `::test_a_tool_response_redacts_secrets`.
- `SCION-CONNECTOR-CONTROL-R025.7.1`: `tests/test_tool_response_redaction.py::test_a_served_tool_returning_a_raw_remote_dict_is_redacted` (planned; L3 over stdio: a served tool returns an upstream dict holding `runners_token`; the client receives `[REDACTED_SECRET]`).
- `SCION-CONNECTOR-CONTROL-R025.7.2`: `tests/test_tool_response_redaction.py::test_suffix_secret_names_are_redacted` and `::test_descriptive_flag_and_cursor_names_are_kept` (planned; the vectors of contract `secret-redaction.md`).
- `SCION-CONNECTOR-CONTROL-R025.7.3`: `tests/test_tool_response_redaction.py::test_a_minted_secret_is_returned_once_and_marked` and `::test_a_redacted_field_never_serializes_its_value` (planned).
- `SCION-CONNECTOR-CONTROL-R025.7.4`: `tests/test_tool_response_redaction.py::test_trace_and_log_records_of_a_tool_call_hold_no_secret_value` (planned).
- `SCION-CONNECTOR-CONTROL-R025.8`: `tests/test_middleware_typed_refusal.py::test_a_tool_refusal_keeps_its_message`, `::test_a_coded_refusal_keeps_its_code_and_reason`, `::test_a_permission_subclass_is_a_denial_not_an_internal_error` and `::test_an_unexpected_exception_is_still_an_internal_error`.
- `SCION-CONNECTOR-CONTROL-R025.9`: `tests/test_middleware_typed_refusal.py::test_a_declared_refusal_raised_by_an_api_method_arrives_with_its_code`.

All five tests serve a real `create_mcp_server` server. A fastmcp client calls it in memory or over streamable HTTP. No test fakes the identity layer.

## The condensed MCP surface (SCION-CONNECTOR-CONTROL-R940; R020 and R026 roll on, R032 retired)

- The one-tool-per-operation and one-tool-per-method rules are retired: the R020 and R026 rollups now name the condensed surface, and R032 (explicit additional registration) is retired with a pointer; the condensed family (R940) owns the served surface. `tests/test_condensed_surface.py` and `tests/test_tool_surface.py` prove the family (see the R940 rows).
- SCION-CONNECTOR-CONTROL-R026.2 stays live: `tests/test_operation_tools.py::test_keyword_field_is_exposed_under_its_wire_name` proves a manifest parameter named after a Python keyword keeps its wire `name` in the schema while the client method receives `python_name`.
- The surviving per-operation coverage lives on in `tests/test_operation_tools.py`: the manifest schema path, the untyped `params_json` fallback, the result coercion, the verb inference and the name-collision refusal of the served surface.

## Destructive MCP confirmation compatibility (SCION-CONNECTOR-CONTROL-R026.1)

- CC-107 / SCION-CONNECTOR-CONTROL-R026.1: `tests/test_mcp_confirmation_roundtrip.py::test_served_destructive_confirmation_never_bypasses_gate` calls both dispatch paths — the condensed tool handler and the hand-written action dispatch — through served `tools/call`. Run auto 2026-07-28 and legacy 2025-11-25 sessions. Record FastMCP 4.0.11 and MCP 2.3.0. Explicit acceptance yields one HTTPX MockTransport effect. False, truthy-false, nonboolean, decline, cancel, missing content, or elicitation failure yields zero effects.
- CC-108 / SCION-CONNECTOR-CONTROL-R026.1: `tests/test_mcp_confirmation_roundtrip.py::test_legacy_boolean_guard_fails_closed_on_pending_modern_confirmation` runs as a served modern tool. Use the old `if not await` guard. Confirm pending confirmation raises before elicitation or backend effect.
- CC-109 / SCION-CONNECTOR-CONTROL-R026.1: `tests/test_mcp_confirmation_roundtrip.py::test_nondestructive_served_call_does_not_request_confirmation` runs a nondestructive `tools/call` in both client modes and dispatch paths. Confirm it reaches the controlled backend without elicitation.
- CC-110 / SCION-CONNECTOR-CONTROL-R026.1: `tests/test_mcp_confirmation_roundtrip.py::test_missing_or_unversioned_context_denies_before_provider_effect` proves those contexts cancel before the controlled backend. Record package versions from live request context. Helper-only tests cannot satisfy CC-107.

## Keyword-named manifest fields (SCION-CONNECTOR-CONTROL-R026.2)

- SCION-CONNECTOR-CONTROL-R026.2: `tests/test_operation_tools.py::test_keyword_field_is_exposed_under_its_wire_name` registers a manifest with `from` and `in` fields. The listed schema shows `from` and `in`, `in` stays required, and a served call delivers `from_` and `in_` to the client.
<!-- /spec-definition-patch -->


## API-key cookie isolation acceptance

- **CC-111 / R028.3:** Run the sync case at tests/test_http_client.py::test_api_key_client_isolates_cookies_across_response_statuses. Run the async case at tests/test_http_client.py::test_async_api_key_client_isolates_cookies_across_response_statuses. Seed the HTTPX jar and add explicit Cookie headers. Return Set-Cookie with 302 login, 307 redirect, 500 error, and 200 success responses. Assert requests omit Cookie and responses omit Set-Cookie. Confirm the jar stays empty and the configured x-api-key remains. Confirm status and Location stay unchanged. Confirm the client never follows the redirect.
- **CC-112 / R028.3:** Run tests/test_http_client.py::test_async_api_key_client_isolates_concurrent_callers. Block the responder until both callers send requests through one shared API-key client. Assert explicit and jar-seeded cookies reach neither request. Confirm responses cannot seed the shared cookie jar.
- **CC-113 / R028.3:** Run tests/test_http_client.py::test_non_api_key_client_preserves_existing_cookie_behavior. Confirm the Bearer client retains its existing HTTPX cookie-jar behavior. Keep the existing TLS, origin, redirect, and retry tests.
- **CC-114 / R028.3:** Run downstream acceptance through real modern MCP tools/call. Pin the immutable SDK commit and use a controlled provider transport. Exercise login and finishOAuth before protected calls. Repeat through two distinct MCP clients that share one API-key HTTP client. Assert every provider call carries no Cookie and uses the configured API key. Make no live provider or credential calls.

## Declared auth client factory acceptance

- **CC-115 / R028.4:** Run tests/test_auth_declarations.py against stub servers. Cover Bearer, ApiKey (header and query), Basic and SessionLogin shapes. Assert a 401 after a rotated secret retries once and an unchanged secret does not. Assert ClientCredentials and RefreshToken refresh before expiry, re-mint once on a 401 and keep a rotated refresh token. Assert a CA bundle is trusted only through the declared TLS name. Assert no secret appears in repr, log records or errors, and an incomplete declaration raises AuthConfigurationError.

## JSON loader served acceptance matrix

Seed 5489 must create two isolated servers and controlled backends for each inventory entry.
The fixture must preserve the pinned source JSON, declared Python target and identical operation inputs.
Compare tools/list names, normalized schemas and tags before tools/call.
Run every mapped operation, including each default and explicitly enabled registration kind.
Record results and backend counts independently of the client response.
A permitted call must reach its backend once; each refused call must reach it zero times.
Negative cases include unknown operation, malformed input, denied caller, unsupported mode, name collision and schema mismatch.
Run destructive acceptance and decline on the condensed dispatch path and the hand-written action dispatch under R026.1.
A dynamically resolved or unreadable loader must remain unresolved and block the gate.
Removing a source operation or changing a schema, tag or refusal must fail the parity comparison.
Repeat the seed and compare canonical receipts after excluding only declared observation timestamps.
Missing source fixtures must fail; import scans and mocked dispatch alone cannot prove served acceptance.

Every comparison must name the exact source_operation_id, target_operation_id and target_registration from the inventory.
Duplicate source or target mappings and unpaired schema/refusal evidence must fail reconstruction.

## SDK environment declaration acceptance

Seed 53 must pin SDK and Arbora package revisions and all source census inputs.
Import environment_declarations through the installed public config module.
List every SDK literal reader and each explicit dynamic binding independently of the exporter.
Test unknown files, aliases, missing bindings, duplicate names, conflicting defaults and unsupported conditions.
Test inherited-environment forwarding with a complete downstream binding and with an unresolved edge.
A missing export must refuse; it must never produce an empty successful manifest fragment.
Assert that EnvironmentDeclarationError carries a refused receipt and no declarations.
Every available export must have outcome available and no unresolved call sites.
Shuffle file and binding order and compare canonical rows, declaration digests and census digests.
Inject distinct secret canaries through process configuration and credential references.
Assert none appears in exported rows, receipts, errors, logs or diagnostic output.
Safe static defaults and null must retain the host schema's exact meaning.

The served fixture must run the real Arbora launcher with the installed SDK export and controlled remaining owner manifests.
Valid enabled components must start and serve a probe.
Missing required settings, malformed values and unresolved declarations must open zero listeners and start zero children.
Enable and disable the same conditional component; only the enabled case must require its credential.
Denied startup must retain component, input name and typed reason without the value.
Record host and SDK revisions, fixture seed, manifest and census digests, process exit and independently observed effect counts.
The host records its own decision; the SDK export receipt supplies no startup authority.
Missing host or AU producer implementation keeps the corresponding served acceptance pending.

## Connector runtime utilities moved from agent-utilities (R014.2-R014.23)

- `SCION-CONNECTOR-CONTROL-R014.2`: `tests/test_connector_runtime_from_au.py::test_r014_2_file_lock_exclusive_and_nonblocking` holds a lock, proves a second descriptor is refused, then acquires it after release.
- `SCION-CONNECTOR-CONTROL-R014.3`: `test_r014_3_tool_version_stamps_async_tool`.
- `SCION-CONNECTOR-CONTROL-R014.4`: `test_r014_4_runtime_secret_references` covers resolution, refusal, non-disclosure and the argparse action.
- `SCION-CONNECTOR-CONTROL-R014.5`: `test_r014_5_validate_base_url` covers literal and resolved refusal and loopback control.
- `SCION-CONNECTOR-CONTROL-R014.6`: `test_r014_6_pii_sanitizer_redacts`.
- `SCION-CONNECTOR-CONTROL-R014.7`: `test_r014_7_paths_honour_overrides`.
- `SCION-CONNECTOR-CONTROL-R014.8`: `test_r014_8_delegation_helpers`.
- `SCION-CONNECTOR-CONTROL-R014.9`: `test_r014_9_no_credential`.
- `SCION-CONNECTOR-CONTROL-R014.10`: `tests/test_connector_runtime_adds.py::test_r014_10_token_auth_envelope_and_error_mapping` and `test_r014_10_auth_strategies_and_retries` cover the header token, envelope, error mapping, redaction, destructive gate, 429 backoff, 401 refresh and TLS-override refusal.
- `SCION-CONNECTOR-CONTROL-R014.11`: `tests/test_connector_runtime_adds.py::test_r014_11_browser_auth_pkce_store_and_refresh` covers the S256 challenge, the 0600 store, the proactive refresh and the API-key override.
- `SCION-CONNECTOR-CONTROL-R014.12`: `tests/test_connector_runtime_adds.py::test_r014_12_graphql_helpers_sync_async_and_failure`.
- `SCION-CONNECTOR-CONTROL-R014.13`: `tests/test_connector_runtime_adds.py::test_r014_13_external_access_descriptor`.
- `SCION-CONNECTOR-CONTROL-R014.14`: `tests/test_connector_runtime_adds.py::test_r014_14_env_drift_against_declarations` builds a connector with each read and declaration kind and checks the exact findings and the `--check` exit.
- `SCION-CONNECTOR-CONTROL-R014.15`: `tests/test_document_sources.py::test_connector_ingestion_syncs_external_acl` ingests a restricted file and a quarantined one. It asserts the committed access properties and that no local path is persisted.
- `SCION-CONNECTOR-CONTROL-R014.16`: `tests/test_http_dns_pinned_egress.py` covers pinned Host/SNI, private-resolution refusal, the private allow-list, loopback, plaintext, peer mismatch, URL limits and allow-list validation.
- `SCION-CONNECTOR-CONTROL-R014.17`: `tests/test_base_install_mcp_free.py` imports the base modules with `fastmcp` and `mcp` blocked and checks the MCP surface names the extra.
- `SCION-CONNECTOR-CONTROL-R014.18`: `tests/test_served_security_and_provider_profile.py::test_r014_18_*` cover refusal without auth or audience and the middleware's identity/tenant/ACL/session cases. They also cover default application by `create_mcp_server`, the logged override and the static tenant claim.
- `SCION-CONNECTOR-CONTROL-R014.19`: `tests/test_served_security_and_provider_profile.py::test_r014_19_*` cover resolution, close, every failure code and every invalid document.
- `SCION-CONNECTOR-CONTROL-R014.20`: `tests/test_served_security_and_provider_profile.py::test_r014_20_entry_point_groups_use_the_sdk_namespace`.
- `SCION-CONNECTOR-CONTROL-R014.22`: `tests/test_embeddings.py` covers `openai` and `ollama` provider requests, sub-batching and bearer auth from a reference. It also covers body non-disclosure, invalid settings, caching per endpoint and the DNS-pinned no-redirect client.
- `SCION-CONNECTOR-CONTROL-R014.23`: `tests/test_compute_adapter.py` covers SPARQL algorithm selection and the served run. It also covers refusal of unbound analyses and unserved methods and IRI and client-path validation. It covers the unavailable endpoint and the compute-only scopes.
- `SCION-CONNECTOR-CONTROL-R014.25`: `tests/test_connector_runtime_adds.py::test_r014_25_sdk_consumed_env_not_dead` declares the TLS profile variables for a connector that reads none. It expects no finding. A non-SDK variable stays `DEAD`.
- `SCION-CONNECTOR-CONTROL-R014.26`: `tests/test_connector_runtime_adds.py::test_r014_26_parser_settings_not_dead` declares parser settings for a connector that reads none. It expects no finding.

## Connector packs authored as Turtle (R067)

- `SCION-CONNECTOR-CONTROL-R067`: Rollup closes when every child `.1` to `.8` passes its proving test.
- `SCION-CONNECTOR-CONTROL-R067.1`: `tests/test_pack_declaration.py::test_declaration_round_trip_and_nested_property_refusal`.
- `SCION-CONNECTOR-CONTROL-R067.2`: `tests/test_pack_turtle.py::test_emit_is_deterministic_and_uses_engine_terms`.
- `SCION-CONNECTOR-CONTROL-R067.3`: `tests/test_pack_declaration.py::test_views_render_and_fingerprint_id_is_sdk_owned`.
- `SCION-CONNECTOR-CONTROL-R067.4`: `tests/test_pack_turtle.py::test_preflight_uses_engine_validation`.
- `SCION-CONNECTOR-CONTROL-R067.5`: `tests/test_pack_turtle.py::test_content_pack_carries_contract_entry`.
- `SCION-CONNECTOR-CONTROL-R067.6`: `tests/test_pack_declaration.py::test_declaration_refusals_name_the_field`.
- `SCION-CONNECTOR-CONTROL-R067.7`: `tests/test_pack_declaration.py::test_certification_records_accepted_contract_digest`.
- `SCION-CONNECTOR-CONTROL-R067.8`: `tests/test_pack_rdf_served.py::test_declaration_to_engine_pack_end_to_end`.

## SCION-CONNECTOR-CONTROL-R068 acceptance

| Case | Row | Proving test and observation |
|---|---|---|

| Model | `SCION-CONNECTOR-CONTROL-R068.1` | `tests/test_seed_graph.py::test_seed_declaration_round_trips`: A round trip keeps every field and refuses a blank instance IRI. |

| Behavior | `SCION-CONNECTOR-CONTROL-R068.2` | `tests/test_seed_graph.py::test_seed_turtle_is_deterministic`: Two emissions of one declaration are byte-identical, with one digest per part. |

| Wiring | `SCION-CONNECTOR-CONTROL-R068.3` | `tests/test_seed_graph.py::test_server_registers_seed_and_notifies`: A served connector lists the seed resource, and a digest change sends one notification. |

| Refusal | `SCION-CONNECTOR-CONTROL-R068.4` | `tests/test_seed_graph.py::test_seed_refusals`: Each case raises its code, and no seed resource is served. |

| Evidence | `SCION-CONNECTOR-CONTROL-R068.5` | `tests/test_seed_graph.py::test_resource_metadata_carries_digest`: The resource metadata digest equals the digest of the body. |

| Hot-path proof | `SCION-CONNECTOR-CONTROL-R068.6` | `tests/test_seed_graph_served.py::test_connector_serves_contract_resources_and_notifies`: The client reads all three resource kinds, and the change sends one notification with a new seed digest. |


Hot-path proof for `SCION-CONNECTOR-CONTROL-R068`: `tests/test_seed_graph_served.py::test_connector_serves_contract_resources_and_notifies`.

## SCION-CONNECTOR-CONTROL-R069 acceptance

| Case | Row | Proving test and observation |
|---|---|---|

| Model | `SCION-CONNECTOR-CONTROL-R069.1` | `tests/test_transport_contract.py::test_transport_contract_round_trips`: A round trip keeps every field and refuses an unknown protocol or pushdown value. |

| Behavior | `SCION-CONNECTOR-CONTROL-R069.2` | `tests/test_transport_contract.py::test_registry_one_transport_per_protocol`: The registry holds one transport per protocol, and a stream contract with a filter refuses. |

| Wiring | `SCION-CONNECTOR-CONTROL-R069.3` | `tests/test_transport_contract.py::test_certification_checks_registry`: Certification of a pack reaches the registry check. |

| Refusal | `SCION-CONNECTOR-CONTROL-R069.4` | `tests/test_transport_contract.py::test_transport_refusals`: Each case refuses with its code. |

| Evidence | `SCION-CONNECTOR-CONTROL-R069.5` | `tests/test_transport_contract.py::test_certification_records_matrix`: The certification file lists every declared protocol with its transport module. |

| Hot-path proof | `SCION-CONNECTOR-CONTROL-R069.6` | `tests/test_transport_contract_served.py::test_declared_transports_serve_virtual_reads`: Each read returns rows through its declared transport, and the engine records the protocol. |


Hot-path proof for `SCION-CONNECTOR-CONTROL-R069`: `tests/test_transport_contract_served.py::test_declared_transports_serve_virtual_reads`.
- `SCION-CONNECTOR-CONTROL-R780.1` to `SCION-CONNECTOR-CONTROL-R780.5`: `tests/test_au_helper_parity.py` (5 tests).
- `SCION-CONNECTOR-CONTROL-R780.7`: `tests/test_http_airgap.py` covers both governed HTTP clients and refusal before transport.
- `SCION-CONNECTOR-CONTROL-R780.8`: `tests/test_http_standard_headers.py` checks standard headers and caller overrides on the transport path.
- `SCION-CONNECTOR-CONTROL-R780.10`: `tests/test_async_resilience.py` checks the callable retry and refusal paths.
- `SCION-CONNECTOR-CONTROL-R780.9`: `tests/test_http_requests.py` covers Requests TLS, timeout, headers and air-gap redirects.
- `SCION-CONNECTOR-CONTROL-R780.11`: `tests/test_sync_resilience.py` checks blocking callable retries and refusal paths.
- `SCION-CONNECTOR-CONTROL-R780.12`: `tests/test_explicit_env_expansion.py` checks explicit values and defaults.
- `SCION-CONNECTOR-CONTROL-R781`: `tests/test_trajectory_recorder.py`.
- `SCION-CONNECTOR-CONTROL-R014.21.1`: `tests/test_a2a_protocol.py` streams oversized card, send and poll replies, and refuses compressed replies before reading.
- `SCION-CONNECTOR-CONTROL-R014.21.2`: A future served test exercises the optional A2A app with the caller's broker and storage.
- `SCION-CONNECTOR-CONTROL-R782`: `tests/test_stream_adapter.py`.

## SCION-CONNECTOR-CONTROL-R070

`tests/test_current_plan.py` uses synthetic JSON and Python values. Positive cases cover available empty/populated snapshots, all statuses, unavailable/null and ordered JSON round trips. Negative cases cover unknown authority fields, scalar coercion, negative/bool revisions, invalid statuses, empty/oversized IDs, naive/non-UTC/reversed timestamps, availability mismatch and malformed nested instances. Frozen tuples and model fields refuse mutation. These tests require no server, engine or model call.

## SCION-CONNECTOR-CONTROL-R071

`tests/test_connector_identity.py` resolves the name from a fake entry-point table and from a `pyproject.toml`. It checks the refusal of zero, duplicate and invalid names. It builds both `for_package` constructors under one name. It checks the refusal of content that disagrees with its manifest.

## SCION-CONNECTOR-CONTROL-R019.1

`tests/test_connector_run.py` builds a fixture connector distribution (installed metadata, package, content) and starts it through `build_server` and `run`. It checks the served tools, skills, prompts, ontology and `connector://resources`, the metadata version, each transport and the unknown-transport refusal.

## SCION-CONNECTOR-CONTROL-R019.2

`tests/test_connector_hooks.py` declares each bootstrap hook on the fixture connector and builds it with `build_server`. It lists the tools for `tool_registry` with its declared tag and toggle. It lists the action-routed registrar tool of `action_tools` preserved exactly as registered, with the toggle on and off. It lists a decorated and a plain inline tool. It requests the declared route and `/ready` for a ready, a down and a raising probe. The raising probe's message never appears in the response. It reads every `RegistrationContext` field and serves content from `content_root`. The SDK refuses reserved, relative and repeated routes and escaping content roots. It also refuses `tools` with `tool_registry`. `tests/test_ingest_strategies.py` runs `ingest_registration` with a `RegistrationContext`.

## SCION-CONNECTOR-CONTROL-R019.3

`tests/test_connector_hooks.py` parses interpolated and absolute config mount sources from a `pyproject.toml` table. It refuses a non-list field, relative or escaping paths, a target outside `/etc`, an extra key, a non-string value and a repeated target. It reads the schema's required keys. The `config_mounts` conformance check passes for the fixture and fails for a mount on `/`.

## SCION-CONNECTOR-CONTROL-R019.4

`tests/test_connector_run.py` builds the fixture connector with a declared `manifest` for a merge operation. It asserts `build_server` forwards the manifest to the tool surface and the served merge tool carries `meta.owner_approval_required`. It asserts a merge write without the flag refuses at registration with `TOOL_APPROVAL_FLAG_MISSING`. `tests/test_condensed_surface.py` pins `needs_owner_approval`: a merge or arm-merge write needs the flag, a read, a `cancel_` or `disable_` prefix and a name without the `merge` token do not.

## SCION-CONNECTOR-CONTROL-R071.1

`tests/test_connector_run.py` resolves content directories and the installed declaration for a fixture with one entry point. `tests/test_conformance_plugin.py` rejects a removed provider group.

## SCION-CONNECTOR-CONTROL-R071.2

`tests/test_connector_run.py` reads the distribution, connector and server versions from metadata and refuses an uninstalled distribution. `tests/test_conformance_plugin.py` rejects a module that spells `__version__`.

## SCION-CONNECTOR-CONTROL-R072

`tests/test_certify_connector_rename.py` gives the fixture fingerprints an older connector name. `--check` refuses the checkout. `--write` rewrites the name from the manifest, and `--check` then passes. (planned: the file was removed with the declaration rework and is to be re-added.)

## Retired splitter and successor parity, and actor forwarding (R020.3, R020.4, R902)

- `SCION-CONNECTOR-CONTROL-R020.3`: retired; router tools are preserved whole and never split (SCION-CONNECTOR-CONTROL-R940.5). `tests/test_condensed_surface.py::test_hand_written_tools_are_preserved_whole` proves a routed tool is served exactly as registered.
- `SCION-CONNECTOR-CONTROL-R020.5`: retired; the risk class comes from the condensed tool's method set and annotations (SCION-CONNECTOR-CONTROL-R940.2).
- `SCION-CONNECTOR-CONTROL-R020.4`: retired; the release gate reports the tool-name diff instead of refusing a rename (SCION-CONNECTOR-CONTROL-R940.4). `tests/test_certify_tool_diff.py::test_the_release_diff_reports_kept_added_and_removed_tools` proves the report.
- `SCION-CONNECTOR-CONTROL-R902`: The rollup holds when its six children hold.
- `SCION-CONNECTOR-CONTROL-R902.1`: A unit test reads the flag from a fixture manifest.
- `SCION-CONNECTOR-CONTROL-R902.2`: Tests cover one actor-required call and one ordinary call.
- `SCION-CONNECTOR-CONTROL-R902.3`: A served test calls an actor-required tool with a forwarded token and reads the subject.
- `SCION-CONNECTOR-CONTROL-R902.4`: A served test asserts each refusal and no upstream call.
- `SCION-CONNECTOR-CONTROL-R902.5`: A test reads the trace event and asserts no token.
- `SCION-CONNECTOR-CONTROL-R902.6`: `tests/test_actor_forwarding_served.py::test_actor_required_tool_binds_forwarded_user` passes.

Hot-path proof for `SCION-CONNECTOR-CONTROL-R902`: `tests/test_actor_forwarding_served.py::test_actor_required_tool_binds_forwarded_user`.
- `SCION-CONNECTOR-CONTROL-R030.1`: `tests/test_graphql_client.py` passes. It covers auth headers, bounded retry, redaction, pagination and the async call.

- `SCION-CONNECTOR-CONTROL-R074`: See each child.
- `SCION-CONNECTOR-CONTROL-R074.1`: `tests/test_resource_descriptor.py::test_descriptor_round_trips_and_names_only_a_credential_reference` builds a descriptor, serialises it and reads it back.
- `SCION-CONNECTOR-CONTROL-R074.2`: `tests/test_prompt_role.py::test_prompt_role_and_concepts_reach_the_pack_entry` packs a `system` prompt and reads `role` and the class IRIs from the entry.
- `SCION-CONNECTOR-CONTROL-R074.3`: `tests/test_pack_surfaces.py::test_pack_lists_all_surfaces_and_contract` builds a fixture pack and reads six counts and one contract from the manifest.
- `SCION-CONNECTOR-CONTROL-R074.4`: `tests/test_pack_surfaces.py::test_live_resource_listing_equals_pack_descriptors` compares `resources/list` with the pack entries.
- `SCION-CONNECTOR-CONTROL-R074.5`: `tests/test_resource_descriptor.py::test_build_refuses_unmapped_unknown_unpaged_and_secret_descriptors` asserts each of the four codes.
- `SCION-CONNECTOR-CONTROL-R074.6`: `tests/test_pack_surfaces_served.py::test_factory_serves_and_packs_every_surface_with_a_parseable_contract`.
- `SCION-CONNECTOR-CONTROL-R074.7`: `tests/test_resource_declarations.py::test_real_connector_repos_list_yields_a_proposed_resource` derives the github-agent repository list. `tests/test_resource_declarations.py::test_scaffolded_connector_serves_derived_resources` reads the served `manifest://connector/resources`.
- `SCION-CONNECTOR-CONTROL-R075`: See each child.
- `SCION-CONNECTOR-CONTROL-R075.1`: `tests/test_single_declaration.py::test_server_serves_declaration_live_and_runner_reads_only_that` lists `connector://resources` as the only resource of a declared server.
- `SCION-CONNECTOR-CONTROL-R075.2`: `tests/test_single_declaration.py::test_build_declaration_maps_meta_without_any_file`, `::test_connector_sources_module_declares_by_tool_name`, `tests/test_source_sync.py::test_tool_surface_serves_declarations` and `tests/test_for_each.py::test_for_each_is_in_the_served_schema`.
- `SCION-CONNECTOR-CONTROL-R075.3`: `tests/test_single_declaration.py::test_declared_connector_must_match_descriptor`, `::test_server_without_a_sync_preset_is_refused` and `::test_certify_reads_the_declaration_and_checks_tools_live`.
- `SCION-CONNECTOR-CONTROL-R075.4`: `tests/test_single_declaration.py::test_prompt_serves_its_directive_and_carries_metadata_over_mcp`.
- `SCION-CONNECTOR-CONTROL-R075.5`: `tests/test_single_declaration.py::test_skill_directory_name_matches_frontmatter_name`.
- `SCION-CONNECTOR-CONTROL-R075.6`: `tests/test_ingest.py::test_change_set_maps_to_exact_declared_references`.
- `SCION-CONNECTOR-CONTROL-R075.7`: `tests/test_pack_resource_schema.py::test_pack_satisfies_engine_resource_schema_rule`. `tests/test_eg_pack_entry_kinds.py` proves the SDK against the engine floor. Its tests are `test_every_sdk_module_imports_against_the_engine`, `test_every_mapped_entry_kind_exists_in_the_engine`, `test_a_manifest_resource_has_no_pack_entry_kind` and `test_a_pack_builds_against_the_engine`.

- **R028.1 pinned TLS identity:** Run `tests/test_http_egress.py::test_pinned_transport_verifies_original_tls_hostname`. A local TLS server presents a certificate for localhost. A request to a different logical hostname fails even when the caller supplies localhost as SNI. A request to localhost succeeds through the pinned address and retains its Host header.
- **R028.2 construction and pinning:** Run `tests/test_http_egress_construction.py`. Both factories refuse unsafe literal hosts before creating a transport. An allowed private host completes a real pinned request. DNS lookup occurs at request time.

- **R028.1 canonical loopback:** `tests/test_http_egress.py::test_loopback_hostname_canonicalization` refuses mixed-case and dotted localhost names unless the policy admits loopback or names that host. A different host is not covered by the exception.

- `SCION-CONNECTOR-CONTROL-R035.7`: `tests/test_credentials.py::test_openbao_ignores_ambient_proxy` and `tests/test_credentials.py::test_openbao_never_follows_redirects`.
# Tool schema estimate

R045.3 uses a captured tool's canonical body and checks byte boundaries and
non-ASCII text against the named divisor.

- **R039 external evidence:** The container-manager test
  `tests/test_access_contracts.py::test_served_deployment_access_contract_matches_fixture` (planned: the test file does not exist yet.)
  uses a synthetic Kubernetes provider and a real MCP tool call. Its owner
  repository merged commit `db08ad5123a1b12ef715d237d2d3aa6e49aac330` after
  green checks. This is not a local test binding or engine mapping proof.

- **R038 external evidence:** The uptime-kuma-agent test
  `tests/test_service_health.py::test_served_health_contract` calls the served (planned: the test file does not exist yet.)
  MCP tool with a synthetic provider and checks its response and access
  contract. Owner merge `1915fce3ef886c82ce17edbf9cb0d92bdfe50dfb` passed
  its PR checks. This is not SDK-local evidence or engine mapping proof.

- **SCION-CONNECTOR-CONTROL-R650.1:** Acceptance binds the wheel a connector runs from to the digest its release recorded: a matching pin provisions, and an unreported, invalid, unavailable, missing or differing digest refuses before any pack is imported.

## Malformed Retry-After (SCION-CONNECTOR-CONTROL-R780.3)

`tests/test_http_units.py::test_retry_policy_decisions` checks malformed
non-ASCII digits and oversized ASCII values.
`tests/test_http_client.py::test_sync_transport_falls_back_for_non_ascii_retry_after`
checks bounded fallback through the governed transport.

## Tool pin coverage (SCION-CONNECTOR-CONTROL-R004.1)

`tests/test_artifacts_discovery.py::test_contract_pin_normalization_rejects_incomplete_tool_sets`
checks empty, missing, extra and duplicate captures against served MCP tools.
`tests/test_artifacts_discovery.py::test_contract_pin_normalization_rejects_duplicate_live_names`
checks duplicate names in the live response.

## Fleet scan completeness (R014.28)

The fleet scan test uses empty and missing roots, invalid bytes, symbolic
links and duplicate package names. It asserts that none can produce a clean
migration result. A separate test exercises invalid Python syntax.

R014.29 tests literal legacy names in common dynamic import forms, a nonliteral
name and a safe literal import. It does not claim coverage of all runtime calls.

R015.1 also checks incomplete duplicate scans. Invalid Python, unreadable
bytes, empty or missing roots and symbolic links do not report clean.

## Session cookie scope (R028.5)

An HTTPX client logs in once, then calls a matching and nonmatching path. The
test checks cookie path scope and refuses a second origin without dispatch.
Sync and async tests also refuse cross-origin redirects. Direct unguarded
HTTPX use refuses before login.

## A2A response correlation (R014.21.3)

A controlled peer returns the wrong RPC ID, version, task ID or both result
and error. Each call fails without exposing peer content. Boolean IDs refuse.

## Explicit TLS settings (R780.13)

Resolve a service-specific profile from an injected mapping. Conflicting
process settings do not alter the result, and an unknown profile refuses.

- `SCION-CONNECTOR-CONTROL-R035.8`: `tests/test_reference_invariants.py` refuses forged references before resolution.
- `SCION-CONNECTOR-CONTROL-R049.7`: `tests/test_payments.py::test_default_payment_budgets_deny_positive_challenges`.

- `SCION-CONNECTOR-CONTROL-R050.8`: `tests/test_ordered_progress.py` checks ordering, suppression, bounds, redaction and terminal refusal.

- `SCION-CONNECTOR-CONTROL-R650.2`: `tests/test_release_digest.py::test_wheel_and_install_agree_and_every_file_counts` checks wheel and install agree and each file changes the digest; `tests/test_release_digest.py::test_an_edit_after_install_or_a_missing_install_refuses` checks refusals.

- `SCION-CONNECTOR-CONTROL-R048.7`: `tests/test_readable_form.py` covers finite ratios and refuses non-ratios through both constructors.

- `SCION-CONNECTOR-CONTROL-R048.8`: `tests/test_readable_count_score.py` checks the ratio and refuses invalid grades.

- `SCION-CONNECTOR-CONTROL-R046.9`: `tests/test_oauth_token_key_identity.py` tests key collisions and refuses ambiguous legacy files.


- `SCION-CONNECTOR-CONTROL-R014.30`: `tests/test_http_dns_pinned_egress.py` covers shared-address refusal through the URL guard and governed transports.
- `SCION-CONNECTOR-CONTROL-R014.31`: `tests/test_http_dns_pinned_egress.py` checks cancellation during blocked DNS without a transport call.
- `SCION-CONNECTOR-CONTROL-R047.9`: `tests/test_a2a_discovery.py` covers non-finite card refusal through governed fetch and extractor.

## Retry policy snapshot (R028.6)

Mutate caller sets after construction. A sync and an async governed transport
must make only one POST attempt. Refuse fractional or boolean attempt counts
and non-boolean jitter before a request.

## Component health classification

`tests/test_component_health.py` checks immutable state, contradictory
configuration, and enabled-only alert decisions. Served host observation and
alert delivery remain separate integration work.

## Generated trajectory operations

`tests/test_trajectory_recorder.py` checks generated method routing and reports
an uncertain append without retry. It does not claim engine cleanup.
- `SCION-CONNECTOR-CONTROL-R034.1`: `tests/test_windows_portability.py` (all tests).

## Row proof index

Rows that carry no pytest spec marker are proven by the test named in their own requirements row.

| Row | Proof |
|---|---|
| `SCION-CONNECTOR-CONTROL-R009` | `tests/test_fleet_migration_scan.py::test_batch_census_is_clean`, `tests/test_fleet_migration_scan.py::test_batch_census_is_clean` |
| `SCION-CONNECTOR-CONTROL-R010` | `tests/test_fleet_migration_scan.py::test_batch_census_is_clean`, `tests/test_fleet_migration_scan.py::test_batch_census_is_clean` |
| `SCION-CONNECTOR-CONTROL-R011` | `tests/test_fleet_migration_scan.py::test_batch_census_is_clean`, `tests/test_fleet_migration_scan.py::test_batch_census_is_clean` |
| `SCION-CONNECTOR-CONTROL-R012` | `tests/test_fleet_migration_scan.py::test_batch_census_is_clean`, `tests/test_fleet_migration_scan.py::test_batch_census_is_clean` |
| `SCION-CONNECTOR-CONTROL-R013` | `tests/test_fleet_migration_scan.py::test_batch_census_is_clean`, `tests/test_fleet_migration_scan.py::test_batch_census_is_clean` |
| `SCION-CONNECTOR-CONTROL-R014.27` | `tests/test_fleet_migration_scan.py::test_census_receipt_names_revisions_and_flags_unresolved`, `tests/test_fleet_migration_scan.py::test_census_receipt_names_revisions_and_flags_unresolved` |
| `SCION-CONNECTOR-CONTROL-R020.1` | `tests/test_fleet_migration_scan.py::test_loader_inventory_complete_and_parity_rejects_differences` |
| `SCION-CONNECTOR-CONTROL-R035.2` | `tests/test_scoped_credential_transport.py::test_exact_grant_required_and_values_discarded` |
| `SCION-CONNECTOR-CONTROL-R035.3` | `tests/test_scoped_credential_transport.py::test_registration_binds_verified_context` |
| `SCION-CONNECTOR-CONTROL-R035.4` | `tests/test_credential_provider.py::test_refusal_reasons_precede_resolver_and_leak_nothing`, `tests/test_credential_provider.py::test_refusal_reasons_precede_resolver_and_leak_nothing` |
| `SCION-CONNECTOR-CONTROL-R035.5` | `tests/test_scoped_credential_transport.py::test_use_record_joins_receipts_and_excludes_secrets` |
| `SCION-CONNECTOR-CONTROL-R035.6` | `tests/test_scoped_credential_transport.py::test_served_bound_credential_resolution` |
| `SCION-CONNECTOR-CONTROL-R037` | `tests/test_operation_contracts.py::test_supplier_and_purchase_order_fields_match_recorded_fixture` |
| `SCION-CONNECTOR-CONTROL-R038` | `tests/test_operation_contracts.py::test_served_health_contract` |
| `SCION-CONNECTOR-CONTROL-R039` | `tests/test_operation_contracts.py::test_deployment_contract_matches_served_fixture` |
| `SCION-CONNECTOR-CONTROL-R045.12` | `tests/test_operation_descriptors.py::test_tools_list_carries_descriptor_and_scopes` |
| `SCION-CONNECTOR-CONTROL-R050.2` | `tests/test_ordered_progress.py::test_concurrent_updates_are_ordered`, `tests/test_request_cache.py::test_entries_expire_at_deadline` |
| `SCION-CONNECTOR-CONTROL-R050.3` | planned `tests/test_tool_context_served.py::test_both_registrars_share_context_identity` |
| `SCION-CONNECTOR-CONTROL-R050.4` | `tests/test_tool_context_served.py::test_refusals_make_zero_backend_calls` |
| `SCION-CONNECTOR-CONTROL-R050.5` | `tests/test_tool_context_served.py::test_receipt_correlates_and_redacts` |
| `SCION-CONNECTOR-CONTROL-R050.6` | `tests/test_tool_context_served.py::test_served_context_progress_and_approval` |
| `SCION-CONNECTOR-CONTROL-R007.2` | `tests/test_major_version_compatibility.py::test_one_receipt_per_package_bound_to_target_and_files_unchanged` |
| `SCION-CONNECTOR-CONTROL-R007.3` | `tests/test_major_version_compatibility_served.py::test_rollout_command_and_every_writer_call_the_gate` |
| `SCION-CONNECTOR-CONTROL-R007.4` | `tests/test_major_version_compatibility.py::test_preflight_refusals_and_post_admission_race` |
| `SCION-CONNECTOR-CONTROL-R007.5` | `tests/test_major_version_compatibility.py::test_decisions_rebuild_from_stored_evidence_and_reuse_refused`, `tests/test_major_version_compatibility.py::test_decisions_rebuild_from_stored_evidence_and_reuse_refused` |
| `SCION-CONNECTOR-CONTROL-R007.6` | `tests/test_major_version_compatibility_served.py::test_fleet_preflight_refusal_preserves_all_pins` |
| `SCION-CONNECTOR-CONTROL-R060` | `tests/test_native_desktop_conformance.py::test_provider_honours_grant_and_leaves_focus` |
| `SCION-CONNECTOR-CONTROL-R065.3` | `tests/test_component_health_served.py::test_ready_body_lists_component_states` |
| `SCION-CONNECTOR-CONTROL-R065.4` | `tests/test_component_health_served.py::test_invalid_state_blocks_report` |
| `SCION-CONNECTOR-CONTROL-R065.5` | `tests/test_component_health_served.py::test_body_has_suppression_reason_and_no_secret` |
| `SCION-CONNECTOR-CONTROL-R065.6` | `tests/test_component_health_served.py::test_unconfigured_and_disabled_suppress_alerts` |
| `SCION-CONNECTOR-CONTROL-R017.1` | `tests/test_tls_bundle_served.py::test_connector_call_verifies_against_bundle_and_refuses_mismatch` |
| `SCION-CONNECTOR-CONTROL-R650.1.1` | `tests/test_release_evidence.py::test_release_resource_is_served_and_not_packed` |
| `SCION-CONNECTOR-CONTROL-R650.1.2` | `tests/test_release_cli.py::test_digest_command_prints_pins_and_refuses_a_bad_wheel` |
| `SCION-CONNECTOR-CONTROL-R650.1.3` | `tests/test_runner_release.py::test_each_code_blocks_provisioning` |
| `SCION-CONNECTOR-CONTROL-R650.1.4` | `tests/test_runner_release.py::test_pins_come_from_the_caller_or_the_engine_record` |
| `SCION-CONNECTOR-CONTROL-R650.1.5` | `tests/test_release_verification_served.py::test_runner_refuses_unpinned_and_altered_release` |
| `SCION-CONNECTOR-CONTROL-R904.1` | `tests/test_ordered_equivalent_fallback.py::test_transport_follows_ranked_path_order`, `tests/test_ordered_equivalent_fallback.py::test_transport_follows_ranked_path_order` |
| `SCION-CONNECTOR-CONTROL-R904.2` | `tests/test_ordered_equivalent_fallback.py::test_outcomes_report_through_evaluate`, `tests/test_ordered_equivalent_fallback.py::test_outcomes_report_through_evaluate` |
| `SCION-CONNECTOR-CONTROL-R904.3` | `tests/test_ordered_equivalent_fallback.py::test_served_read_fails_over_in_ranked_order` |
| `SCION-CONNECTOR-CONTROL-R905` | `tests/test_distilled_upload.py::test_batches_carry_scorer_identity_and_retry_is_idempotent` |
| `SCION-CONNECTOR-CONTROL-R906` | `tests/test_provisioner_conformance.py::test_allocate_replay_unknown_reconcile` |
| `SCION-CONNECTOR-CONTROL-R907` | `tests/test_pack_seed_resource.py::test_seed_resource_captured_into_pack` |
| `SCION-CONNECTOR-CONTROL-R908` | `tests/test_environment_declarations.py::test_every_read_is_declared` |
| `SCION-CONNECTOR-CONTROL-R909` | `tests/test_desktop_port.py::test_provider_never_captures_focus` |
| `SCION-CONNECTOR-CONTROL-R910` | `tests/test_observation_contract.py::test_observation_triple_required` |
| `SCION-CONNECTOR-CONTROL-R911` | `tests/test_resource_protocol_declaration.py::test_declaration_pairs_and_manifest_round_trip` |
| `SCION-CONNECTOR-CONTROL-R912` | `tests/contract/test_virtual_graph_dialect.py::test_dialect_and_capabilities_are_validated` (planned), `tests/conformance/test_virtual_graph_descriptor.py::test_descriptor_declares_dialect` (planned) |
| `SCION-CONNECTOR-CONTROL-R913` | `tests/test_capability_contract.py::test_contract_unifies_tool_and_skill_and_contribution_needs_read_model` |
| `SCION-CONNECTOR-CONTROL-R914` | `tests/upstreams/test_registry_served.py::test_two_stdio_upstreams_are_namespaced_and_lazy` |
| `SCION-CONNECTOR-CONTROL-R914.1` | `tests/upstreams/test_decl_model.py::test_decl_round_trips_and_refuses_wrong_kind_fields` |
| `SCION-CONNECTOR-CONTROL-R914.2` | `tests/upstreams/test_stdio_roots.py::test_missing_roots_refuse_and_empty_roots_pass_no_flag` |
| `SCION-CONNECTOR-CONTROL-R914.3` | `tests/upstreams/test_upstream_credentials.py::test_secrets_never_reach_logs_or_status_and_literals_refuse` |
| `SCION-CONNECTOR-CONTROL-R914.4` | `tests/upstreams/test_bridge_mode.py::test_token_file_is_private_and_removed_and_remote_address_refuses` |
| `SCION-CONNECTOR-CONTROL-R914.5` | `tests/upstreams/test_loader_wiring.py::test_namespaced_names_tags_and_collision_refusal` |
| `SCION-CONNECTOR-CONTROL-R914.6` | `tests/upstreams/test_toggles_and_strategy.py::test_disabled_skips_and_warn_isolates_a_failing_upstream` |
| `SCION-CONNECTOR-CONTROL-R914.7` | `tests/upstreams/test_activation.py::test_activation_is_per_session_lazy_and_capped` |
| `SCION-CONNECTOR-CONTROL-R914.8` | `tests/upstreams/test_pool_lifecycle.py::test_one_process_serves_many_sessions_and_restart_and_idle_reap` |
| `SCION-CONNECTOR-CONTROL-R914.9` | `tests/upstreams/test_upstream_health.py::test_inactive_is_not_failure_and_strategy_controls_readiness` |
| `SCION-CONNECTOR-CONTROL-R914.10` | `tests/upstreams/test_elicitation_passthrough.py::test_single_prompt_forwarded_and_decline_when_client_cannot_elicit` |
| `SCION-CONNECTOR-CONTROL-R914.11` | `tests/upstreams/test_drift.py::test_fingerprint_mismatch_reports_names_and_refuse_hides_namespace` |
| `SCION-CONNECTOR-CONTROL-R914.12` | `tests/upstreams/test_certify_upstreams.py::test_certify_excludes_proxied_tools_from_pins` |
| `SCION-CONNECTOR-CONTROL-R914.13` | `tests/upstreams/test_upstream_exchange.py::test_bound_upstream_rewrites_paths_stages_inputs_and_publishes` |
| `SCION-CONNECTOR-CONTROL-R916` | `tests/test_surface_contracts.py::test_served_contracts_resource_carries_the_declaration` |
| `SCION-CONNECTOR-CONTROL-R916.1` | `tests/test_surface_contracts.py::test_vocabulary_rolls_up_to_core_and_never_imports_it` |
| `SCION-CONNECTOR-CONTROL-R916.2` | `tests/test_surface_contracts.py::test_builders_normalise_lists_and_render_deterministic_individuals` |
| `SCION-CONNECTOR-CONTROL-R916.3` | `tests/test_surface_contracts.py::test_no_declaration_serves_no_contracts_resource`, `tests/test_surface_contracts.py::test_contracts_are_cut_into_self_contained_shards_under_the_pack_bound` |
| `SCION-CONNECTOR-CONTROL-R916.4` | `tests/test_surface_contracts.py::test_each_missing_element_is_a_named_finding`, `tests/test_surface_contracts.py::test_an_action_body_field_of_the_upstream_api_is_not_a_condensed_tool`, `tests/test_surface_contracts.py::test_the_standard_condensed_shape_is_not_an_action_finding` |
| `SCION-CONNECTOR-CONTROL-R916.5` | `tests/test_conformance_plugin.py::test_every_check_passes_for_a_conforming_connector` |
| `SCION-CONNECTOR-CONTROL-R916.6` | `tests/test_surface_contracts.py::test_self_check_flags_an_action_routed_tool` |
| `SCION-CONNECTOR-CONTROL-R916.7` | `tests/test_surface_contracts.py::test_complete_drafts_a_full_declaration_for_a_bare_connector` |
| `SCION-CONNECTOR-CONTROL-R916.8` | `tests/test_surface_contracts.py::test_prompt_agent_definitions_are_validated` |
| `SCION-CONNECTOR-CONTROL-R916.9` | `tests/test_surface_contracts.py::test_declared_upstream_tools_count_as_served_and_are_checked_like_registered_ones`, `tests/test_surface_contracts.py::test_declared_upstream_tool_gaps_are_named`, `tests/test_single_declaration.py::test_declared_upstream_tools_are_known_to_connector_sources` |

## SCION-CONNECTOR-CONTROL-R914 acceptance

| Case | Row | Proving test and observation |
|---|---|---|
| Planned | `SCION-CONNECTOR-CONTROL-R914` | `tests/upstreams/test_registry_served.py::test_two_stdio_upstreams_are_namespaced_and_lazy`: Rollup proof (L3). A fixture connector declares two stdio upstreams that run a fixture MCP server. The initial tool list holds the local tools and the four registry tools only. After `registry_activate` for one namespace, that namespace's tools appear as `<namespace>_<tool>` and the other namespace stays hidden. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.1` | `tests/upstreams/test_decl_model.py::test_decl_round_trips_and_refuses_wrong_kind_fields`: A round trip keeps every field. A declaration with `url` and `kind: stdio` refuses with `UPSTREAM_KIND_FIELDS`. A namespace of `Photo_1` refuses with `UPSTREAM_NAMESPACE_INVALID`. Two declarations with one namespace refuse with `UPSTREAM_NAMESPACE_DUPLICATE`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.2` | `tests/upstreams/test_stdio_roots.py::test_missing_roots_refuse_and_empty_roots_pass_no_flag`: A stdio declaration with no `sandbox` refuses with `UPSTREAM_ROOTS_REQUIRED` and spawns nothing. A declaration with empty tuples builds a command line with no root flag. Two roots build two flag pairs. A relative root refuses with `UPSTREAM_ROOT_UNSAFE`. A side with a `None` flag and no roots builds a command line with no root flag, and a root on that side refuses with `UPSTREAM_DECL_INVALID`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.3` | `tests/upstreams/test_upstream_credentials.py::test_secrets_never_reach_logs_or_status_and_literals_refuse`: A fixture reference resolves into the request header only. The captured log, the status document and the exception text hold no secret value. A literal token in `env` refuses with `UPSTREAM_SECRET_LITERAL`. A plain `http` URL to a non-loopback host refuses with `UPSTREAM_EGRESS_REFUSED`. The child sees no parent variable outside `inherit_env`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.4` | `tests/upstreams/test_bridge_mode.py::test_token_file_is_private_and_removed_and_remote_address_refuses`: The token file has mode 0600 in a 0700 directory and is gone after stop. The token text is absent from the command line, the environment and the log. An address of a non-loopback host refuses with `UPSTREAM_BRIDGE_NOT_LOOPBACK`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.5` | `tests/upstreams/test_loader_wiring.py::test_namespaced_names_tags_and_collision_refusal`: Two fixture upstreams that both expose `save` yield `alpha_save` and `beta_save`. Each component carries the tag `ns:alpha` or `ns:beta` and the `scion/upstream` metadata. A local tool named `alpha_save` makes startup refuse with `UPSTREAM_TOOL_COLLISION`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.6` | `tests/upstreams/test_toggles_and_strategy.py::test_disabled_skips_and_warn_isolates_a_failing_upstream`: A disabled upstream spawns no process. With `warn`, one upstream that exits at start leaves the other upstream's tools callable and shows `unavailable` in status. With `raise`, the same failure fails the list. A bad overlay entry leaves the connector declarations serving. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.7` | `tests/upstreams/test_activation.py::test_activation_is_per_session_lazy_and_capped`: Session A activates `alpha` and lists `alpha_*`. Session B lists none of them. No process starts before the activation. The fifth activation in one session refuses with `UPSTREAM_ACTIVE_CAP`. An unknown name refuses with `UPSTREAM_NAMESPACE_UNKNOWN`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.8` | `tests/upstreams/test_pool_lifecycle.py::test_one_process_serves_many_sessions_and_restart_and_idle_reap`: Three sessions call one upstream and the fixture records one process id. A killed process restarts on the next call. Four kills in 60 seconds open the circuit. After `idle_ttl_s` with no call, the process stops. Under `principal` scope, two principals get two processes. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.9` | `tests/upstreams/test_upstream_health.py::test_inactive_is_not_failure_and_strategy_controls_readiness`: With no activation, readiness is 200 and every upstream shows `inactive`. After one upstream exits, `warn` keeps 200 and shows `unavailable`. `raise` answers 503. The status text holds no upstream error message. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.10` | `tests/upstreams/test_elicitation_passthrough.py::test_single_prompt_forwarded_and_decline_when_client_cannot_elicit`: A fixture upstream elicits once. An eliciting client sees exactly one prompt, and the answer reaches the upstream. A client without elicitation causes `decline`, and the upstream's refusal comes back unchanged with the `scion/elicitation` metadata. The local confirmation helper is never called for the proxied tool. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.11` | `tests/upstreams/test_drift.py::test_fingerprint_mismatch_reports_names_and_refuse_hides_namespace`: A fixture upstream changes one input schema. The status shows `drifted` with that tool name. With `on_drift: refuse`, the list is empty and a call refuses with `UPSTREAM_DRIFT_REFUSED`. A matching fingerprint stays `ready`. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.12` | `tests/upstreams/test_certify_upstreams.py::test_certify_excludes_proxied_tools_from_pins`: A fixture connector with two upstreams certifies with pins for local tools only. The report names both upstreams with a fingerprint. No upstream process starts. |
| Planned | `SCION-CONNECTOR-CONTROL-R914.13` | `tests/upstreams/test_upstream_exchange.py::test_bound_upstream_rewrites_paths_stages_inputs_and_publishes`: A fixture upstream echoes its arguments. A relative `path` arrives as an absolute path in the run output directory. An absolute path arrives unchanged. An `exchange://` value arrives as a staged input path. The stdio command holds both exchange roots. An unbound upstream receives its arguments unchanged. |
| Planned | `SCION-CONNECTOR-CONTROL-R915` | `tests/mcp/test_tool_paging.py::test_a_large_catalog_is_served_in_bounded_pages`: A fixture connector with 9,000 tools lists them all across pages; each page encodes under 1 MiB; the last page has no cursor; `resources/list` stays one page. |
| Planned | `SCION-CONNECTOR-CONTROL-R917` | `tests/test_connector_lifecycle.py::test_every_edge_and_refusal_of_the_lifecycle` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R917.1` | `tests/test_connector_lifecycle.py::test_each_legal_edge_moves_state` (L2). The parameter ids, one per edge, are `unconfigured-registry_loaded`, `pending-creds_ok`, `pending-creds_bad`, `warming-cycle_ok`, `warming-cycle_fail`, `warming-creds_bad`, `ready-cycle_ok`, `ready-cycle_fail`, `ready-creds_ok`, `ready-creds_bad`, `degraded-cycle_fail_below_threshold`, `degraded-cycle_fail_at_threshold`, `degraded-cycle_ok`, `degraded-creds_ok`, `degraded-creds_bad`, `backoff-cycle_fail`, `backoff-cycle_ok`, `backoff-creds_ok`, `backoff-creds_bad`, `unconfigured-removed`, `pending-removed`, `warming-removed`, `ready-removed`, `degraded-removed`, `backoff-removed`. |
| Planned | `SCION-CONNECTOR-CONTROL-R917.2` | `tests/test_connector_lifecycle.py::test_every_illegal_pair_is_refused_with_the_typed_error` (L2), parametrized over every state and event pair outside the table, with the id `<state>-<event>`. A second case checks the refusal fields. It also checks that the state stays unchanged. |
| Planned | `SCION-CONNECTOR-CONTROL-R917.3` | `tests/test_connector_lifecycle_wiring.py::test_supervisor_events_drive_the_single_state_field` (L3), plus `tests/test_connector_lifecycle_wiring.py::test_creds_ok_clears_the_error_and_keeps_failures` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R917.4` | `tests/test_component_health_served.py::test_failing_connector_is_not_ready_and_one_vocabulary_is_served` (L3), plus `tests/test_component_health_served.py::test_warming_connector_is_not_ready` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R917.5` | `tests/test_connector_lifecycle_ontology.py::test_turtle_matches_the_table_and_extends_core` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R917.6` | `tests/upstreams/test_upstream_health.py::test_each_upstream_has_its_own_lifecycle_state` (L3), plus `tests/upstreams/test_upstream_health.py::test_first_tools_list_moves_warming_to_ready` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R917.7` | `tests/test_component_health_served.py::test_failing_every_cycle_walks_degraded_backoff_ready_stopped` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R918` | `tests/test_circuit_breaker.py::test_breaker_walks_closed_open_half_open_closed` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R918.1` | `tests/test_circuit_breaker.py::test_each_legal_edge_moves_state` (L2), one parameter id per edge: `closed-call_ok`, `closed-call_fail_below_threshold`, `closed-call_fail_at_threshold`, `open-cooldown_elapsed`, `halfopen-call_ok`, `halfopen-call_fail`. |
| Planned | `SCION-CONNECTOR-CONTROL-R918.2` | `tests/test_circuit_breaker.py::test_open_refuses_without_network_and_half_open_admits_one_probe` (L3), plus `tests/test_circuit_breaker.py::test_every_illegal_pair_is_refused_with_the_typed_error` (L2), parametrized with the ids `closed-cooldown_elapsed`, `open-call_ok`, `open-call_fail`, `halfopen-cooldown_elapsed`. |
| Planned | `SCION-CONNECTOR-CONTROL-R918.3` | `tests/test_circuit_breaker.py::test_open_breaker_makes_lifecycle_degraded` (L3), plus `tests/test_connector_lifecycle_ontology.py::test_breaker_classes_extend_core` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R006.1` | `tests/test_decide_consumers.py::test_ranked_choice_returns_the_engine_order_filtered_to_candidates`, `tests/test_decide_consumers.py::test_ranked_choice_answers_the_fallback_on_abstention_error_or_unknown_question` and `tests/test_decide_consumers.py::test_ranked_choice_sends_no_score_rank_or_threshold` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R930` | `tests/test_destructive_declaration.py::test_declaration_becomes_destructive_hint_and_confirm_argument` (L3) lists the served tools: the preserved action-routed tool carries `destructiveHint` true from its declaration and the `confirm` argument it declares itself; the SDK never splits or renames it. |
| Planned | `SCION-CONNECTOR-CONTROL-R930.1` | `tests/test_destructive_declaration.py::test_undeclared_action_runs_and_declared_action_needs_confirmation` (L3) proves zero effects without confirmation and one effect with `confirm=true`. |
| Planned | `SCION-CONNECTOR-CONTROL-R930.2` | `tests/test_destructive_declaration.py::test_operator_setting_allows_unattended_destructive_call` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R930.3` | `tests/test_destructive_declaration.py::test_declared_client_method_is_destructive_and_asks_first` (L3). |
| Landed | `SCION-CONNECTOR-CONTROL-R931` | `tests/test_fixture_mode.py::test_fixture_mode_serves_recorded_answers_and_refuses_unrecorded_offline` (L3) starts a fixture connector with `--fixture-mode`, lists tools, resources and prompts, calls a recorded tool and an unrecorded one with sockets blocked and no credentials, and checks the answer, `fixture_not_found` and `fixture_mode: true`; `tests/test_fixture_mode.py::test_fixture_mode_is_never_implicit` (L2) checks that a missing credential or a failed backend never selects it. |
| Planned | `SCION-CONNECTOR-CONTROL-R931.1` | `tests/test_fixture_mode.py::test_fixture_events_serve_in_order_and_a_bad_file_fails_the_start` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R932` | `tests/test_fixture_fleet.py::test_fleet_covers_every_role_capability_and_stream_of_the_manifest` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R932.1` | `tests/test_fixture_fleet.py::test_every_profile_serves_the_scion_sdk_release_evidence_and_the_gate_admits_it` and `::test_tampered_or_missing_evidence_is_refused_by_the_gate` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R075.8` | `tests/test_single_declaration.py::test_incident_mapping_is_served_and_refuses_bad_severity_or_wrong_class` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R933` | `tests/test_record_type_redaction.py::test_team_and_channel_display_names_are_not_personal` and `::test_a_person_display_name_is_still_redacted` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R934` | `tests/test_record_type_redaction.py::test_infrastructure_urls_are_not_personal_locations` and `::test_a_person_location_and_local_paths_are_still_redacted` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R935` | `tests/test_tool_context_served.py::test_a_dry_run_preview_of_a_destructive_tool_needs_no_approval` and `::test_an_approval_flagged_operation_previews_without_approval` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R936` | `tests/ontology/test_interchange_served.py::test_portable_kinship_converts_to_turtle_with_an_empty_loss_report` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R936.1` | `tests/ontology/test_interchange.py::test_portable_schema_is_frozen_and_each_codec_refusal_names_its_code` (L2). |
| Planned | `SCION-CONNECTOR-CONTROL-R936.7` | `tests/ontology/test_interchange_served.py::test_portable_kinship_converts_to_turtle_with_an_empty_loss_report` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R937` | `tests/inference_kv/test_session_served.py::test_attention_report_applies_the_plan_and_a_transport_failure_keeps_the_promoted_set` (L3). |
| Planned | `SCION-CONNECTOR-CONTROL-R901.7` | `tests/test_signing.py::test_rotation_window_accepts_a_retiring_key_and_refuses_outside_it` (L2): An envelope signed under the configured seed carries its key identifier and epoch. A table holding the retiring key and the new key verifies both envelopes. After the retiring key leaves the table, its envelope refuses. A non-positive epoch refuses at signing with `SIGNING_KEY_EPOCH_INVALID`. |
| Planned | `SCION-CONNECTOR-CONTROL-R901.8` | `tests/test_signing.py::test_transition_window_verifies_either_scheme_from_the_epoch_table` (L2): A table entry with scheme `ed25519` verifies the classical signature; an entry with `ml_dsa_65` verifies the FIPS 204-class second signature over the same canonical JSON. An unknown scheme refuses with `SIGNING_PQ_SCHEME_UNKNOWN`; a missing primitive refuses with `SIGNING_PQ_UNAVAILABLE`. |
| Planned | `SCION-CONNECTOR-CONTROL-R938` | `tests/test_skill_graph_pack_capture.py::test_a_graph_pack_carries_skill_skill_file_and_ontology_entries` (L2): A connector with one graph folder yields one `skill` entry, one `skill_file` entry per `index.json`, `sources.json` and `reference/` resource named `<graph>/<path>` with the `skill-file` URI scheme, and an `ontology` entry when the package carries one; a skill without `skill_type: graph` keeps the one-entry capture. |

## Row test entries

- `SCION-CONNECTOR-CONTROL-R028.4.1`: Run `tests/test_kerberos_auth.py` against a stub Negotiate server and a fake GSSAPI layer; no test contacts a live KDC. The handshake test observes the step-token request and the verified server token. The refusal tests observe the three named codes and the bounded challenge rounds. The keytab test observes reference resolution and the temporary keytab lifecycle. The declaration test observes one governed client built from the one-line declaration.
- `SCION-CONNECTOR-CONTROL-R939`: `tests/ontology/test_core_catalog.py` binds four tests: the shipped catalog matches the pyproject medulla floor and holds the stable parents; `classes_by_namespace` partitions every declared class; the generator derives a catalog from a fixture medulla tree and refuses a core ontology that does not parse; the generator CLI writes a catalog from a fixture checkout and its `--check` mode confirms it.

- `SCION-CONNECTOR-CONTROL-R940`: `tests/test_condensed_surface.py` binds the condensed standard end to end: the loaders (OpenAPI 3, Swagger 2, route tables, GraphQL) produce one operation model; the grouping names collection and item paths as one resource, nested chains as `parent_child`, write leaves after an item parameter as actions with the method implied, and the method enum as exactly the resource's methods; the input schema is a discriminated union of the operations' own parameter schemas; the annotations follow the method set; the same input gives a byte-identical tool set; every operation is reachable through exactly one (tool, method[, action]) and the census counts both layers; a duplicate or uncovered operation refuses with `SURFACE_REACHABILITY`; a condensed tool calls only the layer-1 method, a write asks confirmation whatever the annotation says, and hand-written tools are preserved whole.
- `SCION-CONNECTOR-CONTROL-R940.1`: `tests/test_condensed_surface.py::test_a_method_without_a_path_refuses_registration` refuses a client operation whose path is unknown with `CONNECTOR_OPERATION_PATH_MISSING` naming the method.
- `SCION-CONNECTOR-CONTROL-R940.3`: `tests/test_condensed_surface.py::test_the_census_counts_both_layers` reads the census the served server carries and asserts the layer-1 operation count, the layer-2 tool count and the reachability map; `::test_a_second_registration_merges_the_census` serves two client classes and asserts the served census merges both registrations.
- `SCION-CONNECTOR-CONTROL-R940.4`: `tests/test_certify_tool_diff.py::test_the_release_diff_reports_kept_added_and_removed_tools` reports kept, added and removed tool names between two releases and refuses duplicate names.
- `SCION-CONNECTOR-CONTROL-R940.6`: `tests/test_tool_surface.py::test_the_retired_verbose_fields_are_gone` asserts the `Connector` declaration and `register_tool_surface` hold no verbose field and the per-operation and splitter modules are gone; `tests/test_env_drift.py::test_no_mcp_tool_mode_reads` scans the source for `MCP_TOOL_MODE`.

## Failure modes

| Row | Invalid input | Missing dependency | Concurrency or race | Partial failure | Retry and idempotency | Timeout or limit | Authz boundary | Upgrade, migration, rollback |
|---|---|---|---|---|---|---|---|---|
| `SCION-CONNECTOR-CONTROL-R028.4.1` | `SCION-CONNECTOR-CONTROL-R028.4.1` | `SCION-CONNECTOR-CONTROL-R028.4.1` | n/a: each request owns its security context; acquired credentials are read-only afterwards | `SCION-CONNECTOR-CONTROL-R028.4.1` | `SCION-CONNECTOR-CONTROL-R028.4.1` | n/a: the governed client owns request timeouts; the handshake adds no timer | n/a: the helper authenticates the connector; it grants no resource entitlement | n/a: the extra installs apart; no stored state migrates |
| `SCION-CONNECTOR-CONTROL-R940.1` | n/a: a document without paths, a route row without a method or path, and a GraphQL entry without a name are refused at load | n/a: the loaders read one document or route table and never fetch a second source | n/a: grouping is a pure function over one operation list | n/a: one loader run produces the whole operation list or refuses | n/a: loading the same document twice gives the same operations | n/a: the loaders bound no runtime; they parse the shipped document | n/a: the model carries parameter names and types only, never credential values | n/a: no stored state migrates; the manifest grows a `path` field per entry |
| `SCION-CONNECTOR-CONTROL-R940.2` | n/a: an unknown HTTP method refuses at load; a path whose first literal is shared by every path is never stripped | n/a | n/a: grouping is single-process and deterministic | n/a: the tool set is written whole or not at all | n/a: the same input spec gives byte-identical tools, so a regeneration is a no-op | n/a: the schema carries no clock, random seed or environment read | n/a | n/a: a rename is reported as a tool-name diff (R940.4), never a refusal |
| `SCION-CONNECTOR-CONTROL-R940.3` | n/a: a duplicate (tool, method, action) key refuses with `SURFACE_REACHABILITY` | n/a | n/a | n/a: the census reports the whole surface or refuses | n/a: re-registration recomputes the same census | n/a | n/a | n/a |
| `SCION-CONNECTOR-CONTROL-R939` | n/a: the generator refuses a checkout without the pinned tag, a pyproject without a medulla floor, and a core ontology that does not parse | n/a: the loader reads one generated document and names the regeneration command when it is missing or malformed | n/a: generation is a single process over one checkout; the loader caches one immutable document | n/a: the generator writes one document or nothing; `--check` writes nothing | n/a: regenerating the same revision produces the same bytes, so a repeated generation is a no-op | n/a: generation reads the pinned tag's files and the engine parses them with a bounded Turtle reader | n/a: the data is public catalog vocabulary; it carries no credential and grants nothing | n/a: when the medulla pin moves, the maintainer regenerates the document; consumers read the shipped version stamp |
