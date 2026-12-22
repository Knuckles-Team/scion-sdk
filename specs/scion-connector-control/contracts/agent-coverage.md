# Seam: agent coverage

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R961.5
Consumer: pipelines PIPE-GATES-R134.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R961.8
Consumer: pipelines PIPE-GATES-R134
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R961.6
Consumer: arbora ARBORA-FLEET-R137.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R961.9
Consumer: arbora ARBORA-FLEET-R137.2

## Wire shape

The file `<package>/prompts/derived/_coverage.json` of the wheel and the resource `connector://agents` hold one document:

```json
{"agents":[{"kind":"business-role","name":"demo-steward","business_role":"steward","read_only":false,"source":"derived","sha256":"<64 hex>"}],
 "coverage_version":1,
 "tools":[{"tool":"demo_update_item","effect":"destructive","group":"items","agents":["demo-operator","demo-steward"],"acts":"demo-steward"}]}
```

A condensed tool adds `actions`, a map from action to effect. `acts` is null for a tool whose effect is read. The resource adds `recorded_sha256`, the digest of the packed file or null. The digest is the SHA-256 of the canonical JSON (sorted keys, compact separators, UTF-8, no trailing newline). The declaration `connector://resources` carries `surfaces.agents` as `{count, sha256}` of the live table.

The pack's contracts document states the same as facts (`SCION-CONNECTOR-CONTROL-R961.9`):

```turtle
u:prompt:demo-steward sc:usesTool u:tool:demo_update_item ; sc:actsWithTool u:tool:demo_update_item .
u:coverage:agents a sc:AgentCoverage ; sc:coverageDigest "<64 hex>" ; sc:recordedDigest "<64 hex>" .
```

## Refusal codes

The loader raises `AGENT_COVERAGE_UNREADABLE`, `AGENT_COVERAGE_SCHEMA_INVALID` or `AGENT_COVERAGE_VERSION_UNSUPPORTED`. The findings are `TOOL_WITHOUT_AGENT`, `AGENT_TOOL_UNSERVED`, `AGENT_ROLE_UNDECLARED`, `ANALYST_HOLDS_WRITE`, `AGENT_WITHOUT_TOOLS`, `TOOL_WITHOUT_ACTING_AGENT`, `ACTING_AGENT_CONFLICT`, `AGENT_APPROVAL_MISSING` and `AGENT_APPROVAL_STALE`. A consumer prints them unchanged.

## Authoritative types

`AgentCoverage`, `ToolCoverage` and `AgentEntry` in `scion_sdk/surface_contracts/coverage.py` (new). A consumer holds no copy of the rules: it calls the functions in the connector's own interpreter or reads the served resource.

## Test vectors

`tests/test_agent_coverage.py::test_two_runs_on_one_surface_write_identical_bytes` and `tests/test_agent_coverage_served.py::test_the_declaration_carries_the_live_agents_digest` hold the producer vectors.
