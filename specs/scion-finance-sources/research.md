# SCION-FINANCE-SOURCES — Research

## Grounding

- FRED page: `scion_sdk/finance/fred_series.py:103` (`macro_series_from_fred`) and `:95` (`_require_unique_observations`). Rows SCION-FINANCE-SOURCES-R001.4 and SCION-FINANCE-SOURCES-R001.6.
- FRED dates: `scion_sdk/finance/fred_series.py:52` (`_canonical_date`). Row SCION-FINANCE-SOURCES-R001.5.
- Calendar collision: `scion_sdk/finance/central_bank_calendar.py:30` (`CalendarIdentityConflictError`). Row SCION-FINANCE-SOURCES-R001.3.
- CSV import: `scion_sdk/finance/csv_import.py:139` (`preview_csv_mapping`) with the two typed errors at `:43` and `:47`. Rows SCION-FINANCE-SOURCES-R004.3 to SCION-FINANCE-SOURCES-R004.6.
- Multi-asset models: `scion_sdk/finance/multi_asset.py:42` refuses a bad currency code. Rows SCION-FINANCE-SOURCES-R003.2 and SCION-FINANCE-SOURCES-R003.3.
- Alpaca pages: `scion_sdk/finance/alpaca_stocks.py:72` refuses a missing token. Row SCION-FINANCE-SOURCES-R002.3.
- Feeds: `scion_sdk/finance/feeds.py:78` refuses a non-finite price. Row SCION-FINANCE-SOURCES-R900.10.
- Funding reads: `scion_sdk/finance/crypto.py:84` raises `ProviderRequestError` for a bad field. Row SCION-FINANCE-SOURCES-R900.11.
- Forecast codes: `scion_sdk/finance/forecast.py:37` (`ForecastError`). Row SCION-FINANCE-SOURCES-R901.
- Compute adapter: `scion_sdk/compute/engine.py:188` (`analyse`). Row SCION-FINANCE-SOURCES-R902.
- Research sink: `scion_sdk/finance/research_records.py:152` (`ResearchRecordSink`). Row SCION-FINANCE-SOURCES-R903.
- Store: none; every row here normalizes provider data and `scion_sdk/finance/csv_import.py:139` returns a preview.


## Assumptions

- A-1: Finance validation failures are `ValueError` subclasses or `ProviderRequestError`. Status: resolved-by-fact `scion_sdk/finance/errors.py:21`. Decision: those rows say `Refuses: none.` and name the error in the Outcome.
- A-2: Only the forecast rows carry upper-snake codes. Status: resolved-by-fact `scion_sdk/finance/forecast.py:30`. Decision: row SCION-FINANCE-SOURCES-R901 names them.
- A-3: The kernel refusal codes come from the engine. Status: decided D-1. Decision: row SCION-FINANCE-SOURCES-R902 names two of them and the engine owns the set.


## Gap sweep

- crud: SCION-FINANCE-SOURCES-R004.1
- consumers: SCION-FINANCE-SOURCES-R001.2
- config: SCION-FINANCE-SOURCES-R001.8
- docs: n/a: the rows and the quickstart are the documentation
- observability: n/a: the adapters add no trace event; provenance fields are in the records
- security-privacy: SCION-FINANCE-SOURCES-R004.6
- performance: SCION-FINANCE-SOURCES-R001.7
- deploy: SCION-FINANCE-SOURCES-R001.8
- non-goals: n/a: the SDK does not calculate or decide; the engine owns finance calculations


## Contradictions

- same-repo: none found between the rows and the code
- cross-repo-index: none found for the cited MEDULLA-FINANCE-PRIMITIVES rows beyond the index check
- constitution: none found against the SDK constitution
- ecosystem-boundaries: none found; the SDK owns the adapters and the engine owns calculations


## Alternatives

- A coded refusal for each validation error. Rejected: the code raises typed ValueError subclasses.
- Local time when a provider omits a timestamp. Rejected: row SCION-FINANCE-SOURCES-R900.11 refuses instead.


## Decisions

- D-1: A row whose failures are typed exceptions says `Refuses: none.` and names the error in its Outcome.
- D-2: The failure-mode matrix was rewritten row by row from the code (2026-12-10). Each cell names what the cited function does; the first draft's shared default cells were removed.


## Review

- Author: spec-readiness author agent SC-C
- Reviewer: spec-readiness reviewer agent REV-SSC
- All 46 requirement rows passed a full cite sweep: every file:line cite resolves to the cited symbol in the source, and every upper-snake Refuses code appears in the source or the tests.
- Spot-checked rows against the code: R001.1 (records carry `allow_inf_nan=False`), R001.3 (`CalendarIdentityConflictError` at central_bank_calendar.py:30 and the raise at :154), R004.3 to R004.6 (the two typed CSV errors at csv_import.py:43 and :47), R900.4 and R900.6 (`PaymentGuard.validate` and `handle_402`, whose `float()` refuses a non-numeric amount and whose defaults the matrix cell describes), R900.11 (crypto funding reads raise `ProviderRequestError`), R901 (the control bounds, the seed cap of 2^64-1 and the four refusal codes), R902 (`EngineCompute.analyse`, `select_algorithms`, `MethodNotServedError`, `ComputeRefusal`), R903 (the five sink write methods over `GovernedWriteBack` and the `SCORE_EVIDENCE_MISSING` pass-through), R904 (the eight typed facade functions). No finding.
