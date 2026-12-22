# Seam: connector coverage report

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R954
Consumer: pipelines PIPE-PAGES-R105.2

## Wire shape

The release workflow writes `connector-coverage.json` and uploads it as the artifact `connector-coverage`. The file is `{schema: "connector-coverage-v1", generated_at, counts: {source_sync, tool_only, below_bar}, connectors: [{name, class, complete, failing_elements, last_release, last_release_date, hand_lines: {api, product}}]}` with connectors sorted by name. The pages site reads the file at build time and renders one table. It keeps no second list of connectors.

## Refusal codes

- `COVERAGE_DUPLICATE_CONNECTOR`: two roots declare one connector name; the producer exits 1 and writes no file.
- `COVERAGE_ROOT_UNREADABLE`: a root has no readable `pyproject.toml` or no connector entry point; the producer exits 1 and writes no file.

The consumer refuses a file whose `schema` is not `connector-coverage-v1` and a file in which one `name` appears twice.

## Authoritative types

`ConnectorEntry` and `CoverageReport` in `scion_sdk/testing/connector_coverage.py`.

## Test vectors

`tests/test_connector_coverage_report.py::test_every_connector_appears_once_with_class_verdict_and_failing_elements` holds the producer vectors; the consumer vectors are in the pipelines row `PIPE-PAGES-R105.2`.
