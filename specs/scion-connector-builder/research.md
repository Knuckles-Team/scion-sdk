# SCION-CONNECTOR-BUILDER — Research

## Grounding

- Command: `scion_sdk/connector_builder/cli.py` (`main`) parses the subcommands and calls `scaffold_connector.main`. Rows SCION-CONNECTOR-BUILDER-R040.
- Generator: `scion_sdk/connector_builder/scaffold_brief.py` (`scaffold`) renders a validated brief into the repository. Rows SCION-CONNECTOR-BUILDER-R020.
- SDK range: `scion_sdk/connector_builder/sdk_pin.py` (`sdk_pin`) reads `scion_sdk.version.__version__`. Row SCION-CONNECTOR-BUILDER-R043.
- Overlap search: `scion_sdk/connector_builder/scaffold_overlap.py` (`require_free`) reads the manifest `_manifest_text` returns. Row SCION-CONNECTOR-BUILDER-R041.
- Brief draft: `scion_sdk/connector_builder/brief_draft.py` (`draft`) extracts the operations with `api_surface.extract_openapi`. Row SCION-CONNECTOR-BUILDER-R042.
- Extra: `pyproject.toml` declares `builder` and the script `scion-connector`. Rows SCION-CONNECTOR-BUILDER-R040 and R044.
- Skill: `scion_sdk/skills/connector-builder/SKILL.md` tells an agent the six steps from a system name to a tested connector.
- Roles today: `scion_sdk/connector_builder/scaffold_brief.py:2908` (`_prompt_docs`) and `scion_sdk/connector_builder/scaffold_surface.py` (`prompt_agents`) give the operator and the steward the same complete tool list. Row SCION-CONNECTOR-BUILDER-R048.1.
- Risk today: `scion_sdk/connector_builder/api_surface.py:122` (`Operation.risk`) still reads name tokens, and `scion_sdk/connector_builder/scaffold_surface.py` (`_method`) decorates only the risk `destructive`. Row SCION-CONNECTOR-BUILDER-R015.6.
- Tool chains: `scion_sdk/surface_contracts/__init__.py` (`ToolUseContract`, `ToolStep`) already declares ordered steps with parameters and result fields. Row SCION-CONNECTOR-BUILDER-R048.4.
- Tool listing: `scion_sdk/testing/surface_check.py` (`served_surface`) lists tools, schemas, prompts and annotations in process. Row SCION-CONNECTOR-BUILDER-R048.3.
- Store: none; the generator writes files under the output directory and `uv.lock` through `uv`.
- Sign-in in the brief: `scion_sdk/connector_builder/scaffold_brief.py:351` allows `none`, `bearer` and `api_key`, and `:1829` renders a key only as a query parameter.
- Sign-in in the SDK: `scion_sdk/auth/declare.py:120` (`ApiKey` with header, query and prefix) and `:173` (`ClientCredentials`) exist.
- Several upstreams: `tests/connector_builder/test_connector_builder_brief.py:413` proves one client per upstream and `:569` proves one class block for a shared record; no test serves unlike sign-ins.

- First connector from the scaffold of the 0.18.0 candidate (a household stock server with 90 operations, read 2026-12-21). A path argument is not encoded (`scaffold_surface.py`, `_path_literal`), so `../users` reaches another operation. A list answer fails the tool after the request was sent. The declared refusal codes differ from the produced ones, and the generated tests use another client. An API key goes only into the query. `check` passes in this state. The release branch corrects the template; R063.2 keeps the faults out of a declared connector.
- Places of the scaffold that expect one interface (read 2026-12-21): `brief_draft.py` reads one document, `scaffold_brief.py` makes the first upstream the client of the connector, `scaffold_connector.py` and `openapi_converter.py` take one description, and `readme_profile.py` stops on a setting that two upstreams share.
- Dry run of the rules of R062 over 111 connectors (read 2026-12-21, an estimate by syntax only; no connector code ran). 11,624 public client methods with 159,873 lines were read. 4,783 methods (59,791 lines) match a known pattern. 4,092 methods take open arguments and need a pinned description. 610 handle errors themselves, 554 are a PUT without an update rule, and 1,585 have another code. The client part is `AUTO` in 14 connectors and `EXCEPTION` in 97, of which 16 have no client that the script finds. The build line is `AUTO` in 107.
- Build tables of 81 connectors (committed files, read 2026-12-21): 80 use the general setuptools backend and 1 has a backend of its own. No connector has a dynamic field. The keys are `packages`, `package-data` and `include-package-data`, and 6 connectors use `exclude-package-data`.
- Build backend: every connector uses the general setuptools backend. Where package discovery has no include list, the wheel holds `tests` and `scripts` beside the package, and `PIPE-RELEASE-R019.4` refuses it (read 2026-12-21). The hooks a backend must offer are those of PEP 517 and PEP 660; the static metadata is PEP 621.

