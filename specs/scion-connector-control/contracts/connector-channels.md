# Connector channels

Seam between the connector SDK, the workspace host of repository-manager and arbora. Owner rows: `SCION-CONNECTOR-CONTROL-R945.1`, `.2` and `.3` in this repository, `RM-WORKSPACE-PROCESSES-R006.1` in repository-manager and `ARBORA-OPS-R996.2` in arbora.

Provider: scion-sdk SCION-CONNECTOR-CONTROL-R945.1
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R945.2
Provider: scion-sdk SCION-CONNECTOR-CONTROL-R945.3
Consumer: repository-manager RM-WORKSPACE-PROCESSES-R006.1
Consumer: arbora ARBORA-OPS-R996.2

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

- `scion_sdk/channel/spec.py`: `ChannelSpec`, `declare_channel(mcp, spec)` and `channels_body(mcp)`. `declare_channel` needs the scope registry registered first and raises `ValueError` at server build for an unknown scope or a kind declared twice. `connector://resources` carries the `channels` key only when a channel is declared, as it carries `scopes` only with a registry.
- `scion_sdk/channel/session.py`: `ChannelServer`, `ChannelSession`, `ReplayRing`, `ChannelFrame`, `ChannelHandler` and `session_transition`. Every refusal is a `ChannelRefusal` (a `RefusalError`), so the typed refusal middleware serves it with its code and class.
- `scion_sdk/channel/client.py`: `open_channel(transport, kind, ChannelCallContext(principal, tenant))`, `ChannelClient`, and the `ChannelTransport` and `ChannelConnection` protocols.

## Runtime API for a host

The runtime is synchronous, in memory and transport-agnostic. A host (the workspace host of repository-manager) owns the wire and calls:

- `ChannelServer(specs, handlers={kind: ChannelHandler}, clock=time.monotonic)`. The handler has `admit(session)` (raise to refuse; the session closes by `AdmitFailed`), `on_message(session, seq, payload)` (client messages, in order, once) and `on_close(session)`.
- `server.open(kind, principal, tenant)` returns an `Open` session, or refuses `CHANNEL_KIND_UNKNOWN`. The principal and tenant come from the verified call context, never from a message.
- `session.send(payload)` queues one host message and returns its sequence number. It refuses `CHANNEL_MESSAGE_TOO_LARGE` and `CHANNEL_BACKPRESSURE` (256 undelivered frames). `session.drain()` takes the queued frames for delivery; the host calls it after `session.notify` fires. Messages sent while the session is `Detached` go to the replay ring only.
- `session.receive(seq, payload)` takes one client message. It returns `False` for a repeat and refuses `CHANNEL_STATE_ILLEGAL` for a gap or a closed session.
- `session.connection_lost()` detaches the session. `server.resume(session_id, principal, tenant, from_seq)` returns `(session, replay_frames)`. An open session is detached first, because the new connection supersedes the old one. `session.last_in_seq` is the newest client message the host holds; the host returns it to the client so it resends only what the host lacks.
- `server.tick()` applies time and returns the heartbeats due per session id. The host calls it at least once per second. `ChannelFrame.to_wire()` gives `{"seq", "payload"}`, or `{"heartbeat": true}` for a heartbeat (`seq` 0, never numbered, never counted as client activity).
- Payload size is raw bytes for `text` and `binary` framing and compact JSON bytes for `json` framing. A payload of the wrong type for the framing raises `TypeError`.
- Logs hold the kind, event, sequence number and size, for every channel, never a payload.

A client reaches a host through a `ChannelTransport` with `handshake()` (the body of `connector://resources`), `open(kind, context)` and `resume(session_id, from_seq, context)`. A `ChannelConnection` has `session_id`, `acked_seq`, `send(seq, payload)`, `recv()` and `close()`; `recv` raises `ConnectionLostError` when the connection drops. An unreachable connector (`ConnectionError`, `OSError`, `TimeoutError`) is `CLIENT_UNAVAILABLE`. The relay of `ARBORA-OPS-R996.2` and the host route of `RM-WORKSPACE-PROCESSES-R006.1` implement these protocols over their wire.

## Test vectors

- `scion_sdk/testing/channel_vectors.py`: `VECTORS` and `run_vectors(make_harness)`. A connector suite supplies a `ChannelHarness` (a `kind` of direction `both`, a `secret_kind`, two principals, `transport`, `server_send`, `drop_connection`, `advance` and `logs`) around its own route. `scion_sdk/testing/channel_fake.py` holds the reference harness, `FakeChannelConnector`.
- `tests/channel/test_channel_conformance.py::test_vectors_and_hot_path_with_a_fake_connector`.
