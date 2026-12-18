# Seam: mention context on extracted facts

Provider: scion-sdk SCION-SOURCE-INGEST-R931
Consumer: medulla MEDULLA-INGEST-WORKER-R921.1

## Wire shape

Each fact of the `facts` extension of a `SourceIngest` batch may carry the optional object `mention_context`: `{surface_form: string or null, window_digest: 64 lowercase hex characters, flag: "resolved" or "ambiguous" or "unresolved"}`. The digest is the SHA-256 of the window text the mention was resolved in; the window text itself is never sent. The evidence span of the fact still points at the original atom bytes. The SDK sends the field only when the pinned engine client reports the capability `FactMentionContext`; the engine rejects unknown fact fields, so the consumer row must add the field before the capability is reported.

## Refusal codes

The engine answers a fact whose `mention_context` is malformed with its existing batch refusal; the SDK maps no new code. A fact with `flag` equal to `unresolved` or `ambiguous` is admitted as a claim and never grounded on the unresolved mention.

## Authoritative types

`MentionContext` in `scion_sdk/runner/coreference.py` on the producer side and the extracted-fact type of the engine ingestion types on the consumer side.

## Test vectors

`tests/source_ingest/test_coreference.py::test_mention_context_is_sent_only_when_the_engine_declares_it` holds the producer vectors; the consumer vectors are in the engine row.