## Assumptions

- A-1: The builder is installed on demand with `uvx --from "scion-sdk[builder]" scion-connector`. Status: decided D-1. Decision: its dependencies sit in an extra and the base install gains none.
- A-2: A person outside the workspace has no workspace manifest. Status: decided D-2. Decision: the overlap search reads the published fleet manifest when `--workspace` is not given.
- A-3: The SDK that runs the builder is the SDK the connector needs. Status: decided D-3. Decision: the range is read from the installed release, never typed.
- A-4: No GraphQL schema reader and no command-line help reader exist in the builder. Status: resolved-by-fact `scion_sdk/connector_builder/api_surface.py:211` (`extract_openapi` reads OpenAPI 3 only). Decision: row SCION-CONNECTOR-BUILDER-R042 drafts from OpenAPI 3 only and says so.
- A-5: The writing role keeps the name `steward`. Status: decided D-8. Decision: published prompts and catalogue cases name it, and a second name for one role would break them.
- A-7: A derived prompt is not committed. Status: decided D-12. Decision: the wheel build packs it, and a written prompt with the same name replaces it.
- A-6: Draft use cases come from templates and hold no model-written text. Status: decided D-9. Decision: equal surfaces must give equal bytes.
- A-5: Three or more unlike upstreams are not proven end to end. Status: decided D-8. Decision: `SCION-CONNECTOR-BUILDER-R063.3` proves it with real connectors.

## Gap sweep

- crud: n/a: the builder stores no records; it writes a file tree
- consumers: SCION-CONNECTOR-BUILDER-R040, SCION-CONNECTOR-BUILDER-R048.5
- config: SCION-CONNECTOR-BUILDER-R041
- docs: SCION-CONNECTOR-BUILDER-R040
- observability: n/a: the command prints its result and its refusals; it adds no trace event
- security-privacy: SCION-CONNECTOR-BUILDER-R041
- performance: SCION-CONNECTOR-BUILDER-R048.3
- deploy: SCION-CONNECTOR-BUILDER-R044
- non-goals: n/a: this spec does not publish a generated connector; the connector's repository owns its release

## Contradictions

- same-repo: C-2, C-3
- C-3: Row `SCION-CONNECTOR-BUILDER-R022` stated the README front-door header and two refusal codes, and the former spec cited tests that never existed. Resolution: decided D-7 (emitted and bound).
- C-2: `check_connector_contract` reported findings on a tree the brief generator wrote. Resolution: decided D-6 (templates fixed; one validator rewritten).
- cross-repo-index: C-4
- C-4: universal-skills still ships a copy of the builder under `US-CONNECTOR-BUILDER-`, and that copy got the effect declaration first. Resolution: decided D-11 (R015.6 states the rule here, and `US-CONNECTOR-BUILDER-R038` removes the copy).
- constitution: none found against the SDK constitution
- ecosystem-boundaries: the routing table named universal-skills as owner of the connector scaffold; it names scion-sdk after this move

## Alternatives

