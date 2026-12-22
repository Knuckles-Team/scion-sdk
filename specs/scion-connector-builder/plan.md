# SCION-CONNECTOR-BUILDER — Implementation plan

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Summary

The connector-builder scaffold writes the connector-owned tree and nothing the SDK or pipelines own. The live caller is `main` (scion_sdk/connector_builder/scaffold_connector.py:659) started by the skill instructions. The reuse candidates are the SDK `Connector`, `client_factory`, `load_declaration` and conformance plugin, and the shared pipelines workflows.

## Technical Context

- **Language/Version**: Python 3.14 standard, 3.12 floor (requires-python >=3.12)
- **Primary Dependencies**: Python standard library for the scaffold; scion-sdk (the installed release, R043) and the shared pipelines gates for generated connectors
- **Storage**: N/A
- **Testing**: pytest (`uv run pytest`) with the tests named in the rows
- **Target Platform**: Linux, macOS and Windows developer machines and CI
- **Project Type**: skill library
- **Performance Goals**: N/A (the scaffold writes about 33 files in well under a second)
- **Constraints**: Deterministic output, no overwrite of an existing file, only connector-specific files, SDK as the only dependency of a generated connector
- **Scale/Scope**: 14 active rows over one script, scion_sdk/connector_builder/scaffold_connector.py (672 lines)

## Constitution Check

- I One owner per concept: pass. Each row names one owning file.
- II Extend before you create: pass. Each `Shape:` sentence names the helper to reuse.
- XXIV Complete rows: pass. Every active row holds a caller chain, a shape and a test reference.
- XI Code stays small: pass. The Build contract lists the complexity and size limits.
- XXI Public files stay portable: pass. The spec holds no host data and no local path.
- R-I A skill is atomic and portable: pass. Each skill does one job with portable frontmatter.
- R-II Paths are legal on every platform: pass. New paths stay within the length limits.

## Project Structure

Existing paths this spec owns:

```text
scion_sdk/skills/connector-builder/SKILL.md                      existing  scaffold instructions
scion_sdk/connector_builder/scaffold_connector.py existing  generator and templates
scion_sdk/connector_builder/scaffold_complete.py  new       complete mode for an existing connector
tests/connector_builder/test_connector_builder_connector_scaffold.py                      existing  scaffold, gate and conformance tests
```

## Phase 0: Research

The grounding, assumptions, decisions and alternatives are in [research.md](research.md).

## Phase 1: Design

- **Owner.** scion-sdk. The generator, its schemas and its skill live in `scion_sdk/connector_builder/` and `scion_sdk/skills/connector-builder/`.
- **Cohesion.** One package turns one brief into one connector repository. The drafts of a brief, from an API document or from a gap proposal, feed the same schema.
- **Dependency direction.** The builder depends on the SDK modules it emits calls to. No SDK runtime module depends on the builder.
- **Interface depth.** One command, `scion-connector`, with few verbs. A new source of a brief is one flag of the verb `brief`.
- **Special cases.** None for a named connector. A recipe is data in the brief.
- **State.** None between runs. The committed brief and the generated tree hold everything.
- **Environment.** The builder reads no environment variable. Paths and addresses are arguments.

- Owner: this repository owns the builder, the build backend and the migration script. Pipelines owns the release and its checks. `repository-manager` owns the rollout over repositories.
- Cohesion: what turns a description into a connector lives in `scion_sdk/connector_builder/`. What packs a finished tree lives in `packages/cambium-build/`, because it changes with the packaging standards and not with the SDK.
- Dependency direction: the builder imports the runtime of the SDK. The runtime never imports the builder, and the build backend imports neither.
- Interface depth: the public surface is the `scion-connector` command and the hooks of the build backend. The modules behind them are internal.
- Special cases: none by connector name. A difference between connectors is data in the declaration of the connector.
- State: none between runs. Each command reads the tree and writes the tree.
- Environment: the build backend needs the standard library only. The builder needs the SDK extra that holds its templates.
The scaffold is the only connector generator. The sections below keep the existing design notes. One line for each design question:

