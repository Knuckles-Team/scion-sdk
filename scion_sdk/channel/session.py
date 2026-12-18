"""The channel server runtime (SCION-CONNECTOR-CONTROL-R945.2).

``ChannelServer`` opens declared channels and holds their sessions in memory.
A session numbers every message, keeps the newest outbound messages in a
replay ring, holds at most 256 undelivered frames, heartbeats every 15 s and
closes after ``idle_timeout_s``. ``session_transition`` is the one place a
session changes state (the ``channel-session`` machine of ``data-model.md``).

The runtime is synchronous and transport-agnostic: the connector's channel
route calls ``open``, ``resume``, ``ChannelSession.receive``, ``drain`` and
``ChannelServer.tick``. Nothing here logs or puts into a refusal a payload.
"""

from __future__ import annotations

import json
import logging
import secrets
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Protocol

from scion_sdk.channel.spec import ChannelSpec, OpenParam
from scion_sdk.exceptions import RefusalError

__all__ = [
    "HEARTBEAT_INTERVAL_S",
    "QUEUE_FRAMES",
    "ChannelFrame",
    "ChannelHandler",
    "ChannelRefusal",
    "ChannelServer",
    "ChannelSession",
    "ReplayRing",
    "SessionEvent",
    "SessionState",
    "payload_size",
    "session_transition",
    "validate_open_params",
]

logger = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_S = 15.0
QUEUE_FRAMES = 256
DEFAULT_PARAM_LENGTH = 256


class ChannelRefusal(RefusalError):
    """A channel refusal: the code is the reason, the message never holds a payload."""


def _refuse(code: str, message: str) -> ChannelRefusal:
    return ChannelRefusal(code, message)


class SessionState(StrEnum):
    OPENING = "Opening"
    OPEN = "Open"
    DETACHED = "Detached"
    CLOSED = "Closed"


class SessionEvent(StrEnum):
    ATTACHED = "Attached"
    ADMIT_FAILED = "AdmitFailed"
    CONNECTION_LOST = "ConnectionLost"
    IDLE_TIMEOUT = "IdleTimeout"
    CLOSE_REQUESTED = "CloseRequested"
    RESUMED = "Resumed"
    REPLAY_EXPIRED = "ReplayExpired"


_S, _E = SessionState, SessionEvent
_EDGES: Mapping[tuple[SessionState, SessionEvent], SessionState] = {
    (_S.OPENING, _E.ATTACHED): _S.OPEN,
    (_S.OPENING, _E.ADMIT_FAILED): _S.CLOSED,
    (_S.OPEN, _E.CONNECTION_LOST): _S.DETACHED,
    (_S.OPEN, _E.IDLE_TIMEOUT): _S.CLOSED,
    (_S.OPEN, _E.CLOSE_REQUESTED): _S.CLOSED,
    (_S.DETACHED, _E.RESUMED): _S.OPEN,
    (_S.DETACHED, _E.IDLE_TIMEOUT): _S.CLOSED,
    (_S.DETACHED, _E.REPLAY_EXPIRED): _S.CLOSED,
    (_S.DETACHED, _E.CLOSE_REQUESTED): _S.CLOSED,
}


def session_transition(state: SessionState, event: SessionEvent) -> SessionState:
    """The next state, or ``CHANNEL_STATE_ILLEGAL`` for a pair the machine lacks."""
    try:
        return _EDGES[(SessionState(state), SessionEvent(event))]
    except KeyError:
        raise _refuse(
            "CHANNEL_STATE_ILLEGAL", f"channel-session {state} refuses {event}"
        ) from None


