# Seam: the connector check and the shared gates

Provider: pipelines PIPE-GATES-R014.15
Provider: pipelines PIPE-GATES-R133.1
Consumer: scion-sdk SCION-CONNECTOR-BUILDER-R063.2

## Wire shape

`scion-connector check` runs `pipelines-hook connector-standard` in the repository. The gate builds the server through `scion_sdk.connector.build_server`. The folders of the pinned vendor files are `vendored` paths of `[tool.pipelines.connector]`, so spelling and format checks leave their bytes alone.

## Refusal codes

The gate exits with 1 for findings and with 2 when it has no verdict. Both fail the check, and the output of the gate is printed.

## Authoritative types

[`pipelines_hooks/connector/effects.py`](https://github.com/Knuckles-Team/pipelines/blob/main/pipelines_hooks/connector/effects.py) holds the effect gate. `scion_sdk/connector_builder/declaration_check.py` (new) holds the runner.

## Test vectors

`tests/connector_builder/test_declaration_check.py` (new) holds one faulty connector for each check.