- Owner: `scion_sdk/connector_builder/` owns generation and regeneration; a generated repository owns only its hand-filed files.
- Cohesion: the scaffold, its templates and regeneration sit together because one file map drives all three.
- Dependency direction: the builder imports the SDK's manifest and surface types downward; nothing in the SDK runtime imports the builder.
- Interface depth: one `tree` function renders the whole file map, and one `regenerate` function applies it to a checkout.
- Special cases: a brief, a sample, a wrapped server and an operation list meet in one file map.
- State: none between runs; `connector/generated.json` records which files a generation wrote.
- Environment: rendering needs no network; the lock step and the name lookups need the package index and the organization.

### SCION-CONNECTOR-BUILDER — Design and implementation plan

Governing spec: [spec.md](spec.md).

### Existing system and reuse

The SDK owns `Connector`, `run`, `load_declaration`, `client_factory` and the pytest conformance plugin. Pipelines owns the reference pre-commit config, the shared workflows and the `connector-name`, `connector-standard` and `graph-check` gates. This spec adds one generator and reuses all of them.

### Architecture

`scion_sdk/connector_builder/scaffold_connector.py` writes the exact 33-file connector-owned tree:
`pyproject.toml`, `<pkg>/{__init__,__main__,api_client,auth,connector_sources,connector_contracts}.py`,
prompts, operation and repository-development skills, ontology, specs, one test
file, aggregate hooks, the dashboard config, `docs/index.md`, `LICENSE`, `pytest.ini`
and the one connector workflow (a byte copy of the pipelines template). The front
site renders the docs source in its own style, so this scaffold writes no theme
assets. `tests/connector_builder/test_connector_builder_connector_scaffold.py` generates a connector,
checks the docs source boundary, installs it into a throwaway environment and
runs the SDK, the plugin and the pipelines gates against it.

### Interfaces and data model

`scaffold_connector.py <fleet-name> --output-dir <dir>` writes `<dir>/<fleet-name>`. It never overwrites an existing file.

### Live integration path

The SDK is read at 0.5.1. The core ontology for the graph check is fetched at a revision pinned in the test.

### Quality and release gates

The repository pre-commit hooks and `tests/connector_builder/test_connector_builder_sdk_standard.py` must pass. A main push publishes a new skill version.

### Risks, alternatives, and decisions

Alternative: link the rules from `SKILL.md` only. Rejected: prose does not stop a generated connector from drifting, and the audit shows the drift. The static check runs in every generated project instead.

### Connector surface contracts (SCION-CONNECTOR-BUILDER-R011.15 to R011.18)

- **Owner:** `scion_sdk/surface_contracts/roles.py` (new) derives the roles. `scion_sdk/connector_builder/agents.py` (new) prints, checks and packs them. `scion_sdk/connector_builder/use_cases.py` (new) derives the tool graph and the drafts. The table and the rules stay in `scion_sdk/surface_contracts/`.
- **Cohesion:** A role is a view of the coverage table, and a draft is a view of the tool graph. Each module holds one view.
- **Dependency direction:** `cli.py` imports `agents.py`; `agents.py` imports `use_cases.py` and `surface_contracts`; nothing at run time imports the builder (R044).
- **Interface depth:** `derive_roles`, `pack`, `check`, `show`, `migrate` and `use_case_drafts`. Call sites of `derive_roles`: the self-check, the server and the command.
- **Special cases:** None. A hand-written connector, a generated one and a wrapped one all go through the served surface.
- **State:** None. The derived files exist in a build tree and in the wheel only.
- **Environment:** In process and offline; no credential is read.
`tree` writes `<pkg>/connector_contracts.py` with literal `CONTRACTS`, `LINKS`, `LOCATIONS` and `ROLES` declarations. Literals let the pipelines gate read them without an import. The prompts are agent definitions: an operator and a steward; the links that name a prompt together name exactly its tools and skills, and each directive is derived from its agent definition. `scaffold_complete.py` completes an existing connector. It adds only missing files, derives tool domains from the API client classes, and prints what still needs a human. The development skill has no link, because its name holds the fleet name and R011.3 keeps that name in `pyproject.toml` only.

