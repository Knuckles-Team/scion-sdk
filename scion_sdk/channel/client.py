"""The channel client adapter (SCION-CONNECTOR-CONTROL-R945.3).

``open_channel`` reads the ``channels`` list of a connector's handshake, refuses
an undeclared kind and opens the channel through a :class:`ChannelTransport`
(the connector's channel route). The verified principal and tenant travel as
the call context, never as a message field. After a lost connection the client
makes one resume attempt from the last received sequence number and resends
the messages the host did not take; a failed attempt closes the channel.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from scion_sdk.channel.session import (
    ChannelFrame,
    ChannelRefusal,
    ReplayRing,
    payload_size,
)
from scion_sdk.channel.spec import ChannelSpec
from scion_sdk.exceptions import RefusalError

__all__ = [
    "ChannelCallContext",
    "ChannelClient",
    "ChannelConnection",
    "ChannelTransport",
    "ConnectionLostError",
    "open_channel",
]

logger = logging.getLogger(__name__)

_UNAVAILABLE = (ConnectionError, OSError, TimeoutError)


class ConnectionLostError(ConnectionError):
    """The connection dropped; the session may still be held by the host."""


@dataclass(frozen=True)
class ChannelCallContext:
    """The verified caller. Passed beside the call, never inside a message."""

    principal: str
    tenant: str


class ChannelConnection(Protocol):
    """One live connection to a session."""

    session_id: str
    #: The newest client message the host holds (0 on a new session).
    acked_seq: int

    async def send(self, seq: int, payload: Any) -> None: ...

    async def recv(self) -> ChannelFrame:
        """The next frame; raises :class:`ConnectionLostError` when it drops."""
        ...

    async def close(self) -> None: ...


class ChannelTransport(Protocol):
    """The connector's channel route as the adapter sees it."""

    async def handshake(self) -> Mapping[str, Any]:
        """The body of ``connector://resources``."""
        ...

    async def open(
        self,
        kind: str,
        context: ChannelCallContext,
        params: Mapping[str, Any] | None = None,
    ) -> ChannelConnection:
        """Open with the open parameters the spec declares (none when it declares none)."""
        ...

    async def resume(
        self,
        session_id: str,
        from_seq: int,
        context: ChannelCallContext,
        params: Mapping[str, Any] | None = None,
    ) -> ChannelConnection:
        """Reattach with the same open parameters; replayed messages arrive through ``recv``."""
        ...


def _unavailable(error: BaseException) -> ChannelRefusal:
    return ChannelRefusal(
        "CLIENT_UNAVAILABLE", f"the connector did not answer ({type(error).__name__})"
    )


class ChannelClient:
    """An open channel. Messages are numbered from 1 in each direction."""

    def __init__(
        self,
        transport: ChannelTransport,
        spec: ChannelSpec,
        context: ChannelCallContext,
        connection: ChannelConnection,
        params: Mapping[str, Any] | None = None,
    ) -> None:
        self.spec = spec
        self._params = dict(params or {})
        self.heartbeats = 0
        self._transport = transport
        self._context = context
        self._connection = connection
        self._sent = ReplayRing(spec.replay_bytes)
        self._out_seq = connection.acked_seq
        self._last_seq = 0
        self._closed = False

    @property
    def session_id(self) -> str:
        return self._connection.session_id

    @property
    def last_received(self) -> int:
        return self._last_seq

    @property
    def closed(self) -> bool:
        return self._closed

    def _live(self) -> None:
        if self._closed:
            raise ChannelRefusal("CHANNEL_STATE_ILLEGAL", "the channel is closed")

    async def send(self, payload: Any) -> int:
        """Send one message; returns its sequence number."""
        self._live()
        size = payload_size(payload, self.spec.framing)
        if size > self.spec.max_message_bytes:
            raise ChannelRefusal(
                "CHANNEL_MESSAGE_TOO_LARGE",
                f"{size} bytes exceed {self.spec.max_message_bytes}",
            )
        self._out_seq += 1
        seq = self._out_seq
        self._sent.add(ChannelFrame(seq, payload), size)
        logger.debug("channel kind=%s out seq=%d size=%d", self.spec.kind, seq, size)
        try:
            await self._connection.send(seq, payload)
        except ConnectionLostError:
            await self._recover()  # resends this message with the unacknowledged ones
        return seq

    async def receive(self) -> ChannelFrame:
        """The next numbered message, in order and once. Heartbeats are counted."""
        while True:
            self._live()
            try:
                frame = await self._connection.recv()
            except ConnectionLostError:
                await self._recover()
                continue
            if frame.heartbeat:
                self.heartbeats += 1
                continue
            if frame.seq <= self._last_seq:
                continue
            if frame.seq != self._last_seq + 1:
                await self.close()
                raise ChannelRefusal(
                    "CHANNEL_STATE_ILLEGAL", f"expected message {self._last_seq + 1}"
                )
            self._last_seq = frame.seq
            logger.debug("channel kind=%s in seq=%d", self.spec.kind, frame.seq)
            return frame

    async def resume(self, session_id: str, from_seq: int) -> None:
        """Reattach to ``session_id`` after message ``from_seq``; one attempt."""
        self._last_seq = from_seq
        await self._attempt(session_id)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(*_UNAVAILABLE):
            await self._connection.close()

    async def _recover(self) -> None:
        await self._attempt(self._connection.session_id)

    async def _attempt(self, session_id: str) -> None:
        try:
            connection = await self._transport.resume(
                session_id, self._last_seq, self._context, self._params
            )
            self._connection = connection
            self._out_seq = max(self._out_seq, connection.acked_seq)
            for frame in self._sent.after(
                min(connection.acked_seq, self._sent.last_seq)
            ):
                await connection.send(frame.seq, frame.payload)
        except RefusalError:
            self._closed = True
            raise
        except _UNAVAILABLE as error:
            self._closed = True
            raise _unavailable(error) from error


async def open_channel(
    transport: ChannelTransport,
    kind: str,
    context: ChannelCallContext,
    params: Mapping[str, Any] | None = None,
) -> ChannelClient:
    """Open the channel ``kind`` the connector declared in its handshake."""
    try:
        handshake = await transport.handshake()
    except _UNAVAILABLE as error:
        raise _unavailable(error) from error
    declared = {entry["kind"]: entry for entry in handshake.get("channels", [])}
    if kind not in declared:
        raise ChannelRefusal(
            "CHANNEL_KIND_UNKNOWN", f"channel kind {kind!r} is not declared"
        )
    spec = ChannelSpec.model_validate(declared[kind])
    try:
        connection = await transport.open(kind, context, params)
    except _UNAVAILABLE as error:
        raise _unavailable(error) from error
    return ChannelClient(transport, spec, context, connection, params)
