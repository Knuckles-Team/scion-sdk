# SCION-SCM — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

Delivery phase: P1

This plan covers the 20 active rows of SCION-SCM, including the change-proposal contract of rollup SCION-SCM-R003. Each row names its production caller chain, the files it edits and the existing helpers it reuses; the design below groups them. The SDK owns the connector side; the engine and the door own their sides by row ID.

## Technical Context

- **Language/Version**: Python 3.14 (floor 3.12)
- **Primary Dependencies**: pydantic, httpx, the generated Medulla client types and the MCP libraries pinned in pyproject.toml
- **Storage**: N/A (durable state lives in the engine; the SDK holds checkpoints and bounded caches)
- **Testing**: pytest with spec markers; each row names its test as path::name
- **Target Platform**: Linux containers and developer workstations
- **Project Type**: library with console scripts
- **Performance Goals**: bounded pages, retries and caches as each row states; no unbounded growth
- **Constraints**: no private data in the repository; engine contract read from the published package only
- **Scale/Scope**: 20 active rows

## Constitution Check

- R-I The SDK owns connector contracts and transports: pass. Each capability is implemented here once and connectors reuse it.
- R-II The public API is tested and reachable: pass. Every row names a test and a production caller.
- R-III The engine graph contract is external: pass. The contract is read from the published package.

## Project Structure

```text
scion_sdk/   existing package; each row names its files
tests/       existing tests; each row names path::name
specs/scion-scm/   existing spec files
```

## Phase 0: Research

no unknowns

## Phase 1: Design

- **Owner:** This spec family: the source client rows own `scion_sdk/source/`, the mount rows own `scion_sdk/source/mount.py`, the change-proposal rows own `scion_sdk/scm/`; the connector composes the client and arbora hosts the served tools. No row hands its rule to another spec.
- **Cohesion:** One typed path from a served `source.*` operation to a receipt: the client method builds the request, the bounded cache serves or fetches the blob, the receipt records the digest and identity. The change-proposal records and their normalizer stay together in `scion_sdk/scm/`.
- **Dependency direction:** the client and the mount depend on the governed HTTP transport (`scion_sdk/http/`) and the credential references (`scion_sdk/credentials/`); the connector and arbora depend on the SDK, never the reverse; the normalizer is a protocol the SDK owns and the connector implements.
- **Interface depth:** Shallow: the client exposes one frozen typed method per served `source.*` operation, the mount one read/write/flush surface, the SCM contract one normalizer and two registration functions; tests reach the rule only through them or through the served MCP tools.
- **Special cases:** A refused write produces no effect and advances no revision; a cache read whose digest does not match evicts and re-reads; a bad webhook signature and an unknown event are refused before any client call; a flagged merge tool refuses without an approval reference before any client call.
- **State:** The client keeps no state beyond the bounded digest-keyed blob cache (entry and byte bounds, LRU eviction); the mount keeps the pending changeset until flush; the SCM records are frozen value objects.
- **Environment:** The client accepts credential references only (`env://`, `openbao://`); resolved values never enter logs, receipts or cache entries; the served tools carry no host data.

1. Add the typed source client module under `scion_sdk/` with one
   frozen method per served `source.*` operation and the bounded digest-keyed
   blob cache.
2. Add the virtual workspace mount module over the client, sparse by declared
   prefix, with the pending changeset and its flush path.
3. Compose both behind the repository-manager connector's served development
   tools inside arbora MCP; compose the client directly in host-side tools
   that need source reads without a filesystem.
4. Prove the served path with the tests in `test-spec.md` against a
   controlled served backend; record the exact receipts in `spec.md`.

Each change is mergeable with its own focused tests. No step requires a live
deployment for ordinary pull-request validation.

### Existing system and reuse

- `create_http_client` at `scion_sdk/http/client.py:92` and
  `create_async_http_client` at `scion_sdk/http/client.py:117`
  supply the governed outbound transport and TLS policy. The client reuses
  them; no second transport is introduced.
- `scion_sdk/credentials/` resolves `env://` and `openbao://`
  references. The client accepts credential references only; resolved values
  never enter logs, receipts, or cache entries.
- `register_tool_surface` at `scion_sdk/mcp/tool_surface.py:305`
  is where the connector's served development tools register. `dispatch_async`
  at `scion_sdk/mcp/action_dispatch.py:196` invokes their methods.
  The served side already exists in the SDK. This spec adds the client and
  the mount. The served side composes both. The SDK adds no new serving
  path.
