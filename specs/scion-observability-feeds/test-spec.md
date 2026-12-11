# Test specification: operational feeds

| ID | Fixture | Required assertion |
|---|---|---|
| OF-01 | One RUM action/error/session event | Stable identity, time basis, privacy label and payload digest. No raw token or unapproved personal data. |
| OF-02 | One audit principal/action/target event | Outcome and audit-chain reference retained; scope mismatch refuses. |
| OF-03 | One CI job with retries and deployment artifact | Run/attempt/revision/artifact identity retained. Status transition ordered, retry not conflated with first attempt. |
| OF-04 | Duplicate ID, changed digest, out-of-order page | Identical duplicate idempotent; changed digest conflict; ordering does not skip durable events. |
| OF-05 | 429, expired retention window, breaking schema | Typed lag/expiry/quarantine; no checkpoint advance or fabricated complete page. |
| OF-06 | Restart after accepted page with contributor-owned graph | Exactly-once logical replay and redacted receipt bound to tenant/source/stream/checkpoint. |

OF-01–05 run offline through focused pytest and the repository's Ruff, mypy, CCCC, KISS, Dupehound and wiring hooks. OF-06 is opt-in acceptance and records **NOT RUN** when no environment is provisioned.

## Rejected page identity isolation (R001.1)

Return a valid event followed by a malformed one. Retry the valid event on the
same adapter and assert it is emitted. This is not a durable-ingestion proof.

## Event identity receipt boundary (R001.2)

Make the sink fail before acceptance. Retry the page and assert no record is
lost. Accept the receipt and verify cross-page duplicates remain idempotent.

## Durable event receipt proof (R001.3)

Run OF-06 against an isolated graph. One worker commits and exits. A new worker
replays the page. Verify the receipt and one graph record. The graph fixture
uses synthetic credentials. It skips when the optional server binary is absent.

## Event adapter registration (R001.4)

Run the sync command against a registered, certified connector. Observe the
event adapter and its feed kind through the served MCP call and sink receipt.
`tests/test_event_runner.py::test_declared_event_feed_reaches_served_worker`
also verifies that a policy denying the entry point prevents the tool call.

## Event adapter entry points (R001.5)

Discover the three feed-kind bindings. Deny activation without their exact
identity, then load and construct each binding under the SDK reference policy.
This is not a runner or durable receipt proof.

## Exact last-page replay (R001.6)

Accept a page, construct a fresh adapter, replay the identical page, then supply another event with the same timestamp. Verify the second page is accepted and the checkpoint advances. When the optional graph server binary is available, verify receipt status and exactly one graph record per event. The graph fixture uses a fresh adapter, not an operating-system process restart.

## Bounded identity index (R001.8)

Fill the entry and byte limits. Verify duplicates, conflicts and UTF-8 sizes.
An over-limit page must fail before sink submission or checkpoint advance.
A stale staged page must not overwrite an accepted identity.

## Optional event tenant binding (R001.7)

Supply an expected tenant. Submit another tenant with an existing event ID.
Require refusal before deduplication. Verify that no sink checkpoint advances.

## Row proof index

Rows that carry no pytest spec marker are proven by the test named in their own requirements row.

| Row | Proof |
|---|---|
| `SCION-OBSERVABILITY-FEEDS-R002` | `tests/test_host_profile_feed.py::test_host_profile_feed_ingests_observations` |

## Failure modes

