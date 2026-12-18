# SCION-CENTRALIZED-CAPABILITIES — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

This spec indexes every capability the SDK centralizes for connectors and states the rule that a connector ships no copy. The owner rows keep the contracts. The live callers are connector entry points that call the SDK server factory, runner and governed client. The reuse candidates are the modules named in each row. The spec adds the `RateLimiter`, the `next_url` pagination mode and the `vector` extras.

## Technical Context

- **Language/Version**: Python >=3.12 (environment 3.14)
- **Primary Dependencies**: httpx, pydantic, optional extras declared in pyproject.toml (`mcp`, `a2a`, `feeds`, `dataprep`, `db`, `mssql`, `graphql`, `market`, `stream`, `vector`, `vector-chroma`, `integrity`, `workspace`)
- **Storage**: N/A (the index is a table in plan.md)
- **Testing**: pytest with asyncio mode auto; the index test needs no network
- **Target Platform**: Linux, macOS and Windows runtimes of connectors
- **Project Type**: library
- **Performance Goals**: N/A
- **Constraints**: A connector depends on the SDK only; the base install carries no MCP runtime
- **Scale/Scope**: 41 capability rows and 40 index entries

## Constitution Check

- I One owner per concept: pass. Each row names one owning module.
- II Extend before you create: pass. Each `Shape:` sentence names the helper to reuse.
- XI Code stays small: pass. Changes stay inside the KISS limits in the Build contract.
- XXIV Complete rows: pass. Every active row holds a caller chain, a shape and a test reference.
- R-I The SDK owns connector contracts and transports: pass. Each capability lives once in the SDK.
- R-II The public API is tested and reachable: pass. `check-orphan-modules` and `check-public-api-tested` run on commit.
- R-III The engine graph contract is external: pass. The engine contract is read from the published package.

## Project Structure

Existing paths this spec indexes:

```text
scion_sdk/http/                 existing  governed client, egress, retry, pagination
scion_sdk/httpsupport/          existing  pagination iterators, rate limits, auth strategies
scion_sdk/mcp/                  existing  server factory, tool surface, GraphQL helpers
scion_sdk/a2a/                  existing  agent cards, client, server app
scion_sdk/testing/              existing  conformance kit and plugin
scion_sdk/certify/              existing  connector-certify command
tests/test_centralized_capability_index.py  existing  index test
tests/test_a2a_protocol.py      existing  gains the R017.1 and R017.2 tests
tests/test_conformance_plugin.py existing gains the R006.2 test
scion_sdk/storage/              new       backend protocol, five backends, store registry (R042)
scion_sdk/exchange/             new       settings, staging, inputs, publication, links, lineage (R043)
scion_sdk/mcp/upstreams/exchange.py new      the served proxy wrapper (SCION-CONNECTOR-CONTROL-R914.13)
tests/storage/                  new       R042 tests
tests/exchange/                 new       R043 tests and the served proof
```

## Phase 0: Research

The index rows hold no unknowns. The storage and exchange rows (R042, R043) held four unknowns. [research.md](research.md) records each decision:

1. Where the backends live, and how connectors that serve the same stores move.
2. How a pooled child process receives a per-call working directory.
3. Which input forms the exchange accepts, and how it keeps egress safe.
4. How the exchange records lineage without a new engine type.

## Phase 1: Design

Governing spec: [spec.md](spec.md).

- **Owner:** This spec family; every row in the capability index below keeps the owner row named there, and rows owned by "this spec" add their capability here.
- **Cohesion:** One capability index and one rule for connectors: use the SDK-provided capability instead of building their own; each row carries its owner, module and conformance evidence.
- **Dependency direction:** Connectors depend on `scion_sdk` (foundation below transport below serve); the SDK never imports connector code, and `config/instances.py` stays in the foundation layer by taking the client class by injection.
- **Interface depth:** Shallow: rows point at public modules (`BaseApiClient`, `ConnectorInstances`, `Storage`, `register_tool_surface`) with no private reach-through.
- **Special cases:** A deployment that sets no instance map is unchanged (one implicit instance); named instances gate the served call by per-instance entitlement; unknown instance names refuse with a typed error that lists names only; fasta2a 0.6.1 has no `tasks/list`, so the A2A gate serves it.
- **State:** Stateless per request beyond process settings read through `setting`; spec status is computed from git history and never tracked.
- **Environment:** Settings read from environment variables (for example `CRM_INSTANCES`, `CONNECTOR_CONFIG_FILE`); credentials only as `env://`/`openbao://` references resolved through the credentials resolver; XDG paths for the config document and runtime material.

### Existing system and reuse

The SDK already owns each capability below in an earlier row. This spec adds the `RateLimiter` class in `httpsupport/rate_limit.py`, the `next_url` pagination mode in `httpsupport/pagination.py`, and two extras, `vector` and `vector-chroma`. It indexes the capabilities and states the rule for connectors in one row each. Owner rows keep their contracts. Rows marked "this spec" had no earlier owner.

Search method: `grep -rn` over `specs/` for the module name and the capability term, then a read of each hit's row. The rows cited in the table are the result.

### Capability index

