# Seam: the non-terminal case lookup used by the verifier port

Provider: medulla MEDULLA-DECISION-ENGINE-R911.8
Consumer: scion-sdk SCION-CONNECTOR-CONTROL-R951

## Wire shape

The verifier port calls the read-only lookup `case_exists_nonterminal` of the served `AlertCase` method with a tenant and either a root cause key or a fingerprint with `starts_at`. The answer holds `exists`, the case id, the state and the lease holder (empty when no lease is held). The port derives `holds_lease`: true only when `exists` is true, the holder is not empty and it equals the producer's own lease holder id.

## Refusal codes

Passed through: `CASE_LOOKUP_TENANT_MISMATCH`, `CASE_LOOKUP_KEY_MISSING`. SDK side: `CASE_VERIFIER_UNAVAILABLE` when the engine is unreachable, the method is absent or the answer is malformed.

## Authoritative types

The answer is the lookup answer of the engine row; `CaseVerification` and `CaseVerifier` are in `scion_sdk/ports/case_verifier.py`.

## Test vectors

`tests/test_case_verifier.py::test_an_event_is_handled_only_when_the_producer_holds_the_lease`: a case in `Closed` answers `exists` false, any other state answers true with the holder.