- Keep the builder in universal-skills and pin the SDK there. Rejected: its output must match exactly one SDK version, so the SDK owns it.
- A second package for the builder. Rejected: an extra of the SDK costs nothing at run time and cannot drift from it.
- Draft the joins from nothing and require the person to fill them. Rejected: the one-command route would then stop at a refusal.
- One connector per upstream. Rejected: three connectors would answer one question three times.
- A merged record in the connector. Rejected: the engine owns joins, and a merge hides which source was wrong.

- Commit the derived prompts, so that a review shows them in the diff. Rejected: every SDK change would then need a commit in each connector.
- Derive the prompts only when the server starts. Rejected: a wheel would hold no reviewed text and no recorded digest.

## Decisions

- D-1: The builder is the optional extra `builder`; the base dependencies are unchanged.
- D-2: The overlap search is never skipped: it reads the published fleet manifest or refuses.
- D-3: `sdk_pin.sdk_pin` is the only place that derives the range.
- D-4: Rows moved with their numbers unchanged under the prefix `SCION-CONNECTOR-BUILDER`; the table below is the old-to-new map.
- D-6: `check` runs every validator on every repository. Per finding: the `httpx` and `rdflib` pins were a template defect (the generator now declares `scion-sdk[mcp,integrity]` and nothing else; the validator was right); `scripts/bootstrap.sh` and the AGENTS.md agent-contract section were template defects (now generated, the section and the script follow the pipelines `agent-contract` check); the three pre-commit entries were a validator defect (it demanded the retired `connector-name`, `sdk-conformance` and `check-cli-help` entries, which pipelines now runs inside `connector-standard`; the validator now requires the pipelines repository at `rev: main` and its five reference hooks).
- D-7: Row R022 is implemented: `scaffold_readme.front_door_header` renders the header from the fleet name and `check_front_door` refuses README_HEADER_MISSING and README_HEADER_INCOMPLETE; both generators call it and `check` runs it. The generator never emitted `act(action=...)`; it now emits the current `act(op=...)` door shape so the shape is bound.
- D-8: The three derived roles are `operator`, `analyst` and `steward`. The steward is the writing role.
- D-9: The drafts are deterministic templates. A person or an agent improves a case in the hub's own data, where the same id wins.
- D-10: The command never edits a hand-written `connector_contracts.py`. It prints the entries, because a rewrite of hand-written code can lose a comment or an expression.
- D-12 (2026-12-21): The SDK derives the role prompts, the coverage table and the drafts at the wheel build and packs them. None is committed. One command prints every derived prompt for review, and the connector's page shows them. Reason: a generated file in a repository goes stale, and an SDK change must need no edit there.
- D-13 (2026-12-21): Confirmed: the writing role is `steward` (D-8), the drafts are templates (D-9), and the command prints contract entries and never edits a written contract (D-10).
- D-11: One builder exists, in this repository. The copy in universal-skills is removed after R015.6 lands.
- D-5: The model-evaluation harness (`evaluation.py`, `connections.py`, `example_evaluation.xml`) was not moved: it has no caller and no test, it needs the agents extra, and it evaluates an MCP server in general, not a connector build.
- D-8: Design of `SCION-CONNECTOR-BUILDER-R060`. Owner: `scion_sdk/connector_builder/operation_coverage.py` for the check and the system model of `SCION-CONNECTOR-CONTROL-R963.2` for the keys. Cohesion: the keeping time, the exclusions, the role and the claims of one system sit in one entry. Dependency direction: the builder reads SDK types and no SDK module imports the builder. Interface depth: four keys hide the cache, the coverage and the claims. Special cases: none, because one system and sixteen use one shape. State: only the kept answers in the process. Environment: offline with a local server.
- D-9: Sign-in, limits, missing settings, evidence and the proof with several systems have their rows in `SCION-CONNECTOR-CONTROL-R963` and `SCION-CONNECTOR-BUILDER-R063`. This group adds only what those rows do not hold.
- D-10: The effect of an operation keeps its one rule in SCION-CONNECTOR-BUILDER-R015 and SCION-CONNECTOR-CONTROL-R960. A read verb with a side effect is a declared exception of that rule.
- D-11: Gap sweep of this extension: crud: n/a: the group stores no records; consumers: `SCION-CONNECTOR-BUILDER-R063.3`; config: `SCION-CONNECTOR-BUILDER-R060.10`; docs: `SCION-CONNECTOR-BUILDER-R050`; observability: `SCION-CONNECTOR-CONTROL-R963.14`; security-privacy: `SCION-CONNECTOR-BUILDER-R060.5`; performance: `SCION-CONNECTOR-BUILDER-R060.5`; deploy: n/a: an SDK release carries it; non-goals: n/a: a connector never merges records of two sources.

