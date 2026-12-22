# Seam: packing the derived prompts at the release build

Provider: scion-sdk SCION-CONNECTOR-BUILDER-R048.3
Consumer: pipelines PIPE-GATES-R134.7
Provider: pipelines PIPE-GATES-R134.7
Consumer: scion-sdk SCION-CONNECTOR-BUILDER-R048.3

## Wire shape

The build runs `scion-connector agents --pack <tree>` in the connector's own locked environment, before the wheel is built. The command writes `<package>/prompts/derived/<name>.json`, `<package>/prompts/derived/_coverage.json` and `<package>/prompts/derived/_use_cases.json` into the tree. It prints one line with the digest. Exit 0 means that all files are there.

## Refusal codes

Exit 1 with findings or `AGENTS_NOT_COVERED`; exit 2 with `AGENTS_SURFACE_UNAVAILABLE` or `AGENTS_DERIVED_TRACKED`. Each one stops the build.

## Authoritative types

The command and the file names belong to `scion_sdk/connector_builder/agents.py` (new).

## Test vectors

`tests/connector_builder/test_connector_agents.py::test_two_packs_of_one_source_are_byte_identical` holds the producer vector.
