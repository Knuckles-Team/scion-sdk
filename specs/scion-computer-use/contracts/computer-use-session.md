# Seam: the computer-use session contract

Provider: scion-sdk SCION-COMPUTER-USE-R001.1
Consumer: systems-manager CONN-SYSTEMS-MANAGER-COMPUTER-USE-R013

## Wire shape

The provider connector imports `SessionRequest`, `SessionGrant`, `TargetClass`, `ConsentPort`, `StateRegistry` and `transition`. It serves the session with its own tools. A served answer carries `session_id`, `state`, `scope`, `target_class` and `expires_at`. An observation also carries its `state_id`. No answer, log or error outside the observation result carries screen content or typed text.

## Refusal codes

`SESSION_REQUEST_INVALID`, `TARGET_CLASS_UNKNOWN`, `SESSION_SCOPE_EXCEEDED`, `CONSENT_REQUIRED`, `CONSENT_DENIED`, `CONSENT_EXPIRED`, `CONSENT_UNAVAILABLE`, `HUMAN_CONTROL`, `SESSION_ENDED`, `SESSION_TRANSITION_ILLEGAL` and `STALE_OBSERVATION`.

## Authoritative types

`scion_sdk/ports/computer_use.py` (new) holds every type. The machine is in [../data-model.md](../data-model.md).

## Test vectors

`scion_sdk/testing/computer_use_conformance.py` (new) holds the scripted person, the scripted screen and the broken providers. Each provider repository runs the suite in its own tests.