| Row | Capability | Owner row | Module or extra | Conformance |
|---|---|---|---|---|
| `SCION-CENTRALIZED-CAPABILITIES-R001` | Governed HTTP client and retry | `SCION-CONNECTOR-CONTROL-R780.3`, `SCION-CONNECTOR-CONTROL-R028` | `http/client.py`, `http/retry.py`, `http/transport.py` | pipelines `sdk-conformance` (`PIPE-GATES-R013`): direct `requests`, hand-built `httpx` clients, own retry loops. Warns; `--strict` blocks. |
| `SCION-CENTRALIZED-CAPABILITIES-R002` | Egress guard and pinned addresses | `SCION-CONNECTOR-CONTROL-R014.5`, `SCION-CONNECTOR-CONTROL-R014.16`, `SCION-CONNECTOR-CONTROL-R028.1`, `SCION-CONNECTOR-CONTROL-R033` | `http/egress.py`, `http/safe_post.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R003` | API client base and auth strategies | `SCION-CONNECTOR-CONTROL-R014.10`, `SCION-CONNECTOR-CONTROL-R028.3` | `httpsupport/api_client.py`, `httpsupport/auth.py`, `httpsupport/client_protocol.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R004` | Pagination helpers | `SCION-CENTRALIZED-CAPABILITIES-R004` | `http/pagination.py`, `httpsupport/pagination.py` (mode `next_url`) | Unit tests `tests/httpsupport/test_pagination_next_url.py`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R005` | Rate-limit telemetry and concurrency | `SCION-CENTRALIZED-CAPABILITIES-R005` | `httpsupport/rate_limit.py`, `mcp/concurrency.py` | Unit tests `tests/httpsupport/test_rate_limiter.py`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R006` | Error redaction and typed problems | `SCION-CONNECTOR-CONTROL-R780.2`, `SCION-CONNECTOR-CONTROL-R014.6`, `SCION-CONNECTOR-CONTROL-R014.12` | `exceptions.py`, `http/errors.py`, `http/problems.py`, `http/redaction.py`, `httpsupport/redaction.py`, `privacy_pii.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R007` | Payment challenge handling | `SCION-CONNECTOR-CONTROL-R049`, `SCION-FINANCE-SOURCES-R900` | `payments/` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R008` | TLS profiles | `SCION-CONNECTOR-CONTROL-R017`, `SCION-CONNECTOR-CONTROL-R780.4` | `tls/resolve.py`, `tls/profile.py`, `tls/context.py` | pipelines `sdk-conformance` (`PIPE-GATES-R013`): verification off, silenced warning, hand-built SSL context. Warns; `--strict` blocks. The SDK static scan in the owner row stays. |
| `SCION-CENTRALIZED-CAPABILITIES-R009` | Credential and secret-reference resolution | `SCION-CONNECTOR-CONTROL-R014.4`, `SCION-CONNECTOR-CONTROL-R035`, `SCION-CONNECTOR-CONTROL-R900` | `credentials/references.py`, `credentials/resolver.py`, `credentials/openbao.py`, `credentials/provider.py` | pipelines `sdk-conformance` (`PIPE-GATES-R013`): hand-parsed `env://` and `openbao://` references. Warns; `--strict` blocks. |
| `SCION-CENTRALIZED-CAPABILITIES-R010` | Selected-provider credential profile | `SCION-CONNECTOR-CONTROL-R014.19`, `SCION-CONNECTOR-CONTROL-R027` | `auth/provider_profile.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R011` | Token providers and source credentials | `SCION-CONNECTOR-CONTROL-R031`, `SCION-CONNECTOR-CONTROL-R900`, `SCION-CONNECTOR-CONTROL-R014.9` | `auth/tokens.py`, `auth/client_credentials.py`, `auth/static.py`, `auth/source_credentials.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R012` | OIDC delegation and actor identity | `SCION-CONNECTOR-CONTROL-R014.8`, `SCION-CONNECTOR-CONTROL-R902`, `SCION-CONNECTOR-CONTROL-R780.1` | `auth/delegation.py`, `auth/oidc.py`, `identity/`, `mcp/auth/` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R013` | Browser OAuth with PKCE | `SCION-CONNECTOR-CONTROL-R014.11`, `SCION-CONNECTOR-CONTROL-R046` | `auth/browser.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R014` | MCP server factory and served security | `SCION-CONNECTOR-CONTROL-R014.17`, `SCION-CONNECTOR-CONTROL-R014.18` | `mcp/server.py`, `mcp/served_security.py`, `mcp/middleware.py`, extra `mcp` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R015` | Tool surface and tool context | `SCION-CONNECTOR-CONTROL-R020`, `SCION-CONNECTOR-CONTROL-R026`, `SCION-CONNECTOR-CONTROL-R032`, `SCION-CONNECTOR-CONTROL-R050` | `mcp/tool_surface.py`, `mcp/method_tools.py`, `mcp/context.py`, `mcp/action_dispatch.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R016` | GraphQL | `SCION-CONNECTOR-CONTROL-R014.12`, `SCION-CONNECTOR-CONTROL-R030`, `SCION-CONNECTOR-CONTROL-R043`, `SCION-SOURCE-INGEST-R901` | `mcp/graphql.py`, `source_connectors/connectors/graphql_document.py`, extra `graphql` | pipelines `sdk-conformance` (`PIPE-GATES-R013`): own GraphQL client. Pipelines `connector-graphql` (`PIPE-GATES-R012`): the extra declaration. Both warn; `--strict` blocks. |
| `SCION-CENTRALIZED-CAPABILITIES-R017` | A2A protocol | `SCION-CONNECTOR-CONTROL-R014.21`, `SCION-CONNECTOR-CONTROL-R041` | `a2a/models.py`, `a2a/client.py`, `a2a/app.py`, extra `a2a` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R018` | Engine client adapter and compute | `SCION-CONNECTOR-CONTROL-R014.23`, `SCION-CONNECTOR-CONTROL-R014.24`, `SCION-CONNECTOR-CONTROL-R005` | `sinks/medulla.py`, `compute/engine.py`, `decide/` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R019` | Ingest bindings and source adapters | `SCION-SOURCE-INGEST-R001`, `SCION-SOURCE-INGEST-R005`, `SCION-SOURCE-INGEST-R017` | `ingest/`, `adapters/`, `runner/syncing.py`, `ports/source_adapter.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R020` | Database sources | `SCION-SOURCE-INGEST-R900`, `SCION-SOURCE-INGEST-R004`, `SCION-CONNECTOR-CONTROL-R901` | `source_connectors/universal.py`, `identifiers.py`, extras `db`, `mssql` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R021` | Feed and document sources | `SCION-SOURCE-INGEST-R800`, `SCION-SOURCE-INGEST-R005` | `source_connectors/connectors/rss.py`, `arxiv.py`, `web.py`, `rest.py`, extra `feeds` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R022` | Message streams | `SCION-CONNECTOR-CONTROL-R782`, `SCION-FINANCE-SOURCES-R900.1` | `streaming/`, `adapters/event_feed.py`, extra `stream` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R023` | Market data | `SCION-FINANCE-SOURCES-R001`, `SCION-FINANCE-SOURCES-R900` | `finance/market_data.py`, `finance/`, extra `market` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R024` | Data preparation | `SCION-SOURCE-INGEST-R803` | `data_prep/`, extra `dataprep` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R025` | Embedding client | `SCION-CONNECTOR-CONTROL-R014.22` | `embeddings/`, extras `vector`, `vector-chroma` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R026` | Vendor extractors | `SCION-SOURCE-INGEST-R006` | `vendor_extractors/` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R027` | Ontology and content packs | `SCION-CONNECTOR-CONTROL-R067`, `SCION-CONNECTOR-CONTROL-R021`, `SCION-CONNECTOR-CONTROL-R022`, `SCION-CONNECTOR-CONTROL-R019` | `ontology/`, `artifacts/pack.py`, `artifacts/ontology_imports.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R028` | Connector manifest and integrity | `SCION-CONNECTOR-CONTROL-R015`, `SCION-CONNECTOR-CONTROL-R015.1`, `SCION-CONNECTOR-CONTROL-R650`, `SCION-CONNECTOR-CONTROL-R045.11` | `manifest/`, extra `integrity` | SDK duplicate-definition scan in the owner row (`testing/duplicate_symbol_scan.py`). No pipelines gate runs it. |
| `SCION-CENTRALIZED-CAPABILITIES-R029` | Certification and fingerprints | `SCION-CONNECTOR-CONTROL-R003`, `SCION-CONNECTOR-CONTROL-R007`, `SCION-CONNECTOR-CONTROL-R015`, `SCION-CONNECTOR-CONTROL-R045.11` | `certify/`, script `connector-certify` | `connector-certify` check run by the connector. Pipelines gate runs none. |
| `SCION-CENTRALIZED-CAPABILITIES-R030` | Connector identity | `SCION-CONNECTOR-CONTROL-R071` | `connector_identity/` | Owner-row check `ConnectorIdentityError`. Pipelines name gate named in the owner row. |
| `SCION-CENTRALIZED-CAPABILITIES-R031` | Governed write-back | `SCION-GOVERNED-WRITEBACK-R002`, `SCION-GOVERNED-WRITEBACK-R003` | `writeback/`, `writeback_sinks/` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R032` | Runner and CLI bootstrap | `SCION-CONNECTOR-CONTROL-R014.14`, `SCION-SOURCE-INGEST-R805` | `runner/`, `mcp/env_drift.py`, script `connector-sync` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R033` | Health and observability | `SCION-CONNECTOR-CONTROL-R065`, `SCION-CONNECTOR-CONTROL-R050` | `runner/health_state.py`, `runner/health_server.py`, `runner/logs.py`, `progress.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R034` | Configuration, paths, and locks | `SCION-CONNECTOR-CONTROL-R016`, `SCION-CONNECTOR-CONTROL-R029`, `SCION-CONNECTOR-CONTROL-R014.7`, `SCION-CONNECTOR-CONTROL-R014.2`, `SCION-CONNECTOR-CONTROL-R034`, `SCION-CONNECTOR-CONTROL-R780.5` | `config/`, `utilities.py`, `paths/`, `file_lock/`, `library_state.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R035` | Privacy, entitlements, and external access | `SCION-CONNECTOR-CONTROL-R014.6`, `SCION-CONNECTOR-CONTROL-R014.13`, `SCION-CONNECTOR-CONTROL-R014.15`, `SCION-CONNECTOR-CONTROL-R025`, `SCION-CONNECTOR-CONTROL-R036` | `privacy*.py`, `entitlements.py`, `contracts.py`, `access_contract.py` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R036` | Repository transport and planned source client | `SCION-SCM-R001`, `SCION-REPOSITORY-TRANSPORT-R001` | `repository/` (source client pending) | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R037` | Plugin entry-point groups | `SCION-CONNECTOR-CONTROL-R014.20` | `pyproject.toml` entry-point groups | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R038` | Connector test kit | `SCION-CONNECTOR-CONTROL-R004`, `SCION-CONNECTOR-CONTROL-R014.1` | `testing/` | SDK import scan `scan_many_packages`. No pipelines gate runs it. |
| `SCION-CENTRALIZED-CAPABILITIES-R039` | Domain record models | `SCION-SOURCE-INGEST-R009`, `SCION-SOURCE-INGEST-R804`, this spec | `taxonomy/`, `earth_observations/`, `voice_supply_chain/` | unchecked |
| `SCION-CENTRALIZED-CAPABILITIES-R040` | Optional dependencies come from SDK extras | `SCION-CENTRALIZED-CAPABILITIES-R040` | `pyproject.toml` `[project.optional-dependencies]` | pipelines `sdk-conformance` (`PIPE-GATES-R013`): a direct pin of a package an SDK extra carries. Warns; `--strict` blocks. SDK test `test_every_extra_has_a_row`. |
| `SCION-CENTRALIZED-CAPABILITIES-R042` | Object store and file-share backends | `SCION-CENTRALIZED-CAPABILITIES-R042` | `storage/base.py`, `storage/config.py`, `storage/factory.py`, `storage/s3.py`, `storage/gcs.py`, `storage/azure_blob.py`, `storage/filesystem.py`, `storage/webdav.py`, extras `storage-s3`, `storage-gcs`, `storage-azure` | Unit tests `tests/storage/`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R043` | Artifact exchange for tools that produce files | `SCION-CENTRALIZED-CAPABILITIES-R043` | `exchange/config.py`, `exchange/staging.py`, `exchange/inputs.py`, `exchange/publish.py`, `exchange/results.py`, `exchange/lineage.py`, `exchange/run.py` | Unit and served tests `tests/exchange/`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R052` | SPARQL endpoint client | `SCION-CENTRALIZED-CAPABILITIES-R052` | `transports/sparql.py`, `transports/_rdf_http.py` | Unit and loopback tests `tests/test_sparql_client.py`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R054` | Entity reconciliation client | `SCION-CENTRALIZED-CAPABILITIES-R054` | `transports/reconciliation.py` | Unit and loopback tests `tests/test_reconciliation_client.py`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R055` | Linked Data resource client | `SCION-CENTRALIZED-CAPABILITIES-R055` | `transports/linked_data.py` | Unit and loopback tests `tests/test_linked_data_client.py`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R056` | Host service and log provider interface | `SCION-CENTRALIZED-CAPABILITIES-R056` | `transports/host_services.py` | Unit tests `tests/test_host_services.py`. No connector scan. |
| `SCION-CENTRALIZED-CAPABILITIES-R062` | Tensor inference endpoint client | `SCION-CENTRALIZED-CAPABILITIES-R062` | `transports/tensor.py` | Unit and loopback tests `tests/test_tensor_client.py`. No connector scan. |

### Architecture

A connector depends on the SDK only. The SDK modules sit between the connector and the engine, the secret store, and the network. A connector that ships its own copy of a capability splits the policy. The SDK then enforces its egress, redaction, and retry rules on only part of the fleet.

### Interfaces and data model

Each module's interface stays in its owner row. This spec adds three interfaces.

`PaginationIterator(fetch_page, endpoint, *, mode="next_url", next_path="next", base_url=None, items_path=..., max_pages=100, ...)` and its async twin `AsyncPaginationIterator` in `scion_sdk.httpsupport.pagination`. The mode reads the next URL at `next_path` in the body. It resolves the URL against the current request URL with `urljoin`. `base_url` makes a relative `endpoint` absolute, and the mode refuses a relative endpoint without it. The first request fixes the origin. A next URL with another scheme, host, or port raises `PaginationOriginError`, a subclass of `HttpProblemError` with the problem kind `cross-origin-next-url`. A URL that the sweep already fetched ends the sweep with `truncated` set.

`RateLimiter(min_interval_seconds, *, clock=time.monotonic, sleep=asyncio.sleep)` in `scion_sdk.httpsupport.rate_limit`, exported from `scion_sdk.httpsupport`. The coroutine `wait()` sleeps only as long as the minimum interval needs. Concurrent callers queue on one lock. The first call never waits. The class is also an async context manager. The property `min_interval_seconds` returns the clamped interval.

The `vector` extra carries the vector-store clients `qdrant-client`, `psycopg[binary,pool]`, and `pymongo`. The `vector-chroma` extra carries the embedded-index store client `chromadb` and its index adapter `llama-index-vector-stores-chroma`. The `psycopg` and `pymongo` floors equal the `db` floors. `test_vector_extras_share_db_floors` checks this.

### Storage backends and artifact exchange (R042, R043)

`scion_sdk.storage` holds the backend protocol, the value types, the error taxonomy, the store registry and five backends. The object-store connector carried the protocol and four backends; the SDK lifts them, and the connector then imports them. The WebDAV backend is new. It reaches file shares through the governed client.

`scion_sdk.exchange` sits on top. `read_exchange_settings` reads one JSON document of stores and sinks. `RunStaging` opens a private input directory and a private output directory per run. `resolve_input` stages an `exchange://` reference or an `https` URL. `publish_outputs` writes each output to every sink. `attach_artifacts` adds resource links and metadata to the tool result. `record_lineage` submits one change set through the existing ingest facade.