| Row | Invalid input | Missing dependency | Concurrency or race | Partial failure | Retry and idempotency | Timeout or limit | Authz boundary | Upgrade, migration, rollback |
|---|---|---|---|---|---|---|---|---|
| `SCION-OBSERVABILITY-FEEDS-R001.1` | SCION-OBSERVABILITY-FEEDS-R001.1 (an event missing its envelope or feed-kind payload fields raises MalformedSourceDataError, and the same event id with a different digest raises EventIdentityConflictError, both while the page is still staged). | SCION-OBSERVABILITY-FEEDS-R001.1 (extract refuses with SourceContractError until discover has verified the tool and the checkpoint belongs to this stream, so a missing tool never stages anything). | SCION-OBSERVABILITY-FEEDS-R001.1 (_EventPageIdentity.begin raises SourceContractError "already has an unfinished page" while a page is staged, so a second extract cannot overlap the first). | SCION-OBSERVABILITY-FEEDS-R001.1 (extract works on a forked candidate tracker that end() clears in a finally block, so a page that fails halfway adds no identity to the accepted tracker). | SCION-OBSERVABILITY-FEEDS-R001.1 (a retry of the same valid events emits them all, because nothing was merged). | n/a: the adapter sets no timeout, and the runner and session own the call limit. | n/a: this row validates the envelope and grants no access; the tenant binding is R001.7. | n/a: the identity index is in memory only, so a restart starts empty and nothing is migrated. |
| `SCION-OBSERVABILITY-FEEDS-R001.2` | SCION-OBSERVABILITY-FEEDS-R001.2 (finish_page with a page that is not the staged one raises SourceContractError "page completion does not match"). | n/a: finish_page needs only the staged page and tracker held in memory. | SCION-OBSERVABILITY-FEEDS-R001.2 (begin refuses while a page is unfinished, so only one page is staged at a time). | SCION-OBSERVABILITY-FEEDS-R001.2 (accepted=False discards the staged identities and the accepted index is unchanged, so a failed or uncertain submission loses no record on retry). | SCION-OBSERVABILITY-FEEDS-R001.2 (a retry after a rejected page re-emits every record, and a page finished twice is refused as not matching). | n/a: the adapter sets no timeout. | n/a: it holds no credential or scope and grants no access. | n/a: the staged state lives in memory only. |
| `SCION-OBSERVABILITY-FEEDS-R001.3` | SCION-OBSERVABILITY-FEEDS-R001.6 (a page whose digest differs from the stored checkpoint digest is not suppressed and is emitted). | SCION-OBSERVABILITY-FEEDS-R001.3 (the acceptance test skips when the optional running graph server is absent). | SCION-OBSERVABILITY-FEEDS-R001.3 (one worker commits and exits, then a fresh worker replays the page against the same checkpoint). | SCION-OBSERVABILITY-FEEDS-R001.2 (a page the sink rejects is not accepted and its identities are not merged). | SCION-OBSERVABILITY-FEEDS-R001.3 (the replay creates one durable record per event, not two). | n/a: the acceptance test uses the graph server defaults and sets no limit. | n/a: the fixture uses synthetic credentials and the sink owns authorization. | n/a: the checkpoint format is unchanged and the fixture starts from a fresh store. |
| `SCION-OBSERVABILITY-FEEDS-R001.4` | SCION-OBSERVABILITY-FEEDS-R001.5 (a feed kind with no entry point in the source-adapter group raises LookupError). | SCION-OBSERVABILITY-FEEDS-R001.4 (a distribution whose entry point metadata is missing or whose activation policy denies the identity stops the run before any tool call). | n/a: one sync run builds one adapter and holds no shared state. | SCION-OBSERVABILITY-FEEDS-R001.4 (a failed activation stops the run before the first page, so nothing is staged or submitted). | n/a: a rerun builds the adapter again from the same declaration and the checkpoint decides where it resumes. | n/a: the runner owns the call limit. | SCION-OBSERVABILITY-FEEDS-R001.5 (ExtensionActivationError when the activation policy denies the exact extension identity). | SCION-OBSERVABILITY-FEEDS-R001.4 (the declared feed kind is read from the connector declaration, so a connector without one is not wired). |
| `SCION-OBSERVABILITY-FEEDS-R001.5` | SCION-OBSERVABILITY-FEEDS-R001.5 (LookupError for a name the group does not declare; the three bindings are functools.partial builds of EventFeedSourceAdapter with a fixed feed kind). | SCION-OBSERVABILITY-FEEDS-R001.5 (ExtensionDiscoveryError when the installed entry point metadata is missing). | n/a: discovery reads installed metadata once at load. | SCION-OBSERVABILITY-FEEDS-R001.5 (ExtensionDiscoveryError when the metadata changes between discovery and activation, so no half-loaded binding runs). | n/a: a repeat load of the same identity gives the same binding. | n/a: discovery is a local metadata read with no timeout. | SCION-OBSERVABILITY-FEEDS-R001.5 (ExtensionActivationError when no policy certifies the exact identity). | n/a: the entry points are static package metadata, and rollback removes the package. |
| `SCION-OBSERVABILITY-FEEDS-R001.6` | SCION-OBSERVABILITY-FEEDS-R001.6 (an empty page keeps the previous content hash, so it cannot overwrite the last accepted digest). | n/a: _page_digest needs only the checkpoint and the provider page already in memory. | SCION-OBSERVABILITY-FEEDS-R001.2 (extraction is serialized by the one-unfinished-page rule, so two pages never compute against one checkpoint at once). | SCION-OBSERVABILITY-FEEDS-R001.2 (an unaccepted page does not advance the checkpoint, so a failed submission leaves the old digest in place). | SCION-OBSERVABILITY-FEEDS-R001.6 (an exact replay with an unchanged checkpoint is suppressed, and a changed page at the same event time is emitted). | n/a: the digest is one hash over one provider page that the provider page size already bounds. | n/a: the digest binds the connector, stream, tool and mapping reference and carries no identity list or credential. | SCION-OBSERVABILITY-FEEDS-R001.6 (the digest prefix scion:event-feed-page:v1 versions the binding, so a changed encoding is a new version and an old stored hash simply fails to match and emits once). |
| `SCION-OBSERVABILITY-FEEDS-R001.8` | SCION-OBSERVABILITY-FEEDS-R001.8 (_require_limits raises ValueError for a limit that is not an int in 1 to 100000 entries and 1 byte to 16 MiB). | n/a: the tracker is a plain in-memory structure with no dependency. | SCION-OBSERVABILITY-FEEDS-R001.8 (merge refuses a candidate that belongs to another tracker or is stale, so it cannot overwrite an accepted identity). | SCION-OBSERVABILITY-FEEDS-R001.8 (FeedBackpressureError is raised while the page is staged, before sink submission, and the accepted state and checkpoint are unchanged). | SCION-OBSERVABILITY-FEEDS-R001.8 (a known duplicate or a conflict still resolves at the bound, because only a new identity needs capacity; there is no eviction, so a retry fails the same way until the host raises the limit). | SCION-OBSERVABILITY-FEEDS-R001.8 (the limits are 100000 entries and 16 MiB, counted over the staged page as well). | n/a: the tracker holds ids and digests only and grants no access. | n/a: the index is not persisted, so a restart resets it and no migration applies. |
| `SCION-OBSERVABILITY-FEEDS-R001.7` | SCION-OBSERVABILITY-FEEDS-R001.7 (_require_expected_tenant raises ValueError for a blank or non-string tenant at construction, and an event naming another tenant raises SourceContractError). | n/a: the tenant is a constructor argument and the comparison needs no service. | n/a: the check is a pure comparison per event on the staged page. | SCION-OBSERVABILITY-FEEDS-R001.7 (the refusal raises while the page is staged, so nothing is submitted and the sink checkpoint is unchanged). | SCION-OBSERVABILITY-FEEDS-R001.7 (the same page refuses again on retry). | n/a: the check is one string comparison per event. | SCION-OBSERVABILITY-FEEDS-R001.7 (the tenant check runs before identity classification, and a security-audit event whose scope differs from its tenant is refused too). | n/a: omitting the tenant keeps the earlier behavior, and the row warns that this gives no isolation. |
| `SCION-OBSERVABILITY-FEEDS-R002` | SCION-OBSERVABILITY-FEEDS-R002 (the conformance test runs the mcp_tool source adapter, not the event-feed adapter, so a record with no usable id and a page that is not a list raise MalformedSourceDataError and the sink checkpoint does not advance). | SCION-OBSERVABILITY-FEEDS-R002 (the conformance case uses an in-process fake session and an in-memory sink, so it needs no network or live medulla). | n/a: the test runs one served connector and one sink at a time. | SCION-OBSERVABILITY-FEEDS-R002 (a malformed page leaves accepted_checkpoint empty, so no half-ingested page is accepted). | SCION-OBSERVABILITY-FEEDS-R002 (run_sink_suite replays the batch and checks that the replay is idempotent and that a stale checkpoint is refused). | n/a: the page is bounded by the provider page size of the preset. | n/a: the medulla owner enforces authorization on SourceIngest, and the test uses an in-memory sink with none. | n/a: the vocabulary placement:HostProfile and its version belong to medulla. |

