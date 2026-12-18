"""Conformance vectors every channel connector passes (SCION-CONNECTOR-CONTROL-R945.4).

Each vector is one coroutine that drives a :class:`ChannelHarness` through the
real client adapter and asserts one behaviour of ``connector-channels.md``.
A connector's suite supplies a harness around its own channel route and runs
``VECTORS``. The reference harness is
:class:`scion_sdk.testing.channel_fake.FakeChannelConnector`.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from scion_sdk.channel.client import (
    ChannelCallContext,
    ChannelClient,
    ChannelTransport,
    open_channel,
)
from scion_sdk.channel.session import (
    ChannelRefusal,
    SessionEvent,
    SessionState,
    session_transition,
)

__all__ = ["VECTORS", "ChannelHarness", "Vector", "run_vectors"]

_SECRET = "s3cret-marker-9f2"  # sanitizer:ignore - synthetic canary the vector searches the logs for  # nosec B105


class ChannelHarness(Protocol):
    """What a connector suite provides around its own channel route."""

    #: A declared kind with direction ``both`` that is not secret bearing.
    kind: str
    #: A declared kind with ``secret_bearing`` true.
    secret_kind: str
    context: ChannelCallContext
    other_context: ChannelCallContext
    #: A declared kind with an ``open_params`` schema, or ``None`` when no kind has one.
    params_kind: str | None
    #: Open parameters that pass the schema of ``params_kind``.
    valid_params: Mapping[str, Any]
    #: Open parameters that fail it (a bound broken or a field undeclared).
    invalid_params: Mapping[str, Any]

    @property
    def transport(self) -> ChannelTransport: ...

    def server_send(self, payload: Any) -> int:
        """The host emits one message on the newest session; raises its refusal."""
        ...

    def drop_connection(self) -> None:
        """Lose the connection of the newest session without closing it."""
        ...

    def advance(self, seconds: float) -> None:
        """Move the host clock and apply time (heartbeats, idle timeouts)."""
        ...

    def logs(self) -> str:
        """Everything the host and adapter logged so far."""
        ...


@dataclass(frozen=True)
class Vector:
    name: str
    #: The refusal code the vector expects, or ``None`` when it expects none.
    refusal: str | None
    run: Callable[[ChannelHarness], Awaitable[None]]


async def _open(h: ChannelHarness, kind: str | None = None) -> ChannelClient:
    return await open_channel(h.transport, kind or h.kind, h.context)


def _payload(client: ChannelClient, size: int, fill: str = "x") -> Any:
    """A payload of about ``size`` wire bytes in the channel's framing."""
    if client.spec.framing == "binary":
        return fill.encode() * size
    return fill * (size - 2 if client.spec.framing == "json" else size)


def _ensure(condition: bool, message: str) -> None:
    """Fail the vector (an explicit raise, so it survives ``python -O``)."""
    if not condition:
        raise AssertionError(message)


async def _expect(code: str, awaited: Awaitable[Any]) -> None:
    try:
        await awaited
    except ChannelRefusal as refusal:
        _ensure(refusal.reason == code, f"expected {code}, got {refusal.reason}")
        return
    raise AssertionError(f"expected {code}, got no refusal")


async def numbering(h: ChannelHarness) -> None:
    client = await _open(h)
    for expected in (1, 2, 3):
        _ensure(
            h.server_send(f"m{expected}") == expected,
            "vector check failed: h.server_send(f'm{expected}') == expected",
        )
    got = [(await client.receive()).seq for _ in range(3)]
    _ensure(got == [1, 2, 3], "vector check failed: got == [1, 2, 3]")
    _ensure(
        await client.send("a") == 1, "vector check failed: await client.send('a') == 1"
    )
    _ensure(
        await client.send("b") == 2, "vector check failed: await client.send('b') == 2"
    )
    _ensure(
        [(await client.receive()).payload for _ in range(2)] == ["a", "b"],
        "vector check failed: [(await client.receive()).payload for _ in range(2)] == ['a', 'b']",
    )