The served caller is the upstream proxy of `SCION-CONNECTOR-CONTROL-R914.13`. A connector that runs its own tools may call the same functions from a tool body.

The lineage record uses core engine classes that exist today: `MediaFile` with `contentSha256`, `Action`, and the relations `participatedIn`, `hasInput` and `derivedFrom`. The engine needs no new type.

New extras: `storage-s3` (`boto3`), `storage-gcs` (`google-cloud-storage`) and `storage-azure` (`azure-storage-blob`). The WebDAV backend needs only the base install.

### Live integration path

The connector entry point calls the server factory, the runner, and the governed client. Each owner row names its own call site. The index test in `test-spec.md` checks that each module path and owner row exists.

### Conformance state

The pipelines gate `sdk-conformance` (`PIPE-GATES-R013`) scans a connector for an SDK capability it reimplements. It checks rows R001, R008, R009, R016, and R040, and each finding cites its row. It warns by default and blocks under `--strict`. A connector turns strict on once it is migrated. The warn-mode findings across the fleet are the migration backlog. The SDK unit tests also check `R004`, `R005`, and `R040` inside the SDK. The other rows have no automated check. The SDK also ships three scans: `testing/fleet_migration.py`, `testing/duplicate_symbol_scan.py`, and the TLS scan in `SCION-CONNECTOR-CONTROL-R017`. Each connector or a test run must call them.

