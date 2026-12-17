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
- Channel declaration (`scion_sdk/channel/spec.py`, SCION-CONNECTOR-CONTROL-R945.1): frozen `ChannelSpec` listed under `channels` in `connector://resources`. It is built from server code at read time and stored nowhere.
- Channel session (`scion_sdk/channel/session.py`, SCION-CONNECTOR-CONTROL-R945.2): in-memory `ChannelSession` with a replay ring and a queue of 256 frames. A restart ends every session.

## State machine: channel-session

Owner: `session_transition` in `scion_sdk/channel/session.py` (SCION-CONNECTOR-CONTROL-R945.2). Stored field: the in-memory `ChannelSession.state`.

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
