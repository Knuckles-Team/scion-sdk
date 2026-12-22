# Seam: served effect declarations read by the connector-effects gate

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.2
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R960.3
Consumer: pipelines PIPE-GATES-R133.1
Consumer: pipelines PIPE-GATES-R133.2
Consumer: pipelines PIPE-GATES-R133.3
Consumer: pipelines PIPE-GATES-R133.4

## Wire shape

The gate builds the connector's server with `scion_sdk.connector.build_server` in the connector's own interpreter and reads two things. First, the annotations of each served tool: a GET, HEAD or OPTIONS operation is served `readOnlyHint` true and `destructiveHint` false; a POST, PUT, PATCH or DELETE operation is served `readOnlyHint` false and `destructiveHint` true. Second, `scion_sdk.mcp.declared_effects.declared_effects(package)`, a mapping of served tool name to `read`, `write` or `destructive`. The mapping joins the hand-written `EFFECTS` table and the operations that `effect_table.yml` admits as `read`; the two sets are disjoint. The gate admits a POST read only through this mapping and needs no knowledge of the table file.

## Refusal codes

SDK side, raised by the table loader: the eight codes of `SCION-CONNECTOR-CONTROL-R960.2`. The gate reports a loader failure as `EFFECT_DECLARATION_INVALID`, a POST served as a read without an entry as `POST_READ_UNDECLARED`, and a hollow model as `HOLLOW_READ_MODEL`, which is also the loader's code for the same defect.

## Authoritative types

`declared_effects` and `EFFECT_VALUES` in [`scion_sdk/mcp/declared_effects.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/scion_sdk/mcp/declared_effects.py). The credential and secrets word lists are the gate's (`pipelines_hooks/connector/effects.py`); the SDK mirrors them.

## Test vectors

The provider vectors are the planned tests of `SCION-CONNECTOR-CONTROL-R960.2` in `tests/test_effect_table.py` and of `SCION-CONNECTOR-CONTROL-R960.3` in `tests/test_credential_reads.py`. The consumer vectors are in the gate's own `tests/hooks/test_connector_effects.py`.