### Quality and release gates

Run `pipelines-hook spec-standard`, `pipelines-hook spec-status`, and `ste-staged` on the spec directory. The index test needs no network.

### Risks, alternatives, and decisions

Decision: one index spec with one row per capability, not one spec per capability. A second spec for an owned capability is a defect under the spec standard. Decision: the SDK declares the vector-store clients as two extras, `vector` and `vector-chroma`. The vector connector selects one store per deployment. The `qdrant-client`, `psycopg`, and `pymongo` clients are small, so they share the `vector` extra. The embedded-index store client and its index adapter pull a large native stack and the index framework. They install apart, as `mssql` installs apart from `db`. One extra per store adds names without benefit, because three of the four stores are small. The `vector` extra lists `psycopg` and `pymongo` with the `db` floors and does not depend on `db`. The `db` extra also pulls the MySQL and Oracle drivers, which a vector store does not need.

Decision: the next-URL mode extends the existing iterator, not a new helper. Its origin rule matches `next_link_cursor` in `http/pagination.py` and reuses the same origin key. Default ports compare equal to explicit ones.

Decision: the shared `RateLimiter` lives in `httpsupport/rate_limit.py`, next to the rate-limit telemetry. Two connectors carried identical copies. The SDK keeps their constructor argument and `wait()` coroutine, so their switch is an import change. The connectors' `build_async_client` wrappers stay in the connectors. Each one builds `create_async_http_client` options from the connector's own user agent and endpoint type.