def payload_size(payload: Any, framing: str) -> int:
    """Bytes a payload takes on the wire: raw for text and binary, compact JSON for json."""
    if framing == "json":
        return len(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    if isinstance(payload, bytes | bytearray):
        return len(payload)
    return len(str(payload).encode("utf-8"))


@dataclass(frozen=True)
class ChannelFrame:
    """One numbered message (``seq`` from 1) or a heartbeat (``seq`` 0)."""

    seq: int
    payload: Any = None
    heartbeat: bool = False

    def to_wire(self) -> dict[str, Any]:
        return (
            {"heartbeat": True}
            if self.heartbeat
            else {"seq": self.seq, "payload": self.payload}
        )

    @classmethod
    def from_wire(cls, wire: Mapping[str, Any]) -> ChannelFrame:
        if wire.get("heartbeat"):
            return cls(0, None, True)
        return cls(int(wire["seq"]), wire["payload"])


class ReplayRing:
    """The newest numbered messages, bounded by total payload bytes."""

    def __init__(self, limit_bytes: int) -> None:
        self._limit = limit_bytes
        self._frames: deque[tuple[ChannelFrame, int]] = deque()
        self._bytes = 0
        self.last_seq = 0

    def add(self, frame: ChannelFrame, size: int) -> None:
        self._frames.append((frame, size))
        self._bytes += size
        self.last_seq = frame.seq
        while self._bytes > self._limit and self._frames:
            _, dropped = self._frames.popleft()
            self._bytes -= dropped

    def after(self, from_seq: int) -> list[ChannelFrame]:
        """Every message after ``from_seq``; ``CHANNEL_RESUME_EXPIRED`` on a gap."""
        if from_seq < 0 or from_seq > self.last_seq:
            raise _refuse("CHANNEL_RESUME_EXPIRED", "the sequence number is not held")
        if from_seq == self.last_seq:
            return []
        oldest = self._frames[0][0].seq if self._frames else self.last_seq + 1
        if from_seq + 1 < oldest:
            raise _refuse("CHANNEL_RESUME_EXPIRED", "the sequence number left the ring")
        return [frame for frame, _ in self._frames if frame.seq > from_seq]


def validate_open_params(
    spec: ChannelSpec, params: Mapping[str, Any] | None
) -> dict[str, Any]:
    """The params against the closed ``open_params`` schema of ``spec``.

    Refuses ``CHANNEL_OPEN_PARAMS_INVALID`` for an undeclared field, a missing
    required field, a wrong type or a value past its bound. The refusal names the
    field and never the value.
    """
    given = dict(params or {})
    declared: dict[str, OpenParam] = {p.name: p for p in spec.open_params}
    for name in given:
        if name not in declared:
            raise _refuse(
                "CHANNEL_OPEN_PARAMS_INVALID", f"parameter {name!r} is not declared"
            )
    for name, param in declared.items():
        if name not in given:
            if param.required:
                raise _refuse(
                    "CHANNEL_OPEN_PARAMS_INVALID", f"parameter {name!r} is required"
                )
            continue
        value = given[name]
        problem = _param_problem(param, value)
        if problem:
            raise _refuse(
                "CHANNEL_OPEN_PARAMS_INVALID", f"parameter {name!r} {problem}"
            )
    return given


def _param_problem(param: OpenParam, value: Any) -> str:
    if param.type == "boolean":
        return "" if isinstance(value, bool) else "is not a boolean"
    if param.type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return "is not an integer"
        if param.minimum is not None and value < param.minimum:
            return "is below its minimum"
        if param.maximum is not None and value > param.maximum:
            return "is above its maximum"
        return ""
    if not isinstance(value, str):
        return "is not a string"
    if len(value) > (param.max_length or DEFAULT_PARAM_LENGTH):
        return "is too long"
    return ""


class ChannelHandler(Protocol):
    """The connector's side of one channel kind."""

    def admit(self, session: ChannelSession, params: Mapping[str, Any]) -> None:
        """Refuse (raise) to stop a session from opening; ``params`` are validated."""

    def on_message(self, session: ChannelSession, seq: int, payload: Any) -> None:
        """Take one client message, in order, once."""

    def on_close(self, session: ChannelSession) -> None:
        """The session closed; release what it held."""


class ChannelSession:
    """One in-memory session. Every state change goes through ``session_transition``."""

    def __init__(
        self,
        spec: ChannelSpec,
        principal: str,
        tenant: str,
        clock: Callable[[], float],
        handler: ChannelHandler | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> None:
        self.spec = spec
        self.params: Mapping[str, Any] = MappingProxyType(dict(params or {}))
        self.session_id = secrets.token_hex(16)  # 128 random bits
        self.principal = principal
        self.tenant = tenant
        self.state = SessionState.OPENING
        self.notify: Callable[[], None] | None = None
        self._clock = clock
        self._handler = handler
        self._ring = ReplayRing(spec.replay_bytes)
        self._queue: deque[ChannelFrame] = deque()
        self._out_seq = 0
        self._in_seq = 0
        now = clock()
        self._last_client = now
        self._last_heartbeat = now
        self._detached_at = now

    # -- state -------------------------------------------------------------
    def _apply(self, event: SessionEvent) -> None:
        self.state = session_transition(self.state, event)
        logger.info(
            "channel kind=%s event=%s state=%s", self.spec.kind, event, self.state
        )

    def _close(self, event: SessionEvent) -> None:
        self._apply(event)
        self._queue.clear()
        if self._handler is not None:
            self._handler.on_close(self)

    @property
    def last_in_seq(self) -> int:
        """The newest client message the host took."""
        return self._in_seq

    @property
    def last_out_seq(self) -> int:
        return self._out_seq

    def attach(self) -> None:
        self._apply(SessionEvent.ATTACHED)

    def close(self) -> None:
        self._close(SessionEvent.CLOSE_REQUESTED)

    def connection_lost(self) -> None:
        self._apply(SessionEvent.CONNECTION_LOST)
        self._detached_at = self._clock()

    # -- messages ----------------------------------------------------------
    def _check_payload(self, payload: Any) -> int:
        framing = self.spec.framing
        if framing == "text" and not isinstance(payload, str):
            raise TypeError("a text channel carries str payloads")
        if framing == "binary" and not isinstance(payload, bytes | bytearray):
            raise TypeError("a binary channel carries bytes payloads")
        size = payload_size(payload, framing)
        if size > self.spec.max_message_bytes:
            raise _refuse(
                "CHANNEL_MESSAGE_TOO_LARGE",
                f"{size} bytes exceed {self.spec.max_message_bytes}",
            )
        return size

    def send(self, payload: Any) -> int:
        """Queue one host message; returns its sequence number."""
        if self.state not in (SessionState.OPEN, SessionState.DETACHED):
            raise _refuse("CHANNEL_STATE_ILLEGAL", f"channel is {self.state}")
        if self.spec.direction == "client_to_host":
            raise _refuse(
                "CHANNEL_STATE_ILLEGAL", "the channel carries no host messages"
            )
        size = self._check_payload(payload)
        if len(self._queue) >= QUEUE_FRAMES:
            raise _refuse("CHANNEL_BACKPRESSURE", f"{QUEUE_FRAMES} frames are queued")
        self._out_seq += 1
        frame = ChannelFrame(self._out_seq, payload)
        self._ring.add(frame, size)
        if self.state is SessionState.OPEN:
            self._queue.append(frame)
            if self.notify is not None:
                self.notify()
        logger.debug(
            "channel kind=%s out seq=%d size=%d", self.spec.kind, frame.seq, size
        )
        return frame.seq

    def receive(self, seq: int, payload: Any) -> bool:
        """Take one client message. A repeat is dropped (False); a gap is illegal."""
        if self.state is not SessionState.OPEN:
            raise _refuse("CHANNEL_STATE_ILLEGAL", f"channel is {self.state}")
        if self.spec.direction == "host_to_client":
            raise _refuse(
                "CHANNEL_STATE_ILLEGAL", "the channel carries no client messages"
            )
        size = self._check_payload(payload)
        self._last_client = self._clock()
        if seq <= self._in_seq:
            return False
        if seq != self._in_seq + 1:
            raise _refuse(
                "CHANNEL_STATE_ILLEGAL", f"expected message {self._in_seq + 1}"
            )
        self._in_seq = seq
        logger.debug("channel kind=%s in seq=%d size=%d", self.spec.kind, seq, size)
        if self._handler is not None:
            self._handler.on_message(self, seq, payload)
        return True

    def drain(self) -> list[ChannelFrame]:
        """Take every queued frame for delivery, in order."""
        frames = list(self._queue)
        self._queue.clear()
        return frames

    # -- time --------------------------------------------------------------
    def tick(self) -> list[ChannelFrame]:
        """Apply time: close an idle session, or return a due heartbeat."""
        now = self._clock()
        idle = self.spec.idle_timeout_s
        if self.state is SessionState.OPEN:
            if now - self._last_client >= idle:
                self._close(SessionEvent.IDLE_TIMEOUT)
                return []
            if now - self._last_heartbeat >= HEARTBEAT_INTERVAL_S:
                self._last_heartbeat = now
                return [ChannelFrame(0, None, True)]
        elif self.state is SessionState.DETACHED and now - self._detached_at >= idle:
            self._close(SessionEvent.IDLE_TIMEOUT)
        return []

    def resume(
        self,
        principal: str,
        tenant: str,
        from_seq: int,
        params: Mapping[str, Any] | None = None,
    ) -> list[ChannelFrame]:
        """Reattach and return the messages after ``from_seq``.

        ``params``, when given, must equal the open parameters of the session.
        """
        if (principal, tenant) != (self.principal, self.tenant):
            raise _refuse("CHANNEL_RESUME_EXPIRED", "no such session")
        if self.state is SessionState.CLOSED:
            raise _refuse("CHANNEL_RESUME_EXPIRED", "the session closed")
        if params is not None and dict(params) != dict(self.params):
            raise _refuse(
                "CHANNEL_OPEN_PARAMS_INVALID",
                "the open parameters differ from the session's",
            )
        if self.state is SessionState.OPEN:
            self.connection_lost()  # the new connection supersedes the old one
        if not self.spec.resumable:
            self._close(SessionEvent.REPLAY_EXPIRED)
            raise _refuse("CHANNEL_RESUME_EXPIRED", "the channel is not resumable")
        try:
            replay = self._ring.after(from_seq)
        except ChannelRefusal:
            self._close(SessionEvent.REPLAY_EXPIRED)
            raise
        self._apply(SessionEvent.RESUMED)
        self._queue.clear()
        now = self._clock()
        self._last_client = self._last_heartbeat = now
        return replay


class ChannelServer:
    """The sessions of one connector, keyed by ``session_id``."""

    def __init__(
        self,
        specs: Iterable[ChannelSpec],
        handlers: Mapping[str, ChannelHandler] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._specs: dict[str, ChannelSpec] = {spec.kind: spec for spec in specs}
        self._handlers = dict(handlers or {})
        self._clock = clock
        self._sessions: dict[str, ChannelSession] = {}

    def open(
        self,
        kind: str,
        principal: str,
        tenant: str,
        params: Mapping[str, Any] | None = None,
    ) -> ChannelSession:
        """Open a declared channel for the verified principal and tenant.

        ``params`` are checked against the spec's closed ``open_params`` schema,
        passed to ``handler.admit`` and kept on the session; none is the same as
        an empty mapping.
        """
        spec = self._specs.get(kind)
        if spec is None:
            raise _refuse(
                "CHANNEL_KIND_UNKNOWN", f"channel kind {kind!r} is not declared"
            )
        valid = validate_open_params(spec, params)
        handler = self._handlers.get(kind)
        session = ChannelSession(spec, principal, tenant, self._clock, handler, valid)
        try:
            if handler is not None:
                handler.admit(session, session.params)
        except Exception:
            session._apply(SessionEvent.ADMIT_FAILED)
            raise
        session.attach()
        self._sessions[session.session_id] = session
        return session

    def resume(
        self,
        session_id: str,
        principal: str,
        tenant: str,
        from_seq: int,
        params: Mapping[str, Any] | None = None,
    ) -> tuple[ChannelSession, list[ChannelFrame]]:
        session = self._sessions.get(session_id)
        if session is None:
            raise _refuse("CHANNEL_RESUME_EXPIRED", "no such session")
        return session, session.resume(principal, tenant, from_seq, params)

    def tick(self) -> dict[str, list[ChannelFrame]]:
        """Apply time to every session; returns the heartbeats due by session id."""
        due: dict[str, list[ChannelFrame]] = {}
        for session_id, session in list(self._sessions.items()):
            frames = session.tick()
            if frames:
                due[session_id] = frames
            if session.state is SessionState.CLOSED:
                del self._sessions[session_id]
        return due

    def sessions(self) -> list[ChannelSession]:
        return list(self._sessions.values())
