# Seam: connector pack check

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R968.2
Consumer: pipelines PIPE-GATES-R133

The gate that runs this check needs its own child row under the consumer row. It is not written yet.

## Wire shape

`connector-certify pack <package>` runs in the interpreter of the connector. Exit 0: standard output holds one line for each entry kind with its count. Exit 1: standard output holds the refusal code and the tool name.

## Refusal codes

- `RESOURCE_UNMAPPED`: a read yields a data resource that no ontology class describes and that is not declared `caller_only`.
- Every other refusal of `build_content_pack` keeps its own code.

## Authoritative types

`check_pack` in `scion_sdk/certify/pack_check.py` (planned).

## Test vectors

`tests/test_connector_pack_check.py::test_an_unmapped_read_fails_the_check_and_names_the_tool` (planned).