Risk: the index drifts from the modules. The index test closes this risk once it lands.

### Amendment 2026-10-27: credential-bearing URLs

The first and followed URLs must have an HTTP(S) origin without userinfo.
Malformed origins and URLs with userinfo raise `PaginationOriginError` before
fetching. Explicit port zero remains distinct from the default port. The
problem detail is static and does not echo any URL.

### Amendment 2026-10-27: bind Link pagination

Link mode requires an absolute endpoint or `base_url`, so it can bind the
first origin before making a request. Resolve each next link against the
current URL. Apply the same origin, userinfo and loop guards as `next_url`.
# Amendment: token endpoint redirects

For SCION-CENTRALIZED-CAPABILITIES-R011, token requests must not follow redirects.
Reject a redirect response even when it contains a token. This prevents a
redirect target from receiving credentials or a delegated subject token.

### Linear Link parsing (R004.3)

Scan Link targets and next relations once in header order. Preserve the prior
first-match grammar. The existing origin guard still admits every followed URL.

### Partial-page cursor safety (R004.5)

When the item budget cuts a page, its provider cursor points past unseen
records. Return no cursor for that partial page. Keep `truncated` true. A cap
on a full page can return the provider cursor. Exact mid-page resume remains
open work.

### Continuation cycles (R004.8)

Cursor and since-ID walks retain fixed-size fingerprints of issued tokens.
The page budget bounds their count.
A repeated token stops the walk and marks it truncated. The cyclic token is
not a resume cursor. This guard does not deduplicate records already returned.
### Pagination consumer isolation (R004.7)

An iterator owns one mutable walk and budget. It refuses another active
consumer. Exhaustion, fetch failure or explicit close releases the claim.
A caller that stops early must close the active generator before reuse.
### Malformed page refusal (R004.6)

The declared records path must resolve to a list. A missing or non-list value
raises a typed error without echoing response data. A valid empty list remains
a page. A malformed page cannot advance the continuation.


### Governed response error boundary

R006.1 keeps upstream problem body fields out of governed public exceptions. The low-level parser remains available for callers that explicitly trust the upstream body.

