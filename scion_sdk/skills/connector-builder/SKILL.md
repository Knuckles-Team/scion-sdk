---
name: connector-builder
description: >-
  Build a tested MCP connector for an external system: a REST API or a
  command-line tool. Use when asked to connect to, wrap or add a connector for a
  system, to start one from an OpenAPI document, or to update a generated
  connector from its brief. Not for using an existing connector (use
  using-arbora) and not for building a skill or agent.
---

# Connector builder

Goal: from "connect to X" to a generated, tested connector in one pass. The
`scion-connector` command of `scion-sdk[builder]` does the generating; it writes
the whole repository, its tests and its specs from one brief, against the SDK
release that runs it. Never hand-write what it generates.

## Steps

1. **Find the source.** Look for the system's OpenAPI document first, then its
   API documentation. A command-line tool is its `--help` and its documented
   arguments. Record the URL you used. With none of these, stop and ask.
2. **Search for overlap.** `uvx --from "scion-sdk[builder]" scion-connector name <name>-connector`
   checks the name against the package index and the organization. The overlap
   search over the published fleet manifest runs inside step 4: a connector that
   already serves the system refuses with `OVERLAP_COVERED` and names it. Then
   extend that connector instead of creating another.
3. **Draft the brief.** For an OpenAPI 3 document:
   `uvx --from "scion-sdk[builder]" scion-connector brief --openapi <url or file> -o brief.yml`.
   For anything else write `brief.yml` by hand; the format and a complete REST
   and CLI example are in `reference/brief.md`. The draft picks the join partners
   by word overlap; read the joins and the record class and fix them.
4. **Generate.** `uvx --from "scion-sdk[builder]" scion-connector new brief.yml --output-dir <dir>`.
   A refusal prints a stable code and the schema path; fix the brief and run
   again (`reference/failure_recovery.md`). Nothing is written on a refusal.
5. **Declare what it provides.** `<package>/connector_declaration.py` holds the
   typed `DECLARATION`. The generated one says `provides_nothing`, which is a
   decision, not an omission. A capability is something the core asks a connector
   for (for example a service the core can call); claim it with a
   `CapabilityClaim` naming the tool and mapping the core parameters to the
   tool's. Choose one only when a tool really does that. A sensitive capability
   (it changes access or spends money) must stay unclaimed until the operator
   chooses it. The generated test certifies the served declaration. The same
   file holds `PROFILE`, the sentence, three questions, example call, purposes
   and settings the README is rendered from; edit it, then run
   `scion-connector readme --write`. Every served tool needs a declared effect.
   Then read the goal of each agent in `<package>/prompts/`. A goal says what a
   person gets and on which records: "Find a part by its number and say where it is
   stored and how many are left." Write it from the tools and the record types of
   that agent. "Use the tools safely" or "Keep every record accurate" fits every
   connector, so the check refuses it, and it refuses a goal that two agents share.
   Run `scion-connector links .` and read each proposed link to another system. Add
   the edge to its source in `<package>/connector_sources.py` when a real value shows
   that the field holds the key. The command says why when there is no link.
6. **Test.** In the generated repository run `uv run --all-extras pytest` and
   `uvx --from "scion-sdk[builder]" --with "pipelines-hooks @
   git+https://github.com/Knuckles-Team/pipelines@main" scion-connector check .`;
   both must pass with nothing skipped. `check` also runs the repository's tests
   and the fleet effect gate. Start it with `uv run <fleet>-connector --transport stdio`;
   an MCP client lists the tools it serves.
7. **Call every read tool once for real,** before the first release. Build the wheel,
   install it in an empty environment, set only what the README says, and call each
   read tool with only its required arguments. Call the real system when it needs no
   key; otherwise answer from a recorded reply. An error, an empty answer or an answer
   that is far too large is a fault of the connector. Mocked tests do not find it.
8. **Show the person what needs approval,** and do not push, publish or create
   credentials yourself: the connector name; the record classes and joins; every
   tool that writes or deletes (the generated spec lists them); the environment
   variables that hold credentials; and the fleet connectors it joins.

Update an existing connector by editing its `connector/brief.yml` and running
`scion-connector regenerate <repo>`; hand-filed spec rows are kept.

## Reference

- `reference/brief.md`: the brief format.
- `reference/failure_recovery.md`: each refusal code and its cure.
- `reference/connector_build.md`: what every part of the generated tree is.
- `reference/contracts.md`: what a connector must preserve.
- `reference/openapi_bootstrap.md`, `reference/openapi_readiness.md`: native OpenAPI conversion and publication.
