# Actuation sink

Seam between the served actuation path and a connector's governed actuation sink.

Provider: scion-sdk SCION-GOVERNED-WRITEBACK-R009
Consumer: arbora ARBORA-OPS-R994.1
Consumer: medulla MEDULLA-ROBOTICS-MODALITIES-R016

## Wire shape

- `dry_run`: action digest, action tensor by blob reference, envelope; result is the simulated outcome and any envelope breaches.
- `apply`: proposal id, action digest, approval receipt id, envelope and idempotency key `actuate:<digest>`; result is the receipt with effect status (applied, partial, refused, uncertain, aborted), interval applied, observed steps by reference and breaches.
- `stop`: device id; result is the stop receipt.

## Refusal codes

- `ACTUATION_PORT_UNAVAILABLE`, `ACTUATION_OUTCOME_UNCERTAIN`, `ACTUATION_DIGEST_MISMATCH`, `ACTUATION_ENVELOPE_BREACH`, `ACTUATION_APPROVAL_REQUIRED`.

## Authoritative types

- `scion_sdk/writeback_sinks/actuation.py` (planned by R009).
- `scion_sdk/ports/writeback_ledger.py` for the receipt ledger.

## Test vectors

`tests/test_writeback_actuation_sink.py::test_apply_runs_once_per_key_and_returns_a_receipt` (planned); the fixture holds one approved apply, one uncertain receipt and one stop.
