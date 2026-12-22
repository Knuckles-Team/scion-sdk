# Seam: governed robot actuation

Provider: arbora ARBORA-OPS-R942
Provider: scion-sdk SCION-GOVERNED-WRITEBACK-R009
Consumer: medulla MEDULLA-ROBOTICS-MODALITIES-R022

## Wire shape

The engine records the action proposal and never executes it. The served door (`ARBORA-OPS-R942`) binds an approval to the proposal digest, checks the envelope, simulates the sequence and hands the approved sequence to the actuator port (`SCION-GOVERNED-WRITEBACK-R009`), which applies it once and returns a receipt. The request holds the proposal id, the action digest (SHA-256 over the canonical bytes of the sequence and the envelope), the action blob reference, the envelope, the approval identity and the decision digest. The receipt holds the proposal id, the action digest, the approval identity and decision digest, an effect status (`applied`, `partial`, `refused`, `uncertain` or `aborted`), the interval applied, the observed steps by reference and the list of envelope breaches. An `uncertain` status is never reported as `applied` and stops automatic retries.

## Refusal codes

Door side: `ACTUATION_APPROVAL_REQUIRED`, `ACTUATION_DIGEST_MISMATCH`, `ACTUATION_ENVELOPE_BREACH`, `ACTUATION_ESTOP_ENGAGED`, `ACTUATION_PROPOSAL_STALE`, `ACTUATION_NOT_SIMULATED`. Port side (this repository): `ACTUATION_PORT_UNAVAILABLE`, `ACTUATION_OUTCOME_UNCERTAIN`. Engine side: `PROPOSAL_ENVELOPE_MISSING`, `PROPOSAL_DIGEST_MISMATCH`, `PROPOSAL_STALE_STATE`, `PROPOSAL_RECEIPT_UNMATCHED`.

## Authoritative types

The digest is SHA-256 over the canonical bytes; the contract adds no second digest. `ActuationRequest`, `ActuationReceipt` and `ActuatorPort` are in `scion_sdk/writeback/actuation.py`.

## Test vectors

`tests/test_actuation_port.py::test_an_approved_sequence_is_applied_once_and_receipted`: a shared fixture records one approved proposal with its receipt, one stale proposal and one uncertain receipt.