- D-R061: The build backend is a distribution of its own with no dependency, not a module of the SDK. An SDK module would install the SDK in every isolated build and could not repair it.

## Old row to new row

| Old row (universal-skills) | New row (scion-sdk) |
|---|---|
| `US-CONNECTOR-BUILDER-R011` | `SCION-CONNECTOR-BUILDER-R011` |
| `US-CONNECTOR-BUILDER-R011.1` | `SCION-CONNECTOR-BUILDER-R011.1` |
| `US-CONNECTOR-BUILDER-R011.2` | `SCION-CONNECTOR-BUILDER-R011.2` |
| `US-CONNECTOR-BUILDER-R011.3` | `SCION-CONNECTOR-BUILDER-R011.3` |
| `US-CONNECTOR-BUILDER-R011.4` | `SCION-CONNECTOR-BUILDER-R011.4` |
| `US-CONNECTOR-BUILDER-R011.5` | `SCION-CONNECTOR-BUILDER-R011.5` |
| `US-CONNECTOR-BUILDER-R011.6` | `SCION-CONNECTOR-BUILDER-R011.6` |
| `US-CONNECTOR-BUILDER-R011.7` | `SCION-CONNECTOR-BUILDER-R011.7` |
| `US-CONNECTOR-BUILDER-R011.8` | `SCION-CONNECTOR-BUILDER-R011.8` |
| `US-CONNECTOR-BUILDER-R011.9` | `SCION-CONNECTOR-BUILDER-R011.9` |
| `US-CONNECTOR-BUILDER-R011.10` | `SCION-CONNECTOR-BUILDER-R011.10` |
| `US-CONNECTOR-BUILDER-R011.11` | `SCION-CONNECTOR-BUILDER-R011.11` |
| `US-CONNECTOR-BUILDER-R011.12` | `SCION-CONNECTOR-BUILDER-R011.12` |
| `US-CONNECTOR-BUILDER-R011.13` | `SCION-CONNECTOR-BUILDER-R011.13` |
| `US-CONNECTOR-BUILDER-R011.14` | `SCION-CONNECTOR-BUILDER-R011.14` |
| `US-CONNECTOR-BUILDER-R011.15` | `SCION-CONNECTOR-BUILDER-R011.15` |
| `US-CONNECTOR-BUILDER-R011.16` | `SCION-CONNECTOR-BUILDER-R011.16` |
| `US-CONNECTOR-BUILDER-R011.17` | `SCION-CONNECTOR-BUILDER-R011.17` |
| `US-CONNECTOR-BUILDER-R011.18` | `SCION-CONNECTOR-BUILDER-R011.18` |
| `US-CONNECTOR-BUILDER-R011.19` | `SCION-CONNECTOR-BUILDER-R011.19` |
| `US-CONNECTOR-BUILDER-R012` | `SCION-CONNECTOR-BUILDER-R012` |
| `US-CONNECTOR-BUILDER-R012.1` | `SCION-CONNECTOR-BUILDER-R012.1` |
| `US-CONNECTOR-BUILDER-R012.2` | `SCION-CONNECTOR-BUILDER-R012.2` |
| `US-CONNECTOR-BUILDER-R012.3` | `SCION-CONNECTOR-BUILDER-R012.3` |
| `US-CONNECTOR-BUILDER-R013` | `SCION-CONNECTOR-BUILDER-R013` |
| `US-CONNECTOR-BUILDER-R013.1` | `SCION-CONNECTOR-BUILDER-R013.1` |
| `US-CONNECTOR-BUILDER-R013.2` | `SCION-CONNECTOR-BUILDER-R013.2` |
| `US-CONNECTOR-BUILDER-R013.3` | `SCION-CONNECTOR-BUILDER-R013.3` |
| `US-CONNECTOR-BUILDER-R014` | `SCION-CONNECTOR-BUILDER-R014` |
| `US-CONNECTOR-BUILDER-R014.1` | `SCION-CONNECTOR-BUILDER-R014.1` |
| `US-CONNECTOR-BUILDER-R014.2` | `SCION-CONNECTOR-BUILDER-R014.2` |
| `US-CONNECTOR-BUILDER-R014.3` | `SCION-CONNECTOR-BUILDER-R014.3` |
| `US-CONNECTOR-BUILDER-R014.4` | `SCION-CONNECTOR-BUILDER-R014.4` |
| `US-CONNECTOR-BUILDER-R015` | `SCION-CONNECTOR-BUILDER-R015` |
| `US-CONNECTOR-BUILDER-R015.1` | `SCION-CONNECTOR-BUILDER-R015.1` |
| `US-CONNECTOR-BUILDER-R015.2` | `SCION-CONNECTOR-BUILDER-R015.2` |
| `US-CONNECTOR-BUILDER-R015.3` | `SCION-CONNECTOR-BUILDER-R015.3` |
| `US-CONNECTOR-BUILDER-R015.4` | `SCION-CONNECTOR-BUILDER-R015.4` |
| `US-CONNECTOR-BUILDER-R015.5` | `SCION-CONNECTOR-BUILDER-R015.5` |
| `US-CONNECTOR-BUILDER-R016` | `SCION-CONNECTOR-BUILDER-R016` |
| `US-CONNECTOR-BUILDER-R016.1` | `SCION-CONNECTOR-BUILDER-R016.1` |
| `US-CONNECTOR-BUILDER-R016.2` | `SCION-CONNECTOR-BUILDER-R016.2` |
| `US-CONNECTOR-BUILDER-R016.3` | `SCION-CONNECTOR-BUILDER-R016.3` |
| `US-CONNECTOR-BUILDER-R016.4` | `SCION-CONNECTOR-BUILDER-R016.4` |
| `US-CONNECTOR-BUILDER-R017` | `SCION-CONNECTOR-BUILDER-R017` |
| `US-CONNECTOR-BUILDER-R017.1` | `SCION-CONNECTOR-BUILDER-R017.1` |
| `US-CONNECTOR-BUILDER-R017.2` | `SCION-CONNECTOR-BUILDER-R017.2` |
| `US-CONNECTOR-BUILDER-R017.3` | `SCION-CONNECTOR-BUILDER-R017.3` |
| `US-CONNECTOR-BUILDER-R017.4` | `SCION-CONNECTOR-BUILDER-R017.4` |
| `US-CONNECTOR-BUILDER-R017.5` | `SCION-CONNECTOR-BUILDER-R017.5` |
| `US-CONNECTOR-BUILDER-R017.6` | `SCION-CONNECTOR-BUILDER-R017.6` |
| `US-CONNECTOR-BUILDER-R017.7` | `SCION-CONNECTOR-BUILDER-R017.7` |
| `US-CONNECTOR-BUILDER-R018` | `SCION-CONNECTOR-BUILDER-R018` |
| `US-CONNECTOR-BUILDER-R019` | `SCION-CONNECTOR-BUILDER-R019` |
| `US-CONNECTOR-BUILDER-R020` | `SCION-CONNECTOR-BUILDER-R020` |
| `US-CONNECTOR-BUILDER-R020.1` | `SCION-CONNECTOR-BUILDER-R020.1` |
| `US-CONNECTOR-BUILDER-R020.2` | `SCION-CONNECTOR-BUILDER-R020.2` |
| `US-CONNECTOR-BUILDER-R020.3` | `SCION-CONNECTOR-BUILDER-R020.3` |
| `US-CONNECTOR-BUILDER-R020.4` | `SCION-CONNECTOR-BUILDER-R020.4` |
| `US-CONNECTOR-BUILDER-R020.5` | `SCION-CONNECTOR-BUILDER-R020.5` |
| `US-CONNECTOR-BUILDER-R020.6` | `SCION-CONNECTOR-BUILDER-R020.6` |
| `US-CONNECTOR-BUILDER-R020.7` | `SCION-CONNECTOR-BUILDER-R020.7` |
| `US-CONNECTOR-BUILDER-R020.8` | `SCION-CONNECTOR-BUILDER-R020.8` |
| `US-CONNECTOR-BUILDER-R020.9` | `SCION-CONNECTOR-BUILDER-R020.9` |
| `US-CONNECTOR-BUILDER-R020.10` | `SCION-CONNECTOR-BUILDER-R020.10` |
| `US-CONNECTOR-BUILDER-R020.11` | `SCION-CONNECTOR-BUILDER-R020.11` |
| `US-CONNECTOR-BUILDER-R020.12` | `SCION-CONNECTOR-BUILDER-R020.12` |
| `US-CONNECTOR-BUILDER-R020.13` | `SCION-CONNECTOR-BUILDER-R020.13` |
| `US-CONNECTOR-BUILDER-R020.14` | `SCION-CONNECTOR-BUILDER-R020.14` |
| `US-CONNECTOR-BUILDER-R020.15` | `SCION-CONNECTOR-BUILDER-R020.15` |
| `US-CONNECTOR-BUILDER-R020.16` | `SCION-CONNECTOR-BUILDER-R020.16` |
| `US-CONNECTOR-BUILDER-R020.17` | `SCION-CONNECTOR-BUILDER-R020.17` |
| `US-CONNECTOR-BUILDER-R020.18` | `SCION-CONNECTOR-BUILDER-R020.18` |
| `US-CONNECTOR-BUILDER-R020.19` | `SCION-CONNECTOR-BUILDER-R020.19` |
| `US-CONNECTOR-BUILDER-R021` | `SCION-CONNECTOR-BUILDER-R021` |
| `US-CONNECTOR-BUILDER-R022` | `SCION-CONNECTOR-BUILDER-R022` |
| `US-CONNECTOR-BUILDER-R023` | `SCION-CONNECTOR-BUILDER-R023` |
| `US-CONNECTOR-BUILDER-R024` | `SCION-CONNECTOR-BUILDER-R024` |
| `US-CONNECTOR-BUILDER-R025` | `SCION-CONNECTOR-BUILDER-R025` |
| `US-CONNECTOR-BUILDER-R026` | `SCION-CONNECTOR-BUILDER-R026` |
| `US-CONNECTOR-BUILDER-R027` | `SCION-CONNECTOR-BUILDER-R027` |
| `US-CONNECTOR-BUILDER-R028` | `SCION-CONNECTOR-BUILDER-R028` |
| `US-CONNECTOR-BUILDER-R029` | `SCION-CONNECTOR-BUILDER-R029` |
| `US-CONNECTOR-BUILDER-R030` | `SCION-CONNECTOR-BUILDER-R030` |
| `US-CONNECTOR-BUILDER-R031` | `SCION-CONNECTOR-BUILDER-R031` |
| `US-CONNECTOR-BUILDER-R032` | `SCION-CONNECTOR-BUILDER-R032` |
| `US-CONNECTOR-BUILDER-R033` | `SCION-CONNECTOR-BUILDER-R033` |
| `US-CONNECTOR-BUILDER-R034` | `SCION-CONNECTOR-BUILDER-R034` |
| `US-CONNECTOR-BUILDER-R035` | `SCION-CONNECTOR-BUILDER-R035` |
| `US-CONNECTOR-BUILDER-R036` | `SCION-CONNECTOR-BUILDER-R036` |
| `US-CONNECTOR-BUILDER-R037` | `SCION-CONNECTOR-BUILDER-R037` |

## Review

- Author: connector-builder move agent
- Reviewer: none yet; rows R011 to R037 are unchanged from the former spec and rows R040 to R045 await an independent reviewer
