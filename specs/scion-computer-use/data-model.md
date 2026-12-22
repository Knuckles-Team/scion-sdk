# SCION-COMPUTER-USE — Data model

Governing spec: [spec.md](spec.md). Rows: [requirements.md](requirements.md).

## Entities

| Type | Fields | Rule |
|---|---|---|
| `SessionRequest` | `host_id`, `requester`, `purpose`, `scope`, `target_class`, `duration_s` | frozen; unknown fields refuse; no credential |
| `SessionGrant` | the request fields, `session_id`, `grant_digest`, `consent`, `issued_at`, `expires_at` | frozen; the digest is the SHA-256 of the canonical JSON |
| `ConsentAnswer` | `granted`, `denied`, `expired`, `unavailable`, `not_applicable` | closed set |
| `StateRegistry` | state id to state digest and issue time | memory only; at most 64 entries |

## State machine: computer-use-session

`SCION-COMPUTER-USE-R001.2` owns this machine in `scion_sdk/ports/computer_use.py` (new). The state lives in memory with the session.

| From | Event | To |
|---|---|---|
| requested | consent_granted | active |
| requested | consent_denied | refused |
| requested | consent_expired | refused |
| requested | stop | refused |
| active | take_over | human_control |
| active | stop | ended |
| active | expire | ended |
| active | fault | ended |
| human_control | hand_back | active |
| human_control | stop | ended |
| human_control | expire | ended |
| human_control | fault | ended |

Initial: requested.
Terminal: ended, refused.
Refusal: `SESSION_TRANSITION_ILLEGAL`; the event is not declared for the state, and the state does not change.
Illegal pairs: requested with take_over, hand_back, expire or fault; active with a consent event or hand_back; human_control with a consent event or take_over; ended with any event; refused with any event.
