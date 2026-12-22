# SCION-CONNECTOR-BUILDER — The connector builder builds connectors on SDK components

Part: sdk.builder — Connector builder

Owner: scion-sdk. Cross-repo IDs: `SCION-CONNECTOR-CONTROL-R019.1`, `SCION-CONNECTOR-CONTROL-R028.4`, `SCION-QUALITY-RELEASE-R005.1`, `SCION-SOURCE-INGEST-R004.29`, `SCION-CONNECTOR-CONTROL-R916.2`, `SCION-CONNECTOR-CONTROL-R916.5`, `SCION-CONNECTOR-CONTROL-R916.7`, `SCION-CONNECTOR-CONTROL-R916.8`, `PIPE-GATES-R014`.

References: [SCION-CENTRALIZED-CAPABILITIES](https://github.com/Knuckles-Team/scion-sdk/blob/main/specs/centralized-capabilities/spec.md)

## Purpose and user stories

A person or an agent runs `scion-connector` to start a connector. The generated connector holds only what is specific to one external system and uses SDK components for the server, tests, version lookup and auth. The shared pipelines own gates, container files and release.

## User scenarios and testing

### User Story 1 - Start a connector from the scaffold (Priority: P1)

A maintainer runs the scaffold for a new external system and gets a connector that holds only what is specific to that system, so that the SDK and pipelines own everything shared.

**Acceptance scenarios**

1. Given a fleet name, When the maintainer runs the scaffold, Then it writes exactly the minimal connector tree and none of the SDK-owned or pipelines-owned files.
2. Given the same fleet name, When the maintainer runs the scaffold twice in clean directories, Then the two trees are byte-identical.
3. Given a file that already exists in the output directory, When the scaffold runs, Then it leaves that file unchanged.

### User Story 2 - Pass the shared gates on the first push (Priority: P1)

A maintainer pushes the generated connector and the shared gates pass without edits.

**Acceptance scenarios**

1. Given a generated connector, When the connector-name and connector-standard gates run, Then they pass.
2. Given the generated ontology, When the ontology graph check runs against the core ontology, Then it raises no finding.
3. Given the generated package, When the SDK conformance plugin runs, Then it passes.

### User Story 3 - Serve one tool per API operation (Priority: P2)

A client of the generated connector sees one MCP tool per API operation with a risk class that follows the verb.

**Acceptance scenarios**

1. Given the generated `Api` class, When the SDK serves it, Then each public method is one tool and none takes an `action` or `params_json` argument.

### User Story 4 - Complete surface and agent definitions from day one (Priority: P1)

A maintainer generates or completes a connector and gets tool-use contracts, links, data locations and agent-definition prompts, so that arbora can build agents from it and the surface gate passes.

**Acceptance scenarios**

1. **Given** a fleet name, **When** the scaffold runs, **Then** `connector_contracts.py` names only generated tools, prompts, skills and classes.
2. **Given** an existing connector without prompts, skills or contracts, **When** `complete` runs, **Then** it adds them, and a second run changes nothing.
3. **Given** a generated prompt, **When** it is read, **Then** it is an operator or business-role agent definition linked to its tools and skills.

### User Story 5 - Generate the tools from an API description (Priority: P1)

A maintainer points the scaffold at an OpenAPI document and gets a connector with one tool per operation, so that nobody hand-writes the client or the contracts.

**Acceptance scenarios**

1. **Given** an OpenAPI 3 document, **When** the maintainer runs the scaffold with `--openapi`, **Then** the `Api` class holds one method per operation and the connector serves one tool each.
2. **Given** a destructive operation, **When** the connector serves it, **Then** it carries the destructive annotation and asks for confirmation.
3. **Given** the optional upstream switch is off, **When** the connector starts, **Then** it serves its API tools alone.

### User Story 6 - Start at the fleet standard (Priority: P1)

A maintainer generates a connector and gets the files and content the fleet converges on, so that the first push passes CI and the spec gates without hand edits.

**Acceptance scenarios**

1. Given a fleet name, When the maintainer runs the scaffold, Then the tree carries one connector workflow, a licence, `pytest.ini`, the `test` extra and the standard README.
2. Given a generated connector, When the pipelines spec gate runs, Then only the pending reviewer is reported.
3. Given a generated tool that takes an id, When it is called with an empty id, Then it refuses with `NOT_FOUND` before any request.

### User Story 7 - Every tool has an agent and a use case (Priority: P1)

A maintainer declares several systems with unlike sign-ins and gets one tested connector.
A maintainer builds or regenerates a connector and gets an agent for every tool and a draft use case for every tool group, so that a person can use the whole connector from the first release.

**Acceptance scenarios**

1. Given a repeated read, When the system allows keeping an answer, Then the kept answer returns with its reading time (`SCION-CONNECTOR-BUILDER-R060.5`).
2. Given a system without settings, When the host reads the connector, Then that system claims no capability (`SCION-CONNECTOR-BUILDER-R060.10`).
3. Given an operation that is neither served nor excluded, When `check` runs, Then it fails and names the operation (`SCION-CONNECTOR-BUILDER-R060.9`).
1. **Given** a brief with reads and writes, **When** the maintainer runs `new`, **Then** the connector has an operator, a read-only analyst and a steward, and every served tool is in at least one of them.
2. **Given** a connector that gained a tool, **When** its next wheel is built, **Then** the packed prompts list the tool and the repository did not change.
3. **Given** a written prompt with the name of a derived role, **When** the wheel is built, **Then** the wheel holds the written one only.
4. **Given** a group with a tool that changes something, **When** the drafts are written, **Then** one case holds an act step with its agent and its approval.

### User Story 7 - Join several systems of one subject in one connector (Priority: P1)
## Edge Cases

- A connector with only reads has no steward, and one with only writes has no analyst.
- A mounted upstream that adds a tool at run time shows a changed digest; the next run of the command covers the tool.

- `complete` never overwrites a file; an `owl:imports` of the core ontology yields a printed suggestion only.
- A wrapped connector declares its contracts over the registry tools it always serves.

- A fleet name with a trailing `-mcp` or mixed case maps to one package and display name.
- A document with a duplicate operation name, an external `$ref` or an `action` argument refuses with a typed code and writes nothing.
- An existing output directory with some generated files keeps those files and writes only the missing ones.
- A generated connector never imports `requests` or `httpx` and never disables TLS verification.
- A connector whose systems all lack their settings starts and claims no capability (`SCION-CONNECTOR-BUILDER-R060.10`).

## Assumptions

- The generated dependency is the installed SDK release as its floor and its next minor line as the cap (`SCION-CONNECTOR-BUILDER-R043`).
- The pipelines gates and the core ontology revision are fetched by the tests and need no local checkout.
- Existing connectors are migrated by their own repositories, not by this scaffold.

## Functional requirements

- **FR-001**: A built or regenerated connector has an agent for every tool. Rows: SCION-CONNECTOR-BUILDER-R048, SCION-CONNECTOR-BUILDER-R048.1, SCION-CONNECTOR-BUILDER-R048.2, SCION-CONNECTOR-BUILDER-R048.3, SCION-CONNECTOR-BUILDER-R048.8, SCION-CONNECTOR-BUILDER-R048.9.
- **FR-002**: Every tool group has a draft use case with real steps, agents and approvals. Rows: SCION-CONNECTOR-BUILDER-R048.4, SCION-CONNECTOR-BUILDER-R048.5, SCION-CONNECTOR-BUILDER-R048.6.
- **FR-003**: The skill leads an agent to a covered connector. Rows: SCION-CONNECTOR-BUILDER-R048.7.

## Success criteria

- **SC-001**: A connector built from a brief has 0 tools with no agent, 0 groups with no draft and 0 hand edits. Rows: SCION-CONNECTOR-BUILDER-R048.

## Requirements and acceptance

The rows are in [requirements.md](requirements.md). The proving tests are in [test-spec.md](test-spec.md).

## Why this spec lives here

The builder moved from the skill catalog to this repository: its output must match one SDK version exactly and it is tied to this ecosystem, so the SDK owns it. The search covered `specs/` of this repository; `SCION-CONNECTOR-CONTROL` owns the connector contracts the builder renders and none owns the builder itself. Every row of the former spec moved here under the prefix `SCION-CONNECTOR-BUILDER` with its number unchanged; [research.md](research.md) keeps the old-to-new table.

## Scope and interfaces

In scope: `scion_sdk/connector_builder/` (the package and the `scion-connector` command), `scion_sdk/skills/connector-builder/` (the skill that tells an agent how to use it) and the optional extra `builder`.

Out of scope: the SDK capabilities themselves (SDK owns them), the pipelines hook bodies (pipelines owns them), and migrating existing connectors (each connector repository owns its own fix).
