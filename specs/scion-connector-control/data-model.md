# SCION-CONNECTOR-CONTROL data model

This spec adds no new persisted type. Its rows describe the following in-memory shapes, all in existing modules.

- Risk class map (`scion_sdk/mcp/action_split.py`): a connector declares a risk class by tool name or per action. `split_tool_classes` returns the class of each split `<tool>_<action>` name: its own action's class, else its parent's single class. A parent listed as read-only passes only to an action whose verb reads.
- Unclassified set (`unclassified_tools`): every split name that gets no class. `assert_tools_classified` raises `Unclassified MCP tools prevent startup` while this set is not empty (SCION-CONNECTOR-CONTROL-R020.5).
- Tool surface (`scion_sdk/mcp/_tool_surface_actions.py`, `_tool_surface_base.py`): the registered tool names that the risk class map is checked against.
- Upstream declaration (`scion_sdk/mcp/upstreams/model.py`, SCION-CONNECTOR-CONTROL-R914.1): frozen `UpstreamDecl`, `SandboxRoots` and `BridgeDecl`. A connector declares them in code on `Connector.upstreams`, and an operator overlay file merges by name. No upstream declaration is persisted by the SDK.
- Upstream status (`scion_sdk/mcp/upstreams/model.py`, SCION-CONNECTOR-CONTROL-R914.9): `UpstreamStatus` is in memory and is rebuilt from the live upstream. It holds error codes and never upstream error text.
- Surface declaration (`scion_sdk/surface_contracts/__init__.py`, SCION-CONNECTOR-CONTROL-R916.2): frozen `Refusal`, `ToolStep`, `ToolUseContract`, `SurfaceLink`, `DataLocation`, `BusinessRole` and `SurfaceDeclaration`. A connector declares them in `connector_contracts.py`; the SDK persists none.
- Surface vocabulary (`scion_sdk/ontology/surface_contract.ttl`, SCION-CONNECTOR-CONTROL-R916.1): the ontology classes `sc:ToolUseContract`, `sc:ToolStep`, `sc:Refusal`, `sc:DataLocation` and `sc:BusinessRole`, each a subclass of a core class.
- Prompt agent definition (SCION-CONNECTOR-CONTROL-R916.8): the `agent` object of a prompt JSON, carried in the served prompt meta.
- Upstream tool (SCION-CONNECTOR-CONTROL-R916.9): `UpstreamTool(upstream, tool, description, input_schema, destructive)`, served as `<upstream>_<tool>`; bound in the `UPSTREAM_TOOLS` tuple of `connector_contracts.py`.
- Connector lifecycle (`scion_sdk/connector_lifecycle.py`, SCION-CONNECTOR-CONTROL-R917.1): `LifecycleState` (`Unconfigured`, `CredentialsPending`, `Warming`, `Ready`, `Degraded`, `Backoff`, `Stopped`), `LifecycleEvent` and the edge table. `ConnectorHealth.lifecycle_state` in `scion_sdk/runner/health_state.py` is the one stored field; `ready` is derived from it and `consecutive_failures` is a data counter. The SDK persists nothing. `LifecycleTransitionRefused{machine, from_state, event, reason}` carries the code `LIFECYCLE_TRANSITION_REFUSED`.
- Circuit breaker (`scion_sdk/resilience.py`, SCION-CONNECTOR-CONTROL-R918.1): `CircuitBreaker` with the one field `state: BreakerState` (`Closed`, `Open`, `HalfOpen`), in memory. `BreakerTransitionRefused{machine, from_state, event}` carries the code `BREAKER_TRANSITION_REFUSED`.
- Effect exception table (`scion_sdk/mcp/effect_table.py`, SCION-CONNECTOR-CONTROL-R960.2, new): `EffectTable{table_version, sdk_version, entries}` and `EffectEntry{operation, effect, why, test, output_model}`, read from `<package>/effect_table.yml`. The file is data in the connector wheel; the SDK stores nothing.
- Agent coverage (`scion_sdk/surface_contracts/coverage.py`, SCION-CONNECTOR-CONTROL-R961.1, new): frozen `AgentCoverage{coverage_version, tools, agents}`, `ToolCoverage{tool, effect, group, actions, agents, acts}` and `AgentEntry{name, kind, business_role, read_only, source, sha256}`. The packed form is `<package>/prompts/derived/_coverage.json`, which is in the wheel and never in the repository; the served form is `connector://agents`. The table has no state machine: it is recomputed, never edited. In the ontology the existing predicate `sc:usesTool` carries each listed tool, and the new predicate `sc:actsWithTool` carries the acting agent (SCION-CONNECTOR-CONTROL-R961.9). Both roll up to core properties. `sc:ToolAction` is one gated action of a condensed tool. `sc:AgentCoverage` holds the live and the packed digest.
- Channel declaration (`scion_sdk/channel/spec.py`, SCION-CONNECTOR-CONTROL-R962.1): frozen `ChannelSpec` listed under `channels` in `connector://resources`. It is built from server code at read time and stored nowhere.
- Channel session (`scion_sdk/channel/session.py`, SCION-CONNECTOR-CONTROL-R962.2): in-memory `ChannelSession` with a replay ring and a queue of 256 frames. A restart ends every session.

## State machine: channel-session

Owner: `session_transition` in `scion_sdk/channel/session.py` (SCION-CONNECTOR-CONTROL-R962.2). Stored field: the in-memory `ChannelSession.state`.

| From | Event | To |
|---|---|---|
| Opening | Attached | Open |
| Opening | AdmitFailed | Closed |
| Open | ConnectionLost | Detached |
| Open | IdleTimeout | Closed |
| Open | CloseRequested | Closed |
| Detached | Resumed | Open |
| Detached | IdleTimeout | Closed |
| Detached | ReplayExpired | Closed |
| Detached | CloseRequested | Closed |

Initial: Opening
Terminal: Closed
Refusal: CHANNEL_STATE_ILLEGAL
Illegal pairs: Opening+ConnectionLost, Opening+Resumed, Opening+IdleTimeout, Opening+CloseRequested, Open+Attached, Open+Resumed, Open+ReplayExpired, Detached+Attached, Detached+ConnectionLost, Closed+any event

A `Resumed` event from a sequence number outside the ring is a `ReplayExpired` event and refuses `CHANNEL_RESUME_EXPIRED` to the client.
