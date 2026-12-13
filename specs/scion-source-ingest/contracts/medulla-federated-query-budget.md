# Seam: raw-scan ceiling abstention and the engine budget refusal

Provider: medulla MEDULLA-FEDERATED-QUERY-R070
Provider: medulla MEDULLA-FEDERATED-QUERY-R729
Consumer: scion-sdk SCION-SOURCE-INGEST-R903

## Wire shape

The SDK raw-source provider (`scion_sdk/ports/raw_source.py`) serves the three read tools of SCION-SOURCE-INGEST-R903 with the caller-set scan ceiling `max_scan_bytes` and the measurements `scan_bytes` and `scan_lines`. The engine's federated pushdown (MEDULLA-FEDERATED-QUERY-R729) calls the tools through the arbora fleet path, passes `max_scan_bytes` derived from the request budget and prices the returned `scan_bytes` with the knob `federated.raw_scan_cost_per_kib`. When a scan stops at the caller's ceiling the provider answers the typed `OverCeiling` abstention; MEDULLA-FEDERATED-QUERY-R729 turns that answer into the typed over-budget refusal it owns, and MEDULLA-FEDERATED-QUERY-R070 owns the budget enforcement behind it. An indexed-only provider does not meet this contract.

## Refusal codes

The SDK answer past the ceiling is the typed `OverCeiling` abstention of `scion_sdk/ports/raw_source.py`; the provider stops and measures. The engine refuses with `FEDERATION_BUDGET_EXCEEDED` (MEDULLA-FEDERATED-QUERY-R729) and the budget row refuses with `UQL_BUDGET_EXCEEDED` (MEDULLA-FEDERATED-QUERY-R070).

## Authoritative types

[`scion_sdk/ports/raw_source.py`](https://github.com/Knuckles-Team/scion-sdk/blob/main/scion_sdk/ports/raw_source.py) and the engine's `Budget` (`crates/medulla-exec/src/budget.rs`).

## Test vectors

[`tests/test_raw_source_served.py::test_unindexed_corpus_search_span_check_and_ceiling`](https://github.com/Knuckles-Team/scion-sdk/blob/main/tests/test_raw_source_served.py), the engine's `tests/federation/test_raw_pushdown_served.py::test_raw_source_search_is_budgeted_and_refuses_over_ceiling` and `crates/medulla-exec/src/budget.rs::budgets_refuse_with_a_typed_code`.
