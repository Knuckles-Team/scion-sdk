# Connector channels

Seam between the connector SDK, the workspace connector and arbora. Owner rows: `SCION-CONNECTOR-CONTROL-R945.1`, `.2` and `.3` in this repository, `CONN-WORKSPACE-CONNECTOR-PROCESSES-R006.1` in the connector repository and `ARBORA-OPS-R995.2` in arbora.

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R945.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R945.2
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R945.3
Consumer: workspace-connector CONN-WORKSPACE-CONNECTOR-PROCESSES-R006.1
Consumer: arbora ARBORA-OPS-R995.2

## Wire shape

The handshake resource `connector://resources` lists `channels`, one `ChannelSpec` per kind: `kind`, `direction`, `framing`, `max_message_bytes` (default 1 MiB, at most 8 MiB), `resumable`, `replay_bytes` (default and ceiling 1 MiB and 16 MiB), `idle_timeout_s` (default and ceiling 60 and 3600), `secret_bearing` (required; true for `terminal`, `lsp`, `dap` and `task`) and `required_scope`. The kinds are `watch`, `terminal`, `lsp`, `dap`, `task`, `collab` and `presence`.

A message is `{seq, payload}` with a sequence number from 1 that rises by one per direction. The server sends a heartbeat every 15 s. A session has a `session_id` bound to its principal. A client resumes with `resume{session_id, from_seq}`. A detached session closes after `idle_timeout_s`. A `secret_bearing` channel writes no payload to a log or trace. The server replays every message after `from_seq` that is still in the ring. A session holds a queue of 256 frames.

## Refusal codes

- `CHANNEL_KIND_UNKNOWN`: the connector did not declare the kind.
- `CHANNEL_MESSAGE_TOO_LARGE`: a message exceeds `max_message_bytes`.
- `CHANNEL_BACKPRESSURE`: the queue of 256 frames is full.
- `CHANNEL_RESUME_EXPIRED`: `from_seq` left the replay ring, the session closed, or another principal asked.
- `CHANNEL_STATE_ILLEGAL`: an event is not legal in the session state.

## Authoritative types

- `scion_sdk/channel/spec.py`: `ChannelSpec` (planned).
- `scion_sdk/channel/session.py`: `ChannelSession` and `session_transition` (planned).
- `scion_sdk/channel/client.py`: `open_channel` (planned).

## Test vectors

- `scion_sdk/testing/channel_vectors.py` (planned): the conformance vectors of `SCION-CONNECTOR-CONTROL-R945.4`.
- `tests/channel/test_channel_conformance.py::test_vectors_and_hot_path_with_a_fake_connector`.
