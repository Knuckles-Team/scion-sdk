"""The channel server runtime on a fake clock (R945.2)."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from scion_sdk.channel.session import (
    QUEUE_FRAMES,
    ChannelRefusal,
    ChannelServer,
    ReplayRing,
    SessionEvent,
    SessionState,
    session_transition,
    validate_open_params,
)
from scion_sdk.channel.spec import ChannelSpec
from scion_sdk.testing.channel_fake import FakeClock


def _spec(**fields: Any) -> ChannelSpec:
    base: dict[str, Any] = {
        "kind": "terminal",
        "direction": "both",
        "framing": "text",
        "secret_bearing": True,
        "required_scope": "s",
        "max_message_bytes": 100,
        "replay_bytes": 300,
        "idle_timeout_s": 60,
    }
    return ChannelSpec(**{**base, **fields})


def _refusal(code: str, call: Any, *args: Any) -> None:
    with pytest.raises(ChannelRefusal) as raised:
        call(*args)
    assert raised.value.reason == code


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.2")
def test_sequence_replay_backpressure_and_heartbeat(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    clock = FakeClock()
    server = ChannelServer([_spec()], clock=clock)
    session = server.open("terminal", "alice", "t1")
    assert session.state is SessionState.OPEN
    assert len(session.session_id) == 32  # 128 random bits

    # numbering and order
    assert [session.send(f"m{n}" * 10) for n in range(1, 4)] == [1, 2, 3]
    assert [f.seq for f in session.drain()] == [1, 2, 3]

    # replay from a mid-ring sequence after a lost connection
    session.connection_lost()
    session.send("d" * 50)
    assert session.state is SessionState.DETACHED
    _, replay = server.resume(session.session_id, "alice", "t1", 2)
    assert [f.seq for f in replay] == [3, 4]
    assert session.state is SessionState.OPEN

    # the ring is bytes bounded: 300 bytes hold the last frames only
    for _ in range(8):
        session.send("e" * 100)
        session.drain()
    session.connection_lost()
    _refusal(
        "CHANNEL_RESUME_EXPIRED", server.resume, session.session_id, "alice", "t1", 0
    )
    assert session.state is SessionState.CLOSED

    # refusals: size, backpressure, kind
    session = server.open("terminal", "alice", "t1")
    _refusal("CHANNEL_MESSAGE_TOO_LARGE", session.send, "x" * 101)
    for _ in range(QUEUE_FRAMES):
        session.send("f")
    _refusal("CHANNEL_BACKPRESSURE", session.send, "f")
    _refusal("CHANNEL_KIND_UNKNOWN", server.open, "lsp", "alice", "t1")
    assert len(session.drain()) == QUEUE_FRAMES

    # heartbeat every 15 s; heartbeats do not reset the idle timer
    clock.now += 14
    assert server.tick() == {}
    clock.now += 1
    due = server.tick()
    assert [f.heartbeat for f in due[session.session_id]] == [True]
    clock.now += 30
    session.receive(1, "keystroke")  # a client message resets idle
    clock.now += 59
    server.tick()
    assert session.state is SessionState.OPEN
    clock.now += 1
    server.tick()
    assert session.state is SessionState.CLOSED

    # a secret bearing channel logs kind, sequence and size, never a payload
    session = server.open("terminal", "alice", "t1")
    session.send("TOPSECRET-PAYLOAD")
    session.receive(1, "TOPSECRET-INPUT")
    assert "TOPSECRET" not in caplog.text
    assert "kind=terminal" in caplog.text


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.2")
def test_resume_is_bound_to_the_principal_and_detached_sessions_expire() -> None:
    clock = FakeClock()
    server = ChannelServer([_spec(idle_timeout_s=30)], clock=clock)
    session = server.open("terminal", "alice", "t1")
    session.connection_lost()
    for who in (("bob", "t1"), ("alice", "t2")):
        _refusal("CHANNEL_RESUME_EXPIRED", server.resume, session.session_id, *who, 0)
    assert session.state is SessionState.DETACHED  # a stranger changes nothing
    _refusal("CHANNEL_RESUME_EXPIRED", server.resume, "0" * 32, "alice", "t1", 0)
    clock.now += 30
    server.tick()
    assert session.state is SessionState.CLOSED
    _refusal(
        "CHANNEL_RESUME_EXPIRED", server.resume, session.session_id, "alice", "t1", 0
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.2")
def test_one_transition_function_refuses_every_illegal_pair() -> None:
    legal = {
        (SessionState.OPENING, SessionEvent.ATTACHED): SessionState.OPEN,
        (SessionState.OPENING, SessionEvent.ADMIT_FAILED): SessionState.CLOSED,
        (SessionState.OPEN, SessionEvent.CONNECTION_LOST): SessionState.DETACHED,
        (SessionState.OPEN, SessionEvent.IDLE_TIMEOUT): SessionState.CLOSED,
        (SessionState.OPEN, SessionEvent.CLOSE_REQUESTED): SessionState.CLOSED,
        (SessionState.DETACHED, SessionEvent.RESUMED): SessionState.OPEN,
        (SessionState.DETACHED, SessionEvent.IDLE_TIMEOUT): SessionState.CLOSED,
        (SessionState.DETACHED, SessionEvent.REPLAY_EXPIRED): SessionState.CLOSED,
        (SessionState.DETACHED, SessionEvent.CLOSE_REQUESTED): SessionState.CLOSED,
    }
    for state in SessionState:
        for event in SessionEvent:
            if (state, event) in legal:
                assert session_transition(state, event) is legal[(state, event)]
            else:
                _refusal("CHANNEL_STATE_ILLEGAL", session_transition, state, event)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.2")
def test_client_messages_arrive_in_order_once_and_a_failed_admit_closes() -> None:
    seen: list[tuple[int, Any]] = []

    class Handler:
        def admit(self, session: Any, params: Any) -> None:
            if session.principal == "mallory":
                raise PermissionError("no")

        def on_message(self, session: Any, seq: int, payload: Any) -> None:
            seen.append((seq, payload))

        def on_close(self, session: Any) -> None:
            seen.append((-1, "closed"))

    server = ChannelServer([_spec()], {"terminal": Handler()}, FakeClock())
    with pytest.raises(PermissionError):
        server.open("terminal", "mallory", "t1")
    assert server.sessions() == []
    session = server.open("terminal", "alice", "t1")
    assert session.receive(1, "a") and not session.receive(
        1, "a"
    )  # a repeat is dropped
    _refusal("CHANNEL_STATE_ILLEGAL", session.receive, 3, "gap")
    session.close()
    _refusal("CHANNEL_STATE_ILLEGAL", session.receive, 2, "late")
    assert seen == [(1, "a"), (-1, "closed")]


def test_the_ring_holds_the_newest_bytes_and_refuses_a_gap() -> None:
    from scion_sdk.channel.session import ChannelFrame

    ring = ReplayRing(25)
    for n in range(1, 6):
        ring.add(ChannelFrame(n, "x"), 10)
    assert [f.seq for f in ring.after(3)] == [4, 5]
    assert ring.after(5) == []
    _refusal("CHANNEL_RESUME_EXPIRED", ring.after, 2)
    _refusal("CHANNEL_RESUME_EXPIRED", ring.after, 6)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.2")
def test_open_params_are_validated_passed_to_admit_and_bound_to_resume() -> None:
    from scion_sdk.channel.spec import OpenParam

    admitted: list[Any] = []

    class Handler:
        def admit(self, session: Any, params: Any) -> None:
            admitted.append(dict(params))

        def on_message(self, session: Any, seq: int, payload: Any) -> None:
            return None

        def on_close(self, session: Any) -> None:
            return None

    spec = _spec(
        open_params=(
            OpenParam(name="workspace_id", type="string", max_length=8),
            OpenParam(
                name="rows", type="integer", required=False, minimum=1, maximum=500
            ),
            OpenParam(name="login", type="boolean", required=False),
        )
    )
    server = ChannelServer([spec], {"terminal": Handler()}, FakeClock())
    for bad in (
        None,  # a required field is missing
        {"workspace_id": "w" * 9},
        {"workspace_id": "w", "extra": 1},
        {"workspace_id": 7},
        {"workspace_id": "w", "rows": 0},
        {"workspace_id": "w", "rows": 501},
        {"workspace_id": "w", "rows": True},
        {"workspace_id": "w", "login": "yes"},
    ):
        _refusal("CHANNEL_OPEN_PARAMS_INVALID", server.open, "terminal", "a", "t", bad)
    assert admitted == [] and server.sessions() == []
    session = server.open("terminal", "a", "t", {"workspace_id": "w1", "rows": 24})
    assert admitted == [{"workspace_id": "w1", "rows": 24}]
    assert dict(session.params) == admitted[0]
    session.connection_lost()
    _refusal(
        "CHANNEL_OPEN_PARAMS_INVALID",
        server.resume, session.session_id, "a", "t", 0, {"workspace_id": "w2"},
    )  # fmt: skip
    assert session.state is SessionState.DETACHED
    server.resume(session.session_id, "a", "t", 0, {"workspace_id": "w1", "rows": 24})
    assert session.state is SessionState.OPEN
    assert validate_open_params(spec, {"workspace_id": "w"}) == {"workspace_id": "w"}
    # a channel that declares no schema takes no parameters and stays compatible
    plain = ChannelServer([_spec()], clock=FakeClock())
    assert dict(plain.open("terminal", "a", "t").params) == {}
    _refusal("CHANNEL_OPEN_PARAMS_INVALID", plain.open, "terminal", "a", "t", {"x": 1})