- `SourceAdapter` at `scion_sdk/ports/source_adapter.py:21` is the
  ingestion-side port. This spec does not reuse it. It extracts records from
  external sources into the graph service. The source client reads and
  commits development changesets.
- Reachable today: no. No source client, blob cache, or workspace mount
  exists in the SDK. Both are new modules with the reuse above.

### Architecture

Data flow: registered development tool (repository-manager connector) ->
`dispatch_async` -> served `source.*` operation -> SDK source client. The
reply comes from the served operation or the local cache. The caller
receives a typed page or receipt.

Write flow: development tool or mounted workspace -> pending changeset entry
-> flush -> `source.commit` through the client -> accepted receipt or stable
`conflict` code. Landing goes through `source.land`; revert through
`source.revert`. The client stores no authority and advances no revision
except by forwarding an accepted receipt.

The serving boundary is fixed. The served `source.*` operations live in the
serving side (arbora). The repository-manager connector exposes them as
connector tools inside arbora MCP. The SDK client is what the
connector or host composes. The SDK owns no serving, no tool registry, and
no admission or path-scope authorization. Admission and path-scope
authorization are enforced by the served operation before the client sees a
reply.

Failure modes: transport loss returns `transport_unavailable` with zero
effects. A mismatched cache digest evicts and re-reads. A conflicting write
returns `conflict` with the pending changeset intact. An oversized page
returns `oversized` and never truncates.

### Interfaces and data model

- A client request is a frozen value binding repository identity, revision or
  branch reference, optional path prefix, typed operation parameters, and the
  authenticated caller supplied by composition. Caller identity is never
  entered by the caller of a client method.
- A client result is a frozen typed page (entries or content bytes, page
  bounds, stable continuation) or a receipt (operation identity, revision,
  per-path outcomes). Continuations bind the request they continue; a
  continuation cannot migrate to another repository or revision.
- Cache entries are `digest -> (bytes, last_used)`. The bounds are named
  defaults for entry count and byte count; an admitted configuration may
  lower them. Verification is by digest on every read; a mismatch evicts.
- The pending changeset is an ordered map from path to one entry
  (operation, new blob reference or prior digest). It is scoped to one mount
  and one base revision; a changed base revision refuses the flush.

### Live integration path

Entry point: a registered development tool served by the repository-manager
connector inside arbora MCP. The tool builds the source client with the
authenticated caller and the served endpoint, then calls the matching typed
method. The mount consumes the same client for directory and blob reads and
records writes in its pending changeset. The effect boundary is the served
operation's accepted receipt; the SDK records no revision of its own.
Obsolete paths to delete: none. This spec adds modules; it retires nothing.

Cross-repository rows (pending filing in the owning repositories; linked by
ID, no SDK reimplementation is permitted):

- The served `source.*` operations, their admission, and the virtual
  checkout endpoint: arbora (operation rows filed under the arbora spec for
  served operations).
- Changeset storage, lock-free acceptance, derived history indexes, and path
  access control: medulla (filed under the medulla spec for
  source changesets).
- The in-run development loop that edits through changesets and reacts to
  `conflict`: agent-utilities.
- Git import/export and mirror sync for the public publishing surface:
  repository-manager connector.

### Quality and release gates

Focused: `uv run --frozen python -m pytest -q tests/test_source_client* tests/test_source_mount*`.
Type check: strict mypy over `scion_sdk`.
Lint: Ruff check and format over changed files.
Spec gates: `pipelines-hook spec-standard`, `spec-decomposition`, `spec-status`, and `spec-trailers`.
Release: the repository's standard wheel build and gate suite; no new dependency is introduced by this spec.

### Risks, alternatives, and decisions

- Decision: one client module and one mount module, composed by the
  connector or host. Rejected alternative: a second SDK-side server that
  re-implements the served operations. It creates a duplicate serving
  authority and an admission bypass.
- Decision: the cache is a bounded digest-keyed local store, never an
  authority. Rejected alternative: a content-addressed local store that can
  serve reads without contacting the served operation. It splits blob
  authority between the cache and the serving side.
- Decision: FUSE is the default mount backend, with an overlay copy-up
  backend for hosts without FUSE. Rejected alternative: FUSE only. It leaves
  hosts without a FUSE kernel interface without a workspace.

### Amendments

### 2026-10-19: serving boundary refinement (SCION-SCM-R001, SCION-SCM-R002)

