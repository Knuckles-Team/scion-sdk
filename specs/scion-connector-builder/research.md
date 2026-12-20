# SCION-CONNECTOR-BUILDER — Research

## Grounding

- Command: `scion_sdk/connector_builder/cli.py` (`main`) parses the subcommands and calls `scaffold_connector.main`. Rows SCION-CONNECTOR-BUILDER-R040.
- Generator: `scion_sdk/connector_builder/scaffold_brief.py` (`scaffold`) renders a validated brief into the repository. Rows SCION-CONNECTOR-BUILDER-R020.
- SDK range: `scion_sdk/connector_builder/sdk_pin.py` (`sdk_pin`) reads `scion_sdk.version.__version__`. Row SCION-CONNECTOR-BUILDER-R043.
- Overlap search: `scion_sdk/connector_builder/scaffold_overlap.py` (`require_free`) reads the manifest `_manifest_text` returns. Row SCION-CONNECTOR-BUILDER-R041.
- Brief draft: `scion_sdk/connector_builder/brief_draft.py` (`draft`) extracts the operations with `api_surface.extract_openapi`. Row SCION-CONNECTOR-BUILDER-R042.
- Extra: `pyproject.toml` declares `builder` and the script `scion-connector`. Rows SCION-CONNECTOR-BUILDER-R040 and R044.
- Skill: `scion_sdk/skills/connector-builder/SKILL.md` tells an agent the six steps from a system name to a tested connector.
- Store: none; the generator writes files under the output directory and `uv.lock` through `uv`.

## Assumptions

- A-1: The builder is installed on demand with `uvx --from "scion-sdk[builder]" scion-connector`. Status: decided D-1. Decision: its dependencies sit in an extra and the base install gains none.
- A-2: A person outside the workspace has no workspace manifest. Status: decided D-2. Decision: the overlap search reads the published fleet manifest when `--workspace` is not given.
- A-3: The SDK that runs the builder is the SDK the connector needs. Status: decided D-3. Decision: the range is read from the installed release, never typed.
- A-4: No GraphQL schema reader and no command-line help reader exist in the builder. Status: resolved-by-fact `scion_sdk/connector_builder/api_surface.py:211` (`extract_openapi` reads OpenAPI 3 only). Decision: row SCION-CONNECTOR-BUILDER-R042 drafts from OpenAPI 3 only and says so.

## Gap sweep

- crud: n/a: the builder stores no records; it writes a file tree
- consumers: SCION-CONNECTOR-BUILDER-R040
- config: SCION-CONNECTOR-BUILDER-R041
- docs: SCION-CONNECTOR-BUILDER-R040
- observability: n/a: the command prints its result and its refusals; it adds no trace event
- security-privacy: SCION-CONNECTOR-BUILDER-R041
- performance: n/a: generation is bounded by the brief size and the 300-line contracts cap
- deploy: SCION-CONNECTOR-BUILDER-R044
- non-goals: n/a: this spec does not publish a generated connector; the connector's repository owns its release

## Contradictions

- same-repo: C-2, C-3
- C-3: Row `SCION-CONNECTOR-BUILDER-R022` stated the README front-door header and two refusal codes, and the former spec cited tests that never existed. Resolution: decided D-7 (emitted and bound).
- C-2: `check_connector_contract` reported findings on a tree the brief generator wrote. Resolution: decided D-6 (templates fixed; one validator rewritten).
- cross-repo-index: `US-CONNECTOR-BUILDER-` rows no longer exist in universal-skills; pipelines references moved to `SCION-CONNECTOR-BUILDER-`
- constitution: none found against the SDK constitution
- ecosystem-boundaries: the routing table named universal-skills as owner of the connector scaffold; it names scion-sdk after this move

## Alternatives

- Keep the builder in universal-skills and pin the SDK there. Rejected: its output must match exactly one SDK version, so the SDK owns it.
- A second package for the builder. Rejected: an extra of the SDK costs nothing at run time and cannot drift from it.
- Draft the joins from nothing and require the person to fill them. Rejected: the one-command route would then stop at a refusal.

## Decisions

- D-1: The builder is the optional extra `builder`; the base dependencies are unchanged.
- D-2: The overlap search is never skipped: it reads the published fleet manifest or refuses.
- D-3: `sdk_pin.sdk_pin` is the only place that derives the range.
- D-4: Rows moved with their numbers unchanged under the prefix `SCION-CONNECTOR-BUILDER`; the table below is the old-to-new map.
- D-6: `check` runs every validator on every repository. Per finding: the `httpx` and `rdflib` pins were a template defect (the generator now declares `scion-sdk[mcp,integrity]` and nothing else; the validator was right); `scripts/bootstrap.sh` and the AGENTS.md agent-contract section were template defects (now generated, the section and the script follow the pipelines `agent-contract` check); the three pre-commit entries were a validator defect (it demanded the retired `connector-name`, `sdk-conformance` and `check-cli-help` entries, which pipelines now runs inside `connector-standard`; the validator now requires the pipelines repository at `rev: main` and its five reference hooks).
- D-7: Row R022 is implemented: `scaffold_readme.front_door_header` renders the header from the fleet name and `check_front_door` refuses README_HEADER_MISSING and README_HEADER_INCOMPLETE; both generators call it and `check` runs it. The generator never emitted `act(action=...)`; it now emits the current `act(op=...)` door shape so the shape is bound.
- D-5: The model-evaluation harness (`evaluation.py`, `connections.py`, `example_evaluation.xml`) was not moved: it has no caller and no test, it needs the agents extra, and it evaluates an MCP server in general, not a connector build.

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