async def replay_expired(h: ChannelHarness) -> None:
    client = await _open(h)
    size = client.spec.max_message_bytes // 2
    frames = client.spec.replay_bytes // size + 2
    for _ in range(frames):
        h.server_send(_payload(client, size))
    h.drop_connection()
    await _expect("CHANNEL_RESUME_EXPIRED", client.resume(client.session_id, 0))
    _ensure(client.closed, "vector check failed: client.closed")


async def oversize(h: ChannelHarness) -> None:
    client = await _open(h)
    big = _payload(client, client.spec.max_message_bytes + 1)
    await _expect("CHANNEL_MESSAGE_TOO_LARGE", client.send(big))
    await _expect("CHANNEL_MESSAGE_TOO_LARGE", _raise_sync(h.server_send, big))


async def _raise_sync(function: Callable[[Any], Any], argument: Any) -> None:
    function(argument)


async def backpressure(h: ChannelHarness) -> None:
    client = await _open(h)
    sent = 0
    try:
        while sent < 10_000:
            h.server_send("f")
            sent += 1
    except ChannelRefusal as refusal:
        _ensure(
            refusal.reason == "CHANNEL_BACKPRESSURE",
            "vector check failed: refusal.reason == 'CHANNEL_BACKPRESSURE'",
        )
    else:
        raise AssertionError("expected CHANNEL_BACKPRESSURE, got no refusal")
    _ensure(sent == 256, f"the queue holds 256 frames, not {sent}")
    _ensure(
        (await client.receive()).seq == 1,
        "vector check failed: (await client.receive()).seq == 1",
    )


async def heartbeat(h: ChannelHarness) -> None:
    client = await _open(h)
    h.advance(15)
    h.server_send("after-heartbeat")
    _ensure(
        (await client.receive()).seq == 1,
        "vector check failed: (await client.receive()).seq == 1",
    )
    _ensure(client.heartbeats == 1, "vector check failed: client.heartbeats == 1")


async def resume_without_gap_or_duplicate(h: ChannelHarness) -> None:
    client = await _open(h)
    for n in (1, 2):
        h.server_send(f"m{n}")
    _ensure(
        (await client.receive()).seq == 1,
        "vector check failed: (await client.receive()).seq == 1",
    )
    h.drop_connection()
    h.server_send("m3")  # emitted while detached
    await client.send("while-away")  # lost connection: one resume, then resent
    seqs = [(await client.receive()).seq for _ in range(3)]
    _ensure(
        seqs == [2, 3, 4], f"expected [2, 3, 4], got {seqs}"
    )  # m2, m3 replayed once, then the echo
    _ensure(client.last_received == 4, "vector check failed: client.last_received == 4")


async def failed_resume_closes_the_channel(h: ChannelHarness) -> None:
    client = await _open(h)
    h.drop_connection()
    h.advance(client.spec.idle_timeout_s + 1)  # detached past its idle timeout
    await _expect("CHANNEL_RESUME_EXPIRED", client.receive())  # the one attempt fails
    _ensure(client.closed, "vector check failed: client.closed")
    await _expect("CHANNEL_STATE_ILLEGAL", client.send("late"))


async def resume_by_another_principal(h: ChannelHarness) -> None:
    client = await _open(h)
    h.drop_connection()
    await _expect(
        "CHANNEL_RESUME_EXPIRED",
        _resume_as(h, client.session_id, h.other_context),
    )
    # the owner still resumes: the refused attempt did not touch the session
    await client.resume(client.session_id, 0)


async def _resume_as(
    h: ChannelHarness, session_id: str, who: ChannelCallContext
) -> None:
    await h.transport.resume(session_id, 0, who)