### Whole project from one command (SCION-CONNECTOR-BUILDER-R012, R013)

`scaffold_connector.py <fleet> [--wrap-mcp <url-or-command>] [--openapi <spec>] [--scope-arg <name>] [--deploy-profile <yml>]`
writes the repository under `<fleet>/` and the deployment bundle beside it. `scaffold_wrap.py` holds the
wrap templates: `upstreams.py` declares one SDK upstream, `governance.py` is a fastmcp middleware for approval,
scope, typed refusals and audit, and `probe.py` reports upstream drift. `scaffold_deploy.py` writes
`images/<fleet>/`, `services/<fleet>/k8s/manifests.yaml` and the `onboarding/<fleet>/` workspace and arbora
entries from a deploy profile. The container files of the repository stay rendered by the shared pipelines at
release; the scaffold commits none.

### Tools from an API description (SCION-CONNECTOR-BUILDER-R015)

`api_surface.py` extracts one `Operation` per path and method from an OpenAPI 3 document or from a recorded list (`--openapi`, `--spec-surface`). `scaffold_surface.py` renders the `Api` class and every file that names the operations: the client tests, `connector_sources.py`, `connector_contracts.py`, the operations skill and the prompt agents. `tree` applies it before it derives the prompt directives, so one operation list drives the whole connector. The risk class follows the verb and the SDK name tokens, so the served annotations equal `Operation.risk`. `PROPOSED_SURFACES` in `proposed_surfaces.py` feeds the same path for the planned connectors of `SCION-CONNECTOR-BUILDER-R014`.

API-based tools are the default. `--upstream-proxy` adds `upstreams.py`, which declares the provider's own MCP server as one SDK upstream while `<NAME>_UPSTREAM_PROXY` is true and `<NAME>_UPSTREAM_URL` is set. The SDK owns the routing, so the scaffold writes data only. The wrapped mode of `SCION-CONNECTOR-BUILDER-R012` stays the way to serve an upstream with no REST client at all.

### Build backend (SCION-CONNECTOR-BUILDER-R061)

`packages/cambium-build` is a second distribution of this repository. It has four small modules: the hooks, the file list, the metadata and the archive writer. It uses the standard library only. The SDK is no part of it: an isolated build would otherwise install the whole SDK for every connector. The order of delivery is: publish the backend, move the build line of the connectors, then remove their former build tables.

### Migration and new connectors (SCION-CONNECTOR-BUILDER-R062 and R063)

The cheapest way with the fewest faults is a script. So the rules of `R062` come first, and a model answers only what no rule reads. The order is: the build line of every connector; then the client methods whose pattern the script knows; then, as a step of its own, the connectors whose methods take open arguments, each with a pinned description of the vendor. The dry run of `R062.5` gives the order inside a step. The rollout takes three connectors, then ten, then the rest.

The change that lands `R063.1` retires the rows that describe generated client code: `R011.5`, `R011.12`, `R015.3`, `R020.3`, `R020.7`, `R023`, `R024`, `R026`, `R027`, `R028`, `R033` and `R035`. Until then they describe the present scaffold. The command-line recipe (`R020.4`, `R029`, `R031`) stays, because its tools run local programs.

### Amendments

