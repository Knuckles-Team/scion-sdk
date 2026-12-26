# Seam: served effect declarations read by the connector-effects gate

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.2
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.3
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.7
Consumer: pipelines PIPE-GATES-R133.1
Consumer: pipelines PIPE-GATES-R133.2
Consumer: pipelines PIPE-GATES-R133.3
Consumer: pipelines PIPE-GATES-R133.4
Consumer: pipelines PIPE-GATES-R135

## Wire shape

The gate calls `scion_sdk.connector.build_server(<package>)` in the interpreter of the connector and contacts no upstream. It reads two things. First, the annotations and the `effect` metadata of each served tool: a GET, HEAD or OPTIONS operation is served `readOnlyHint` true and `destructiveHint` false; a POST, PUT, PATCH or DELETE operation is served `readOnlyHint` false and `destructiveHint` true. Second, `scion_sdk.mcp.declared_effects.declared_effects(package)`, a mapping of served tool name to `read`, `write` or `destructive`. The mapping joins the `EFFECTS` table of hand-written tools and the operations that the declaration file admits as `read`; the two sets are disjoint. The gate admits a POST read only through this mapping.

A tool can carry `effect_unresolved: true` with a reason code. Its hints are those of a destructive tool, and the gate never counts it as a read.

## Refusal codes

- `EFFECT_VERB_UNRESOLVED`: the connector has a declaration file, and one or more operations have an unknown verb and no declared effect. The server starts and marks them; only the check and the gate refuse. The error lists each tool, client method and call that was not followed. The gate prints the list and fails CI.
- `EFFECT_VERB_CONTRADICTED`: one statement of the connector says read and another says write. The write counts. The server starts and serves the tool as a destructive one, with this code in `effect_unresolved_reason`. `scion-connector check` refuses the connector.
- `EFFECT_GRAPHQL_DOCUMENT`: a stated read goes to the address of a GraphQL server. No entry of `EFFECTS` makes it a read. A fixed document states `QUERY /graphql`, and `graphql_effect` judges the document of a caller.
- `EFFECT_DECLARED_BELOW_VERB`: `EFFECTS` states less than the stated verb, or a read for an operation whose caller chooses the verb. The tool is served and refused in the same way.
- The four codes of `SCION-CONNECTOR-CONTROL-R960.2`: the declared exceptions are not valid. The gate reports them as `EFFECT_DECLARATION_INVALID` with the SDK code in the text.
- `POST_READ_UNDECLARED`: a POST is served as a read without an entry.

## Authoritative types

`declared_effects` and `EFFECT_VALUES` in [`scion_sdk/mcp/declared_effects.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/scion_sdk/mcp/declared_effects.py). `scion_sdk/mcp/method_tools.py` names the codes of a wrong statement. The credential and secrets word lists are those of the gate, [`pipelines_hooks/connector/effects.py`](https://github.com/Knuckles-Team/pipelines/blob/main/pipelines_hooks/connector/effects.py); the SDK mirrors them.

## Test vectors

The provider vectors are the planned tests of `SCION-CONNECTOR-CONTROL-R960.2` in `tests/test_effect_table.py`, of `SCION-CONNECTOR-CONTROL-R960.3` in `tests/test_credential_reads.py` and of `SCION-CONNECTOR-CONTROL-R960.7` in `tests/connector_builder/test_verb_trace.py`. The consumer vectors are in the gate's own `tests/hooks/test_connector_effects.py`.
