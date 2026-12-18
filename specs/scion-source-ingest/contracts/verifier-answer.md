# Seam: verifier answer for the two published questions

Provider: scion-sdk SCION-SOURCE-INGEST-R932
Consumer: medulla MEDULLA-DECISION-ENGINE-R700.9
Consumer: medulla MEDULLA-UNIFIED-DATA-PLANE-R030.13

## Wire shape

The caller's model callable receives `{question_id, subject: [a, b]}` where `question_id` is `verify_contradiction` or `verify_entity_match` and `subject` holds two claim texts or two entity descriptions. The SDK hands the engine the answer `{question_id, verdict, verification, reason, confidence?}` with `verdict` one of `contradicts`, `consistent`, `match`, `distinct` or `undetermined` and `verification` one of `verified` and `unverified`. With no model, a late model or an invalid answer the SDK answers the caller's fallback with `verification` equal to `unverified` and a `reason` of `no_model`, `verifier_timeout`, `verifier_error`, `invalid_verdict` or `question_too_large`. The SDK holds no catalog, candidate rule or threshold.

## Refusal codes

The SDK raises no refusal; every failure path returns the fallback with its reason. The engine rows own what an unverified answer does to the decision.

## Authoritative types

`Verdict` in `scion_sdk/decide/verify.py` on the producer side and the decision answer of the engine rows on the consumer side.

## Test vectors

`tests/test_decide_verifiers.py::test_a_stub_model_returns_the_structured_verdict` and the sibling timeout and no-model tests hold the producer vectors; the consumer vectors are in the engine rows.