- 2026-12-13: Row R020.10: the generated tree must stay hook-clean for any brief — a brief whose upstream names push a from-import past the default 88-column limit, or whose operations are wide enough that the `_compact` call and the generated test rows do not fit — and the generated `.gitignore` must name the build artifacts the repository's own install, test and lint runs leave behind so no hook of its own rewrites them.
- 2026-12-12: The overlap search (row R020.9): the brief step searches the workspace manifest and the core catalog for a connector already covering the domain or classes and refuses to scaffold a new repository when one exists, offering the extension path (owner rule: fewest connectors).
- 2026-12-11: One-shot brief mode (`--brief`), the `<creative-name>-connector` naming rule with its two-lookup name check, catalog-selected ontology parents with the engine-equivalent orphan check, the aggregated contracts module inside the KISS cap, the cross-connector use cases section and the hard cutover to the typed `RefusalError` guard (rows R020, R021, and the amendments to R011.8, R017.1, R017.5, R017.6). The skill document shortens to the brief format and the five commands; the rationale moves to `reference/`.
- 2026-12-10: Renamed the skill from `mcp-builder` to `connector-builder`. The directory, frontmatter name, pyproject extra, CI job, test files and docs carry the new name. Spec IDs migrate from `US-MCP-BUILDER-*` to `SCION-CONNECTOR-BUILDER-*`. The keys of `.config/spec-legacy-landings.json` keep their landing commits under the migrated keys. The old name joins the retirement set in `tests/connector_builder/test_connector_builder_retirement.py`. No scaffold behavior changes.

### Roles, coverage and use-case drafts (SCION-CONNECTOR-BUILDER-R048)
## Phase 2: Task approach

Order the work producer first: the generator templates, then the generated-tree tests. Rows on different templates run in parallel. Each task line in tasks.md names one row.

### Amendments

- 2026-12-13: Row R020.10: the generated tree must stay hook-clean for any brief — a brief whose upstream names push a from-import past the default 88-column limit, or whose operations are wide enough that the `_compact` call and the generated test rows do not fit — and the generated `.gitignore` must name the build artifacts the repository's own install, test and lint runs leave behind so no hook of its own rewrites them.
- 2026-12-12: The overlap search (row R020.9): the brief step searches the workspace manifest and the core catalog for a connector already covering the domain or classes and refuses to scaffold a new repository when one exists, offering the extension path (owner rule: fewest connectors).
- 2026-12-11: One-shot brief mode (`--brief`), the `<creative-name>-connector` naming rule with its two-lookup name check, catalog-selected ontology parents with the engine-equivalent orphan check, the aggregated contracts module inside the KISS cap, the cross-connector use cases section and the hard cutover to the typed `RefusalError` guard (rows R020, R021, and the amendments to R011.8, R017.1, R017.5, R017.6). The skill document shortens to the brief format and the five commands; the rationale moves to `reference/`.
- 2026-12-10: Renamed the skill from `mcp-builder` to `connector-builder`. The directory, frontmatter name, pyproject extra, CI job, test files and docs carry the new name. Spec IDs migrate from `US-MCP-BUILDER-*` to `SCION-CONNECTOR-BUILDER-*`. The keys of `.config/spec-legacy-landings.json` keep their landing commits under the migrated keys. The old name joins the retirement set in `tests/connector_builder/test_connector_builder_retirement.py`. No scaffold behavior changes.

## Complexity Tracking

None. The constitution check passed with no violation.

## Build contract

The change must meet these gate thresholds from the organization constitution table.

- Cyclomatic complexity 10 and cognitive complexity 15 per function (`pipelines_hooks/complexity`).
- Words per sentence 20 (`ste`).
- Clone similarity 0.85 blocking at 40 tokens (`dupehound`).
- KISS limits from `.config/kiss.toml`: 35 statements, 15 locals, 20 calls, 3 positional arguments, 4 indentation levels, 300 lines and 10 functions per file.
- Pre-land fast set: `format`, `hygiene`, `secrets`, `types`, `tests-fast`; post-land set: `spec`, `tests`, `supply-chain`.

