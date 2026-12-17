"""The public channel names a host or a connector suite imports (R945.1 to R945.4)."""

from __future__ import annotations

import typing
from typing import Any

import pytest
from fastmcp import FastMCP

from scion_sdk.channel.client import (
    ChannelClient,
    ChannelConnection,
    ChannelTransport,
    ConnectionLostError,
    open_channel,
)
from scion_sdk.channel.session import (
    HEARTBEAT_INTERVAL_S,
    ChannelHandler,
    ChannelRefusal,
)
from scion_sdk.channel.spec import (
    IDLE_TIMEOUT_CEILING_S,
    MAX_MESSAGE_BYTES_CEILING,
    REPLAY_BYTES_CEILING,
    SECRET_BEARING_KINDS,
    ChannelDirection,
    ChannelFraming,
    ChannelKind,
    channels_body,
    declared_channels,
)
from scion_sdk.refusals import CLASSES, RefusalEntry, lookup
from scion_sdk.refusals.conformance import REPOSITORY_BY_ID_PREFIX
from scion_sdk.testing.channel_fake import FakeChannelConnector
from scion_sdk.testing.channel_vectors import VECTORS, ChannelHarness, Vector


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
def test_the_declared_vocabulary_and_ceilings() -> None:
    assert set(typing.get_args(ChannelKind)) == {
        "watch", "terminal", "lsp", "dap", "task", "collab", "presence",
    }  # fmt: skip
    assert set(typing.get_args(ChannelDirection)) == {
        "client_to_host", "host_to_client", "both",
    }  # fmt: skip
    assert set(typing.get_args(ChannelFraming)) == {"text", "binary", "json"}
    assert {"terminal", "lsp", "dap", "task"} == SECRET_BEARING_KINDS
    assert (MAX_MESSAGE_BYTES_CEILING, REPLAY_BYTES_CEILING) == (8 << 20, 16 << 20)
    assert IDLE_TIMEOUT_CEILING_S == 3600
    server: FastMCP[Any] = FastMCP("empty")
    assert channels_body(server) == [] and declared_channels(server) == ()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.3")
async def test_the_fake_serves_the_transport_and_connection_protocols() -> None:
    fake = FakeChannelConnector()
    try:
        transport: ChannelTransport = fake
        client = await open_channel(transport, "collab", fake.context)
        assert isinstance(client, ChannelClient)
        connection: ChannelConnection = await transport.open("collab", fake.context)
        assert connection.acked_seq == 0
        fake.drop_connection()
        with pytest.raises(ConnectionLostError):
            await connection.recv()
        harness: ChannelHarness = fake
        assert harness.kind == "collab" and isinstance(VECTORS[0], Vector)
        assert HEARTBEAT_INTERVAL_S == 15.0
        assert isinstance(ChannelRefusal("CHANNEL_KIND_UNKNOWN"), Exception)
        assert ChannelHandler is not None
    finally:
        fake.dispose()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.10")
def test_the_registry_vocabulary() -> None:
    entry = lookup("FILE_CONFLICT")
    assert isinstance(entry, RefusalEntry) and entry.refusal_class in CLASSES
    assert REPOSITORY_BY_ID_PREFIX["IDE-"] == "arbora-ide"