R006.3 limits governed diagnostics to the origin. The public URL redactor remains available when a caller chooses its separate field-based policy.

R006.4 keeps GraphQL exception content out of public results and logs. Diagnostics retain the exception class and a correlation ID.

### North star

Every connector that connects through arbora onboards itself. Its ontology extends the core ontology. Its prompts become system-prompt candidates. Its skills, tools and resources appear as virtual graph entries in the engine. One engine, medulla, holds all facts. There is no second database and no sync. External stores are virtual-graph sources reached through connectors.

### Delivery phase

No new rows. The open rows serve P2, where one SDK ingest connector proves the loop.

Fleet migration: most connectors use the central SDK pattern and the rest migrate one by one. A connector counts as migrated when it passes the SDK conformance gate (`PIPE-GATES-R013`). One connector waits on an SDK capability gap. The gap is recorded here and closed before that connector moves. A connector must not roll to a new release until every consumer runs an SDK version that accepts its source declarations.

### Release 0.10.0 and the removed-path map (R046)

Pre-untangled design for these rows, one line per answer.

- Owner. This repository, the package root and the release workflow. Each consumer owns only its own import edits.
- Cohesion. The table, the absence test and the changelog change together, so they sit in one row family. The wheel build stays apart.
- Dependency direction. Consumers import public modules of a unit. No new import points upward; the table removes the private reaches.
- Interface depth. The public surface of each unit is its package `__init__` plus the modules named in the table's "New path" column.
- Special cases. None. Every removed name takes the same treatment: absent, with no alias.
- State. A release has no lifecycle here. The tag is the event, and CI on that commit gates publication.
- Environment. None. The post-publish check is a published gate command with no host data.

Sequence. `.1` first (it fixes the table), then `.2`, then tag `v0.10.0`, then `.3`. Consumers adopt in the order: erpnext-agent (it needs the write-back model path), the connectors in one train of small PRs, then arbora.

**The removed-path map.** The first table lists every import path that changes. The last six lines are functions and a command. The second table is the consumer census taken on each repository's default branch: the old names it imports now. A census line that is not in the first table is a bug in the table.

| Old path | New path |
|---|---|
| `scion_sdk.credentials.provider_profile` | `scion_sdk.auth.provider_profile` |
| `scion_sdk.credentials.source` | `scion_sdk.auth.source_credentials` |
| `scion_sdk.testing.successor_parity` | `scion_sdk.certify.successor_parity` |
| `scion_sdk._connector_decl` | `scion_sdk.connector._decl` |
| `scion_sdk._connector_serve` | `scion_sdk.connector._serve` |
| `scion_sdk._connector_metadata` | `scion_sdk.connector_identity._metadata` |
| `scion_sdk._contract_fields` | `scion_sdk.contract_fields` |
| `scion_sdk.data_prep._classification` | `scion_sdk.data_prep.classification` |
| `scion_sdk.ports.decide_runner` | `scion_sdk.decide.runner` |
| `scion_sdk._embedding_providers` | `scion_sdk.embeddings._providers` |
| `scion_sdk._extras` | `scion_sdk.extras` |
| `scion_sdk._lock_unavailable` | `scion_sdk.file_lock._unavailable` |
| `scion_sdk._file_lock_windows` | `scion_sdk.file_lock._windows` |
| `scion_sdk.http._bounded_provider` | `scion_sdk.http.bounded_provider` |
| `scion_sdk.http.support` | `scion_sdk.httpsupport.api_client` |
| `scion_sdk.http.support_mixins` | `scion_sdk.httpsupport.api_client_mixins` |
| `scion_sdk.http.support_rate` | `scion_sdk.httpsupport.api_client_rate` |
| `scion_sdk.runner.backoff` | `scion_sdk.ingest.backoff` |
| `scion_sdk.ingest._stream_checkpoint` | `scion_sdk.ingest.stream_checkpoint` |
| `scion_sdk.certify.fingerprints` | `scion_sdk.manifest.fingerprints` |
| `scion_sdk.ingest.for_each` | `scion_sdk.manifest.for_each` |
| `scion_sdk.artifacts.resource_derivation` | `scion_sdk.manifest.resource_derivation` |
| `scion_sdk.artifacts.resource_descriptor` | `scion_sdk.manifest.resource_descriptor` |
| `scion_sdk.artifacts.resource_descriptor_model` | `scion_sdk.manifest.resource_descriptor_model` |
| `scion_sdk.ingest.sources` | `scion_sdk.manifest.sources` |
| `scion_sdk._platform_paths` | `scion_sdk.paths._platform` |
| `scion_sdk._payment_guard` | `scion_sdk.payments._guard` |
| `scion_sdk._payment_models` | `scion_sdk.payments._models` |
| `scion_sdk.writeback.models` | `scion_sdk.ports.writeback_models` |
| `scion_sdk._privacy_urls` | `scion_sdk.privacy._urls` |
| `scion_sdk.ports.connector_registry` | `scion_sdk.runner.connector_registry` |
| `scion_sdk._stream_bus` | `scion_sdk.streaming._bus` |
| `scion_sdk._stream_types` | `scion_sdk.streaming._types` |
| `scion_sdk._stream_websocket` | `scion_sdk.streaming._websocket` |
| `scion_sdk._surface_agents` | `scion_sdk.surface_contracts._agents` |
| `scion_sdk._surface_complete` | `scion_sdk.testing.surface_draft` |
| `scion_sdk._turtle` | `scion_sdk.turtle_reader` |
| `scion_sdk._utc_records` | `scion_sdk.utc_records` |
| `scion_sdk._version` | `scion_sdk.version` |
| `create_http_client` | `build_http_client(options)` |
| `create_async_http_client` | `build_http_client(options, async_=True)` |
| `configure_oauth_proxy` | `configure_proxy(inputs, flow)` |
| `configure_oidc_proxy` | `configure_proxy(inputs, flow)` |
| `connector_tool / triage_event (decide)` | `bounded_choice(question_id, ...)` |
| `scion_sdk._surface_complete CLI` | `python -m scion_sdk.testing.surface_draft complete <package>` |

