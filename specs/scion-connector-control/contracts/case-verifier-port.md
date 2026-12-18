# Contract — the case verifier port

Provider: medulla MEDULLA-DECISION-ENGINE-R911.8
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R950

## Wire shape

- The SDK port calls the read method `case_exists_nonterminal` of the served `Decide` `alert_case` family through the Medulla client adapter, with the tenant and the fingerprint (and `starts_at` when known).
- The engine answers `exists` with the case id and state, or `exists` false. The port turns that into `{exists, terminal, holds_lease, fingerprint_matches}` for the connector.
- The read adds no event and writes nothing.

## Refusal codes

- `CASE_LOOKUP_TENANT_MISMATCH` and `CASE_LOOKUP_KEY_MISSING` from the engine surface as `CASE_VERIFIER_TENANT_MISMATCH` and `CASE_VERIFIER_KEY_MISSING`.
- No answer, no adapter or a timeout surfaces as `CASE_VERIFIER_UNAVAILABLE`, and the connector refuses its action.

## Authoritative types

The case record and its machine: medulla `MEDULLA-DECISION-ENGINE-R911.1` and `MEDULLA-DECISION-ENGINE-R911.6`. The port type and `CaseVerdict`: `SCION-CONNECTOR-CONTROL-R950`.

## Test vectors

`tests/test_case_verifier.py::test_a_live_case_with_a_matching_fingerprint_is_verified` (planned).