Repository commands: `uv run pytest` for the tests named in the rows and `pre-commit run --all-files` for ruff, mypy, vulture, codespell and bandit.

No scanner gaming, no suppression and no duplicate implementation: a row reuses the helper named in its `Shape:` sentence.

## Production caller chain

Entry point: an operator or agent follows scion_sdk/skills/connector-builder/SKILL.md:32 and runs `scaffold_connector.py <fleet>`; `main` (scion_sdk/connector_builder/scaffold_connector.py:659) calls `scaffold` (:645), which calls `tree` (:605) for the file map and writes each missing file. Obsolete paths to delete: none.

### Brief from a gap proposal (R049)

The command drafts and never builds. A person or an agent fills the open marks, and `new` refuses a brief that still has one. The overlap search runs first, so an existing connector is extended.
- The connector wheel check and the source stamp of the release (`PIPE-RELEASE-R019.1`, `PIPE-RELEASE-R019.4`, `PIPE-RELEASE-R034.6`) read what the build backend writes (`SCION-CONNECTOR-BUILDER-R061.1`, `SCION-CONNECTOR-BUILDER-R061.2`). Contract: [contracts/build-backend.md](contracts/build-backend.md).
- The shared gates (`PIPE-GATES-R014.15`, `PIPE-GATES-R133.1`) run inside the connector check (`SCION-CONNECTOR-BUILDER-R063.2`). Contract: [contracts/connector-check.md](contracts/connector-check.md).

### Connector surface contracts (SCION-CONNECTOR-BUILDER-R011.15 to R011.18)
### Whole project from one command (SCION-CONNECTOR-BUILDER-R012, R013)
### Tools from an API description (SCION-CONNECTOR-BUILDER-R015)
### Amendments

## Cross-repo seams

- The release build packs the derived prompts (`PIPE-GATES-R134.7`) with the command of `SCION-CONNECTOR-BUILDER-R048.3`. Contract: [contracts/release-packing.md](contracts/release-packing.md).
- The draft use cases (`SCION-CONNECTOR-BUILDER-R048.5`) are read by the organization catalogue (`ORG-CATALOGUE-R021`). Contract: [contracts/use-case-drafts.md](contracts/use-case-drafts.md).
- The fleet effect gate (`PIPE-GATES-R133.1`) reads the declarations of `SCION-CONNECTOR-BUILDER-R015.6`. Contract: [contracts/effects-gate.md](contracts/effects-gate.md).
- The SDK surface builders (`SCION-CONNECTOR-CONTROL-R916.2`) feed `SCION-CONNECTOR-BUILDER-R011.15`. Contract: [contracts/surface-contracts.md](contracts/surface-contracts.md).
- The SDK `surface_complete` check (`SCION-CONNECTOR-CONTROL-R916.5`) proves `SCION-CONNECTOR-BUILDER-R011.16`. Contract: [contracts/surface-check.md](contracts/surface-check.md).
- The SDK completer (`SCION-CONNECTOR-CONTROL-R916.7`) feeds `SCION-CONNECTOR-BUILDER-R011.17`. Contract: [contracts/surface-complete.md](contracts/surface-complete.md).
- The SDK prompt-agent rules (`SCION-CONNECTOR-CONTROL-R916.8`) govern `SCION-CONNECTOR-BUILDER-R011.18`. Contract: [contracts/prompt-agents.md](contracts/prompt-agents.md).
- The pipelines surface gate (`PIPE-GATES-R014`) checks the generated repository (`SCION-CONNECTOR-BUILDER-R011.16`). Contract: [contracts/surface-gate.md](contracts/surface-gate.md).
- The SDK upstream registry (`SCION-CONNECTOR-CONTROL-R914`) mounts the optional upstream of `SCION-CONNECTOR-BUILDER-R015.5` and the wrapped mode of `SCION-CONNECTOR-BUILDER-R012`. Contract: [contracts/upstream-registry.md](contracts/upstream-registry.md).
- `SCION-CONNECTOR-BUILDER-R049` reads the capability brief of `MEDULLA-DECISION-ENGINE-R817.9`. Contract: `contracts/capability-brief.md`.