| Repository | Old names it imports | Files |
|---|---|---|
| `adguard-home-agent` | `scion_sdk.http.support` | 3 |
| `ansible-tower-mcp` | `create_http_client` | 4 |
| `archivebox-api` | `create_http_client` | 7 |
| `aris-mcp` | `create_http_client` | 1 |
| `arr-mcp` | `create_http_client` | 1 |
| `audiobookshelf-mcp` | `scion_sdk.credentials.provider_profile` | 1 |
| `bellwether-mcp` | `create_async_http_client` | 1 |
| `caddy-mcp` | `create_http_client`, `scion_sdk._connector_serve` | 4 |
| `container-manager-mcp` | `create_http_client` | 1 |
| `craft-suite-api` | `create_async_http_client`, `create_http_client` | 1 |
| `egeria-mcp` | `create_http_client` | 1 |
| `erpnext-agent` | `create_async_http_client`, `scion_sdk._connector_serve`, `scion_sdk.writeback.models` | 5 |
| `firefly-iii-mcp` | `create_http_client`, `scion_sdk.http.client.create_http_client` | 3 |
| `freshrss-agent` | `create_http_client` | 2 |
| `immich-api` | `create_http_client` | 5 |
| `keycloak-agent` | `create_http_client` | 1 |
| `mattermost-mcp` | `create_http_client` | 2 |
| `microsoft-agent` | `create_async_http_client`, `create_http_client` | 6 |
| `objectstore-mcp` | `scion_sdk._connector_serve` | 1 |
| `openbao-mcp` | `create_http_client` | 2 |
| `paperless-ngx-mcp` | `create_http_client` | 2 |
| `portainer-agent` | `scion_sdk.http.support` | 1 |
| `scholarx` | `create_async_http_client` | 2 |
| `technitium-dns-mcp` | `scion_sdk._connector_serve` | 1 |
| `tunnel-manager` | `scion_sdk._connector_serve` | 1 |
| `vaultwarden-mcp` | `create_http_client` | 2 |
| `webarchiver` | `create_async_http_client`, `scion_sdk._turtle` | 2 |
| `world-reference-mcp` | `create_async_http_client` | 1 |
| `arbora` | `create_async_http_client`, `create_http_client` | 13 |

### Amendment 2026-11-20: medulla 3.3.x client contracts (R051)

The engine client floor rises to `medulla>=3.3.5`. `SourceIngestionReceipt` now requires `classes`, `governance`, `report` and `stream_object_id`, so the in-memory conformance sink fills them from the batch it commits or replays. The engine also stores the source record identity and mapping reference of a graph node under ontology-IRI keys, so the liquidity record reader uses those keys. The release pin, the lock and the pinned import graph name the 3.3.5 wheel. A digest struct that the 3.3.5 client refuses for the undeclared field `column_profiles` is an engine client defect fixed in 3.3.5. The SDK does not work around it.

- Owner: this repository. `scion_sdk/testing/sinks.py` and `scion_sdk/finance/liquidity_records.py` already own the two touched shapes.
- Cohesion: the floor, the lock, the release pin and the receipt shape change together, because each follows the one engine release.
- Dependency direction: the SDK reads generated engine contracts from the installed package. Nothing in the engine reads the SDK.
- Interface depth: none. No module, function or option is added. Two constants name the engine's ontology-IRI keys.
- Special cases: none. The 3.3.5 shape is the only shape. There is no fallback to the older keys.
- State: none. The receipt is a value built per submission.
- Environment: none. The floor and pins hold no host data.

### Amendment 2026-12-05: TLS 1.3 minimum version (R008.1)

A profile can require a minimum TLS version of 1.3, so a deployment can phase
up without a fleet-wide break. The fleet default stays TLS 1.2, and no
deployment changes behavior unless it sets the knob. The knob is the existing
profile key `minimum_version`, read from the profile document or from
`<SERVICE>_TLS_MINIMUM_VERSION` / `TLS_MINIMUM_VERSION`
(scion_sdk/tls/selection.py:50). `minimum_tls_version`
(scion_sdk/tls/context.py:20) accepts only `TLSv1.2` and `TLSv1.3` and refuses
any other value with `tls_minimum_version_invalid` before the context is built.
`build_ssl_context` (scion_sdk/tls/context.py:29) sets the minimum on the
verified context. The verification invariant is unchanged: `verify` and
`allow_insecure` still refuse with `tls_verification_control_rejected`, and
every context keeps `CERT_REQUIRED` and hostname checking.