## Row test entries

Each row and the test that proves it, as its Verification cell states.

- `SCION-OBSERVABILITY-FEEDS-R001.1`: `tests/test_event_feeds.py::test_rejected_page_does_not_poison_event_identity`.
- `SCION-OBSERVABILITY-FEEDS-R001.2`: `tests/test_event_feeds.py::test_event_identity_waits_for_worker_acceptance`.
- `SCION-OBSERVABILITY-FEEDS-R001.3`: `tests/test_event_replay_checkpoint.py::test_restart_worker_process_against_real_graph`.
- `SCION-OBSERVABILITY-FEEDS-R001.4`: `tests/test_event_runner.py::test_declared_event_feed_reaches_served_worker`.
- `SCION-OBSERVABILITY-FEEDS-R001.5`: `tests/test_event_feed_registration.py::test_event_feed_entrypoints_require_certified_identity`.
- `SCION-OBSERVABILITY-FEEDS-R001.6`: `tests/test_event_replay_checkpoint.py::test_exact_page_replay_keeps_distinct_same_time_event`, `test_fresh_worker_replays_against_real_graph`.
- `SCION-OBSERVABILITY-FEEDS-R001.8`: `tests/test_event_feeds.py::test_event_identity_capacity_preserves_known_entries`, `test_identity_capacity_refuses_page_without_advancing_checkpoint`.
- `SCION-OBSERVABILITY-FEEDS-R001.7`: `tests/test_event_feeds.py::test_bound_tenant_refuses_before_duplicate_classification`, `test_bound_tenant_refusal_preserves_sink_checkpoint`.
