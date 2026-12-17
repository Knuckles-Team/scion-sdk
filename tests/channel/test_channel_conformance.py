"""Every conformance vector passes against the fake connector (R945.4)."""

from __future__ import annotations

import pytest

from scion_sdk.testing.channel_fake import FakeChannelConnector
from scion_sdk.testing.channel_vectors import VECTORS, run_vectors


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.4")
async def test_vectors_and_hot_path_with_a_fake_connector() -> None:
    passed = await run_vectors(FakeChannelConnector)
    assert passed == [vector.name for vector in VECTORS]
    assert {
        "CHANNEL_MESSAGE_TOO_LARGE",
        "CHANNEL_BACKPRESSURE",
        "CHANNEL_RESUME_EXPIRED",
        "CHANNEL_KIND_UNKNOWN",
        "CHANNEL_STATE_ILLEGAL",
    } <= {vector.refusal for vector in VECTORS}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.4")
async def test_a_vector_fails_when_the_runtime_logs_a_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scion_sdk.channel.session as session_module

    original = session_module.ChannelSession.send

    def leaky(self, payload):  # type: ignore[no-untyped-def]
        session_module.logger.debug("sending %s", payload)
        return original(self, payload)

    monkeypatch.setattr(session_module.ChannelSession, "send", leaky)
    with pytest.raises(AssertionError, match="logged a payload"):
        await run_vectors(FakeChannelConnector, only=("payload_free_log",))