- Owner: this repository, `scion_sdk/tls/`.
- Cohesion: the knob, its validation and the context build change together in `scion_sdk/tls/`; the client adapters stay apart and only read `ResolvedTLSProfile`.
- Dependency direction: `tls/resolve.py` imports `tls/context.py` and `tls/selection.py`; nothing imports upward.
- Interface depth: none. The public surface stays `resolve_tls_profile` and `ResolvedTLSProfile`; the row reuses the two existing helpers `minimum_tls_version` and `build_ssl_context` and adds no abstraction.
- Special cases: none. An absent key is the default `TLSv1.2`; an unknown value refuses instead of clamping.
- State: none. The minimum is a value of the resolved profile, not a lifecycle.
- Environment: the knob homes in the profile mechanism: the profile key `minimum_version` and the settings `TLS_MINIMUM_VERSION`; the accepted values are `TLSv1.2` (default) and `TLSv1.3`.

## Phase 2: Task approach

Order the work producer first. R042.1 lands before the backends, and R042.6 before R043.1. R043.2 to R043.6 land before the served proof R043.7 and `SCION-CONNECTOR-CONTROL-R914.13`. Rows that extend the A2A server (R017.1, R017.2) and the certify submission (R041) wait for their provider rows in the Arbora and Medulla specs. Index rows need no task order. Each task line in tasks.md names one row.

## Complexity Tracking

none. The constitution check passed.

## Build contract

The change must meet these gate thresholds from the organization constitution table.

- Cyclomatic complexity 10 and cognitive complexity 15 per function (`pipelines_hooks/complexity`).
- Words per sentence 20 (`ste`).
- Clone similarity 0.85 blocking at 40 tokens (`dupehound`).
- KISS limits from `.config/kiss.toml`: 35 statements, 15 locals, 20 calls, 3 positional arguments, 4 indentation levels, 300 lines and 10 functions per file.
- Pre-land fast set: `format`, `hygiene`, `secrets`, `types`, `tests-fast`; post-land set: `spec`, `tests`, `supply-chain`.

Repository commands: `pre-commit run --all-files`, then `uv run pytest tests`. Ruff line length is 88 with rules E, F, I, UP, B, SIM, RUF (pyproject.toml); `check-orphan-modules` and `check-public-api-tested` run from `scripts/check_wiring.py`.

No scanner gaming, no suppression and no duplicate implementation: a row reuses the helper named in its `Shape:` sentence.

## Production caller chain

Entry point: a connector's console script starts its server module, which calls `create_mcp_server` (scion_sdk/mcp/server.py:109) and the governed client factories (scion_sdk/http/client.py:271, :280). Sync runs start through `connector-sync` → `main` (scion_sdk/runner/cli.py:156). Certification starts through `connector-certify` → `main` (scion_sdk/certify/cli.py:204). Each row names its own chain. Obsolete paths to delete: any connector copy of a row's capability, found by `sdk-conformance`.

## Cross-repo seams

- Arbora served agent: `ARBORA-A2A-R001.3` consumes rows `SCION-CENTRALIZED-CAPABILITIES-R017.1` and `SCION-CENTRALIZED-CAPABILITIES-R017.2`; see [contracts/a2a-storage.md](contracts/a2a-storage.md).
- Engine conformance evidence: `MEDULLA-TYPED-PACKS-R807` receives the record of `SCION-CENTRALIZED-CAPABILITIES-R041`; see [contracts/conformance-evidence.md](contracts/conformance-evidence.md).

### Linked Data, SPARQL, instance profile and reconciliation clients (R052 to R055)

Call paths. A connector's server module calls a client in `scion_sdk/transports/`: `linked_data.py`, `sparql.py` or `reconciliation.py`. Each client builds its HTTP client through `build_http_client` (`scion_sdk/http/client.py:288`), so the egress guard (R002), the retry policy (R001) and the TLS profile with a client certificate (R008, `scion_sdk/tls/profile.py:33`) apply. `build_instance_profile` (`scion_sdk/ontology/instance_profile.py`) calls `SparqlClient.select` and hands the profile to the engine client adapter (R018).

Reuse inventory. The clients reuse `GovernedTransport`, the typed-problem redaction of R006 and the RDF parser already among the base dependencies. No new HTTP stack, retry loop or SSL context exists.

Decisions. Failures carry a category and a status class and never server text, as the GraphQL client does. The reconciliation client returns candidates only. The engine accepts a link through `MEDULLA-UNIFIED-DATA-PLANE-R030.1`.
- `SCION-CENTRALIZED-CAPABILITIES-R057.1` consumes the key anchor function of `MEDULLA-MACHINE-R007`. Contract: `contracts/machine-key-anchor.md`.
- `SCION-CENTRALIZED-CAPABILITIES-R057.1` consumes the key anchor class of `MEDULLA-MACHINE-R004.3`. Contract: `contracts/machine-key-class.md`.
- Tensor inference endpoint client (R062): `scion_sdk/transports/tensor.py`. Provider of the seam `MEDULLA-MODEL-SERVING-R007` consumes; the registry entry is `ARBORA-CAPACITY-R757`; see [contracts/tensor-inference-endpoint.md](contracts/tensor-inference-endpoint.md). The client reuses `build_http_client`, the credential provider and the TLS profile; it adds no HTTP stack, retry loop or SSL context.