The SDK and pipelines own their other contracts (SCION-CONNECTOR-CONTROL-R019.1, SCION-CONNECTOR-CONTROL-R028.4 and SCION-QUALITY-RELEASE-R005.1); the scaffold only emits calls to them.

### Connector surface contracts (SCION-CONNECTOR-BUILDER-R011.15 to R011.18)

`tree` writes `<pkg>/connector_contracts.py` with literal `CONTRACTS`, `LINKS`, `LOCATIONS` and `ROLES` declarations. Literals let the pipelines gate read them without an import. The prompts are agent definitions: an operator and a steward; the links that name a prompt together name exactly its tools and skills, and each directive is derived from its agent definition. `scaffold_complete.py` completes an existing connector. It adds only missing files, derives tool domains from the API client classes, and prints what still needs a human. The development skill has no link, because its name holds the fleet name and R011.3 keeps that name in `pyproject.toml` only.

### Whole project from one command (SCION-CONNECTOR-BUILDER-R012, R013)

`scaffold_connector.py <fleet> [--wrap-mcp <url-or-command>] [--openapi <spec>] [--scope-arg <name>] [--deploy-profile <yml>]`
writes the repository under `<fleet>/` and the deployment bundle beside it. `scaffold_wrap.py` holds the
wrap templates: `upstreams.py` declares one SDK upstream, `governance.py` is a fastmcp middleware for approval,
scope, typed refusals and audit, and `probe.py` reports upstream drift. `scaffold_deploy.py` writes
`images/<fleet>/`, `services/<fleet>/k8s/manifests.yaml` and the `onboarding/<fleet>/` workspace and arbora
entries from a deploy profile. The container files of the repository stay rendered by the shared pipelines at
release; the scaffold commits none.

### Tools from an API description (SCION-CONNECTOR-BUILDER-R015)

`api_surface.py` extracts one `Operation` per path and method from an OpenAPI 3 document or from a recorded list (`--openapi`, `--spec-surface`). `scaffold_surface.py` renders the `Api` class and every file that names the operations: the client tests, `connector_sources.py`, `connector_contracts.py`, the operations skill and the prompt agents. `tree` applies it before it derives the prompt directives, so one operation list drives the whole connector. The risk class follows the verb and the SDK name tokens, so the served annotations equal `Operation.risk`. `PROPOSED_SURFACES` in `proposed_surfaces.py` feeds the same path for the planned connectors of `SCION-CONNECTOR-BUILDER-R014`.

API-based tools are the default. `--upstream-proxy` adds `upstreams.py`, which declares the provider's own MCP server as one SDK upstream while `<NAME>_UPSTREAM_PROXY` is true and `<NAME>_UPSTREAM_URL` is set. The SDK owns the routing, so the scaffold writes data only. The wrapped mode of `SCION-CONNECTOR-BUILDER-R012` stays the way to serve an upstream with no REST client at all.
The SDK and pipelines own their other contracts (SCION-CONNECTOR-CONTROL-R019.1, SCION-CONNECTOR-CONTROL-R028.4 and SCION-QUALITY-RELEASE-R005.1); the scaffold only emits calls to them.

The SDK and pipelines own their other contracts (SCION-CONNECTOR-CONTROL-R019.1, SCION-CONNECTOR-CONTROL-R028.4 and SCION-QUALITY-RELEASE-R005.1). The scaffold only emits calls to them.
The SDK and pipelines own their other contracts (SCION-CONNECTOR-CONTROL-R019.1, SCION-CONNECTOR-CONTROL-R028.4 and SCION-QUALITY-RELEASE-R005.1); the scaffold only emits calls to them.