The development surface is served through the repository-manager connector's
tools, the development surface inside arbora MCP. The SDK client is what the
connector or host composes. The SDK owns no serving. This refinement bounds
both rows. No row may add a server, a served tool, an admission check, or a
registry entry. Any such need belongs to the serving-side or connector row,
not to this spec.

### Current served-contract inventory

At arbora `743c7d1e3607d76e373dedac33c4276567dfe68e`,
`arbora/api/ops/source.py` defines tree, blob, history and blame reads.
Their operation result wrappers currently expose `value: dict[str, Any]`,
and their outcomes do not expose page continuations. The source-write tasks
remain open. SCION-SCM-R001 requires frozen typed pages and receipts, stable
continuations and eight operations. The client needs an owner-backed contract
for these fields. SDK-only wire records cannot establish interoperability.
The repository-manager development tools and served proof remain prerequisites.

The current arbora source reader passes the `FileVersion.content_digest`
to `BlobFetchBegin` and returns that same string as `content_digest`. At
medulla `dc0c490a32753ef3e589ffb788a05caf42f20dea`, the fetch handler uses
that argument to look up a CAS manifest. The SDK cannot assume that it is
the SHA256 of returned file bytes. Arbora
[`2de248dbb6b105242ed9d0ceb470d78e9c8425a7`](https://github.com/Knuckles-Team/arbora/commit/2de248dbb6b105242ed9d0ceb470d78e9c8425a7)
adds a separate hash of returned bytes. It does not establish an immutable
revision-bound authorization receipt. The current source reader
also performs separate engine reads rather than a demonstrated single snapshot.
A cache must not treat a mutable ref plus a byte hash as access authority.
The hash also does not prove a multi-read result is revision-consistent.


### Change-proposal contract

Rollup SCION-SCM-R003 adds the package `scion_sdk/scm/`. `records.py` holds the frozen change-proposal and feedback records; see [data-model.md](data-model.md). `events.py` holds the `ScmEventNormalizer` protocol, the `verify_webhook` verifier and `register_scm_normalizer`. The verifier supports an HMAC-SHA256 scheme and a static shared-token scheme, both compared in constant time. The owner-approval flag is carried by the condensed surface (`scion_sdk/mcp/condensed_surface.py`). A flagged operation's tool refuses without an approval reference before any client call. The SDK still serves nothing itself: each connector registers the normalize tool, and arbora calls it through `fleet.call`.

## Phase 2: Task approach

tasks.md holds one task line per active row, ordered producer first; rows that share no file are marked parallel by their order.

## Complexity Tracking

none

## Build contract

Gates are the repository pre-commit and pre-push hooks (`uvx pre-commit run -c .config/pre-commit.yaml --hook-stage manual --all-files`): KISS limits from `.config/kiss.toml`, duplicate scans, type check, orphan-module and public-API-tested checks, and the spec hook. No scanner gaming and no duplicate implementation.

## Production caller chain

Console scripts and connector imports reach the owners below; each row's Caller chain names its own path.

- `scion_sdk/source/__init__.py` (line 1): cited by 21 rows; its importers are named in each row's Caller chain.
- `scion_sdk/source/_blob_cache.py` (line 15): cited by 9 rows; its importers are named in each row's Caller chain.
- `scion_sdk/source/_client_channel.py` (line 24): cited by 9 rows; its importers are named in each row's Caller chain.
- `scion_sdk/mcp/tool_surface.py` (line 72): cited by 5 rows; its importers are named in each row's Caller chain.
- `scion_sdk/mcp/condensed_surface.py`: the condensed registration carries the owner-approval flag (SCION-SCM-R003.3).
- `scion_sdk/scm/events.py` (new): `register_scm_normalizer` adds the normalize tool (SCION-SCM-R003.4).
- `scion_sdk/source/client.py` (line 84): cited by 4 rows; its importers are named in each row's Caller chain.

## Cross-repo seams

- SCM connectors implement the normalizer protocol and serve the records. Rows: `SCION-SCM-R003.2`. Contract: [scm-connectors](contracts/scm-connectors.md).
- Arbora calls the normalize tool from its intake and honours the approval flag. Rows: `SCION-SCM-R003.4`. Contract: [arbora-intake](contracts/arbora-intake.md).
- The engine stores the feedback events as delivery records. Rows: `SCION-SCM-R003.1`. Contract: [engine-feedback](contracts/engine-feedback.md).