async def illegal_state_event(h: ChannelHarness) -> None:
    for state, event in (
        (SessionState.OPENING, SessionEvent.CLOSE_REQUESTED),
        (SessionState.OPEN, SessionEvent.RESUMED),
        (SessionState.CLOSED, SessionEvent.ATTACHED),
    ):
        try:
            session_transition(state, event)
        except ChannelRefusal as refusal:
            _ensure(
                refusal.reason == "CHANNEL_STATE_ILLEGAL",
                "vector check failed: refusal.reason == 'CHANNEL_STATE_ILLEGAL'",
            )
        else:
            raise AssertionError(f"{state}+{event} must be illegal")
    client = await _open(h)
    await client.close()
    await _expect("CHANNEL_STATE_ILLEGAL", client.send("after close"))


async def unknown_kind(h: ChannelHarness) -> None:
    await _expect(
        "CHANNEL_KIND_UNKNOWN", open_channel(h.transport, "undeclared", h.context)
    )


async def payload_free_log(h: ChannelHarness) -> None:
    client = await _open(h, h.secret_kind)
    await client.send(_SECRET)
    h.server_send(_SECRET)
    await client.receive()
    await client.receive()
    _ensure(_SECRET not in h.logs(), "a secret bearing channel logged a payload")


async def open_params(h: ChannelHarness) -> None:
    kind = h.params_kind
    if kind is None:
        return
    await _expect(
        "CHANNEL_OPEN_PARAMS_INVALID",
        open_channel(h.transport, kind, h.context, h.invalid_params),
    )
    await _expect(
        "CHANNEL_OPEN_PARAMS_INVALID",
        open_channel(h.transport, kind, h.context, {"undeclared_field": 1}),
    )
    client = await open_channel(h.transport, kind, h.context, h.valid_params)
    h.drop_connection()
    h.server_send("after-loss")
    _ensure(
        (await client.receive()).seq == 1,
        "vector check failed: (await client.receive()).seq == 1",
    )  # the resume carried the same parameters
    # a resume with other parameters is refused and leaves the session alone
    h.drop_connection()
    await _expect(
        "CHANNEL_OPEN_PARAMS_INVALID",
        h.transport.resume(client.session_id, 0, h.context, {"undeclared_field": 1}),
    )
    await client.resume(client.session_id, 1)


async def idle_session_closes(h: ChannelHarness) -> None:
    client = await _open(h)
    h.advance(client.spec.idle_timeout_s + 1)
    await _expect("CHANNEL_RESUME_EXPIRED", client.receive())


VECTORS: tuple[Vector, ...] = (
    Vector("numbering", None, numbering),
    Vector("replay_expired", "CHANNEL_RESUME_EXPIRED", replay_expired),
    Vector("oversize", "CHANNEL_MESSAGE_TOO_LARGE", oversize),
    Vector("backpressure", "CHANNEL_BACKPRESSURE", backpressure),
    Vector("heartbeat", None, heartbeat),
    Vector("resume", None, resume_without_gap_or_duplicate),
    Vector(
        "failed_resume_closes",
        "CHANNEL_RESUME_EXPIRED",
        failed_resume_closes_the_channel,
    ),
    Vector(
        "resume_other_principal", "CHANNEL_RESUME_EXPIRED", resume_by_another_principal
    ),
    Vector("illegal_state", "CHANNEL_STATE_ILLEGAL", illegal_state_event),
    Vector("unknown_kind", "CHANNEL_KIND_UNKNOWN", unknown_kind),
    Vector("payload_free_log", None, payload_free_log),
    Vector("open_params", "CHANNEL_OPEN_PARAMS_INVALID", open_params),
    Vector("idle_close", "CHANNEL_RESUME_EXPIRED", idle_session_closes),
)


async def run_vectors(
    make_harness: Callable[[], ChannelHarness],
    only: tuple[str, ...] | None = None,
) -> list[str]:
    """Run each vector on a fresh harness; returns the names that passed."""
    passed: list[str] = []
    for vector in VECTORS:
        if only is not None and vector.name not in only:
            continue
        harness = make_harness()
        try:
            await vector.run(harness)
        finally:
            getattr(harness, "dispose", lambda: None)()
        passed.append(vector.name)
    return passed
