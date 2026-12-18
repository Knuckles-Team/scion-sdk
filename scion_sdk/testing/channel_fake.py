"""A fake channel connector for the conformance vectors (SCION-CONNECTOR-CONTROL-R945.4).

It runs the real :class:`~scion_sdk.channel.session.ChannelServer` and replaces
only the connector's handler (it echoes each client message) and the wire (an
in-process transport). It is also the reference ``ChannelHarness``: a
connector's own suite supplies the same few methods around its real route.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from scion_sdk.channel.client import (
    ChannelCallContext,
    ConnectionLostError,
)
from scion_sdk.channel.session import (
    ChannelFrame,
    ChannelServer,
    ChannelSession,
    SessionState,
)
from scion_sdk.channel.spec import ChannelSpec, OpenParam

__all__ = ["FakeChannelConnector", "FakeClock"]

CONTEXT = ChannelCallContext("principal-a", "tenant-a")
OTHER_CONTEXT = ChannelCallContext("principal-b", "tenant-a")

SPECS = (
    ChannelSpec(
        kind="terminal",
        direction="both",
        framing="text",
        max_message_bytes=256,
        replay_bytes=1024,
        idle_timeout_s=60,
        secret_bearing=True,
        required_scope="workspace.terminal",
    ),
    ChannelSpec(
        kind="collab",
        direction="both",
        framing="json",
        max_message_bytes=256,
        replay_bytes=1024,
        idle_timeout_s=60,
        secret_bearing=False,
        required_scope="workspace.collab",
        open_params=(
            OpenParam(name="room", type="string", required=False, max_length=16),
        ),
    ),
)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Echo:
    """The connector handler the fake replaces: it echoes every client message."""

    def admit(self, session: ChannelSession, params: Mapping[str, Any]) -> None:
        return None

    def on_message(self, session: ChannelSession, seq: int, payload: Any) -> None:
        session.send(payload)

    def on_close(self, session: ChannelSession) -> None:
        return None


class _Connection:
    def __init__(self, session: ChannelSession, replay: list[ChannelFrame]) -> None:
        self.session = session
        self.session_id = session.session_id
        self.acked_seq = session.last_in_seq
        self.lost = False
        self._buffer: list[ChannelFrame] = list(replay)
        self._event = asyncio.Event()
        session.notify = self._event.set

    def push(self, frame: ChannelFrame) -> None:
        self._buffer.append(frame)
        self._event.set()

    def drop(self) -> None:
        self.lost = True
        self._event.set()

    async def send(self, seq: int, payload: Any) -> None:
        if self.lost:
            raise ConnectionLostError("connection lost")
        self.session.receive(seq, payload)

    async def recv(self) -> ChannelFrame:
        while True:
            if self.lost:
                raise ConnectionLostError("connection lost")
            self._buffer.extend(self.session.drain())
            if self._buffer:
                return self._buffer.pop(0)
            self._event.clear()
            await self._event.wait()

    async def close(self) -> None:
        if not self.lost and self.session.state is SessionState.OPEN:
            self.session.close()
        self.lost = True


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


class FakeChannelConnector:
    """Transport and harness in one object."""

    kind = "collab"
    params_kind = "collab"
    valid_params: Mapping[str, Any] = {"room": "r1"}
    invalid_params: Mapping[str, Any] = {"room": "x" * 17}
    secret_kind = "terminal"  # nosec B105 - a channel kind, not a credential
    context = CONTEXT
    other_context = OTHER_CONTEXT

    def __init__(self) -> None:
        self.clock = FakeClock()
        self.server = ChannelServer(
            SPECS, {spec.kind: _Echo() for spec in SPECS}, self.clock
        )
        self.fail_next_resume = False
        self.resumes = 0
        self._connections: dict[str, _Connection] = {}
        self._capture = _Capture()
        self._logger = logging.getLogger("scion_sdk.channel")
        self._logger.addHandler(self._capture)
        self._previous_level = self._logger.level
        self._logger.setLevel(logging.DEBUG)

    @property
    def transport(self) -> FakeChannelConnector:
        return self

    def dispose(self) -> None:
        self._logger.removeHandler(self._capture)
        self._logger.setLevel(self._previous_level)

    # -- transport ---------------------------------------------------------
    async def handshake(self) -> Mapping[str, Any]:
        return {"channels": [spec.model_dump(mode="json") for spec in SPECS]}

    async def open(
        self,
        kind: str,
        context: ChannelCallContext,
        params: Mapping[str, Any] | None = None,
    ) -> _Connection:
        session = self.server.open(kind, context.principal, context.tenant, params)
        connection = _Connection(session, [])
        self._connections[session.session_id] = connection
        return connection

    async def resume(
        self,
        session_id: str,
        from_seq: int,
        context: ChannelCallContext,
        params: Mapping[str, Any] | None = None,
    ) -> _Connection:
        self.resumes += 1
        if self.fail_next_resume:
            self.fail_next_resume = False
            raise ConnectionError("the connector is unreachable")
        session, replay = self.server.resume(
            session_id, context.principal, context.tenant, from_seq, params
        )
        old = self._connections.get(session_id)
        if old is not None:
            old.drop()
        connection = _Connection(session, replay)
        self._connections[session_id] = connection
        return connection

    # -- harness -----------------------------------------------------------
    def _latest(self) -> _Connection:
        return list(self._connections.values())[-1]

    def server_send(self, payload: Any) -> int:
        return self._latest().session.send(payload)

    def drop_connection(self) -> None:
        connection = self._latest()
        connection.drop()
        connection.session.connection_lost()

    def advance(self, seconds: float) -> None:
        self.clock.now += seconds
        for session_id, frames in self.server.tick().items():
            for frame in frames:
                self._connections[session_id].push(frame)
        for connection in self._connections.values():
            if connection.session.state is SessionState.CLOSED:
                connection.drop()

    def logs(self) -> str:
        return "\n".join(self._capture.lines)

    def session_state(self) -> str:
        return str(self._latest().session.state)
