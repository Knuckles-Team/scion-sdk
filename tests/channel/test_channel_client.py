"""The channel client adapter relays, resumes once and refuses (R945.3)."""

from __future__ import annotations

from typing import Any

import pytest

from scion_sdk.channel.client import ChannelCallContext, open_channel
from scion_sdk.channel.session import ChannelRefusal, SessionState
from scion_sdk.testing.channel_fake import FakeChannelConnector


async def _refused(code: str, awaited: Any) -> None:
    with pytest.raises(ChannelRefusal) as raised:
        await awaited
    assert raised.value.reason == code


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.3")
async def test_client_relays_resumes_once_and_refuses_undeclared_kinds() -> None:
    fake = FakeChannelConnector()
    try:
        client = await open_channel(fake, "collab", fake.context)
        assert await client.send({"n": 1}) == 1
        assert (await client.receive()).payload == {"n": 1}

        # drop mid-stream: one resume, no duplicate and no gap
        fake.server_send({"n": "a"})
        fake.drop_connection()
        fake.server_send({"n": "b"})
        await client.send({"n": 2})
        got = [(await client.receive()) for _ in range(3)]
        assert [(f.seq, f.payload) for f in got] == [
            (2, {"n": "a"}),
            (3, {"n": "b"}),
            (4, {"n": 2}),
        ]
        assert fake.resumes == 1

        # an unreachable connector at the one attempt: the channel closes
        fake.drop_connection()
        fake.fail_next_resume = True
        await _refused("CLIENT_UNAVAILABLE", client.receive())
        assert client.closed and fake.resumes == 2  # no second attempt

        # each undeclared kind and an unreachable handshake refuse
        await _refused("CHANNEL_KIND_UNKNOWN", open_channel(fake, "dap", fake.context))
    finally:
        fake.dispose()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.3")
async def test_the_principal_travels_as_call_context_and_never_in_a_message() -> None:
    fake = FakeChannelConnector()
    try:
        client = await open_channel(fake, "collab", ChannelCallContext("p1", "t9"))
        await client.send("hello")
        frame = await client.receive()
        assert frame.to_wire() == {"seq": 1, "payload": "hello"}
        session = fake.server.sessions()[0]
        assert (session.principal, session.tenant) == ("p1", "t9")
        await client.close()
        assert session.state is SessionState.CLOSED
    finally:
        fake.dispose()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.3")
async def test_a_second_loss_gets_its_own_resume_attempt() -> None:
    fake = FakeChannelConnector()
    try:
        client = await open_channel(fake, "collab", fake.context)
        for expected in (1, 2):
            fake.drop_connection()
            fake.server_send(f"m{expected}")
            assert (await client.receive()).seq == expected
        assert fake.resumes == 2
    finally:
        fake.dispose()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.3")
async def test_an_unreachable_handshake_refuses_client_unavailable() -> None:
    class Down:
        async def handshake(self) -> dict[str, Any]:
            raise ConnectionError("down")

    await _refused(
        "CLIENT_UNAVAILABLE",
        open_channel(Down(), "collab", ChannelCallContext("p", "t")),  # type: ignore[arg-type]
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.3")
async def test_open_params_travel_with_open_and_every_resume() -> None:
    fake = FakeChannelConnector()
    try:
        await _refused(
            "CHANNEL_OPEN_PARAMS_INVALID",
            open_channel(fake, "collab", fake.context, fake.invalid_params),
        )
        client = await open_channel(fake, "collab", fake.context, fake.valid_params)
        assert dict(fake.server.sessions()[0].params) == fake.valid_params
        fake.drop_connection()
        fake.server_send("m")
        assert (await client.receive()).seq == 1  # the resume repeated the parameters
    finally:
        fake.dispose()
