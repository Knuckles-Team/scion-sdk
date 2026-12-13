# Condensed surface census seam with the connector api-parity gate

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R940.3
Consumer: pipelines PIPE-VALIDATION-R001.12.1

## Wire shape

The served server of a connector carries its condensed surface census: for every served condensed tool, the tool name, its resource name, its `method` enum, its `action` enum (when it has actions) and the layer-1 client methods the tool serves, each as `(method, path, operation_id)`. `scion_sdk.mcp.condensed_surface.condensed_census(mcp)` reads the census from a built server; the census is a plain dict, JSON-ready, with no SDK type on the wire. The pipelines served-tools probe reads the census beside the tool names and input properties; a server that carries no census (a connector on an older SDK) reports no mapping and the gate falls back to name matching.

## Refusal codes

`CONNECTOR_OPERATION_PATH_MISSING` — a client operation whose path is unknown refuses registration; the refusal names the method. `SURFACE_REACHABILITY` — a (tool, method[, action]) key served twice, or an upstream operation no condensed tool serves, refuses the census; the refusal names each offender.

## Authoritative types

[`scion_sdk/mcp/condensed_surface.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/scion_sdk/mcp/condensed_surface.py) defines `Operation`, `CondensedTool`, `group_operations`, `surface_census` and `condensed_census`.

## Test vectors

[`tests/test_condensed_surface.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/tests/test_condensed_surface.py) holds the fixture operations, the grouping vectors and the census assertions; [`tests/test_condensed_surface.py::test_the_census_counts_both_layers`](https://github.com/Knuckles-Team/scion-sdk/blob/main/tests/test_condensed_surface.py) is the served census vector.
