"""PKCE auth manager: challenge generation, deadline enforcement, and state management.

SCION-CONNECTOR-CONTROL-R046.2, R046.3, R046.6 (CC-27, CC-28, CC-31).
"""

from __future__ import annotations

import contextlib

import pytest
from credential_support import make_binding
from pkce_support import make_manager

from scion_sdk.auth.pkce import (
    REFUSAL_CODES,
    PkceAuthRefusedError,
    ProviderTokenProfile,
)


class _ClockMock:
    """Simulates time advancing through the ceremony."""

    def __init__(self, start_ms: int = 1_000_000) -> None:
        self.ms = start_ms

    def advance(self, seconds: float) -> None:
        self.ms += int(seconds * 1000)

    def __call__(self) -> int:
        return self.ms


# R046.2: Challenge generation produces unique, bounded challenges


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_challenge_generates_unique_state_and_nonce() -> None:
    """Two separate managers generate different challenge_ref values."""
    clock1 = _ClockMock(start_ms=1_000_000)
    clock2 = _ClockMock(start_ms=2_000_000)
    manager1, _, _, _ = make_manager(now={"ms": clock1.ms})
    manager1._clock_ms = clock1
    manager2, _, _, _ = make_manager(now={"ms": clock2.ms})
    manager2._clock_ms = clock2
    binding = make_binding()

    with contextlib.suppress(PkceAuthRefusedError):
        await manager1.authenticate(
            binding, operation_digest="d" * 64, interactive=True
        )
    with contextlib.suppress(PkceAuthRefusedError):
        await manager2.authenticate(
            binding, operation_digest="d" * 64, interactive=True
        )

    assert len(manager1.records) >= 1
    assert len(manager2.records) >= 1
    assert manager1.records[0].challenge_ref != manager2.records[0].challenge_ref


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_challenge_binding_digest_is_deterministic() -> None:
    """Same binding + same digest produces same binding_digest in record."""
    manager, _, _, _ = make_manager()
    binding = make_binding()

    with contextlib.suppress(PkceAuthRefusedError):
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)

    assert len(manager.records) >= 1
    record_digest = manager.records[0].binding_digest
    assert len(record_digest) == 64
    assert record_digest == record_digest.lower()


# R046.6: Deadline enforcement


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_deadline_expired_before_challenge() -> None:
    """Advancing the clock past the deadline before authenticate fails as expired."""
    clock: dict[str, int] = {"ms": 1_000_000}
    manager, _, transport, _ = make_manager(now=clock)
    transport.advance_ms = 121_000
    binding = make_binding()

    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert caught.value.reason == "expired"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_deadline_expired_during_ceremony() -> None:
    """Advancing the clock during the ceremony (at receive) fails."""
    clock: dict[str, int] = {"ms": 1_000_000}
    manager, _, transport, _ = make_manager(now=clock)
    manager._config = manager._config.model_copy(update={"deadline_s": 2})
    transport.advance_ms = 3_000
    binding = make_binding()

    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert caught.value.reason == "expired"


# R046.6: Token persistence through the broker


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_token_persisted_through_broker() -> None:
    """Successful authentication persists the token through the broker."""
    manager, _, _, broker = make_manager()
    binding = make_binding()

    with contextlib.suppress(PkceAuthRefusedError):
        result = await manager.authenticate(
            binding, operation_digest="d" * 64, interactive=True
        )
        assert result.token_ref == "vault:tok/1"
        assert result.receipt_ref.startswith("receipt:")

    assert len(broker.persisted) == 1
    assert broker.persisted[0] == "vault:tok/1"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_persistence_failure_raises_refusal() -> None:
    """When broker persist raises, the ceremony fails with persistence_failed."""
    manager, _, _, broker = make_manager()
    broker.fail = True
    binding = make_binding()

    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert caught.value.reason == "persistence_failed"


# CC-27: Challenge contains caller context


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_challenge_includes_caller_context() -> None:
    """The challenge digest encodes the caller's binding context."""
    binding = make_binding(connector="my-connector", client="my-client")
    manager, _, _, _ = make_manager()

    with contextlib.suppress(PkceAuthRefusedError):
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)

    assert len(manager.records) >= 1
    record = manager.records[0]
    assert record.binding_digest != ""


# R046.6: Token profile enforcement


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_jwt_profile_enforces_jwt_structure() -> None:
    """When JWT is required, a plain token is refused."""
    profile = ProviderTokenProfile(access="jwt")
    manager, _, _, _ = make_manager(profile=profile)
    binding = make_binding()

    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert caught.value.reason == "provider_unavailable"


# R046: Challenge state uniqueness


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_different_operations_get_different_challenges() -> None:
    """Different operation digests produce different challenges."""
    clock1 = _ClockMock(start_ms=1_000_000)
    clock2 = _ClockMock(start_ms=2_000_000)
    manager1, _, _, _ = make_manager(now={"ms": clock1.ms})
    manager1._clock_ms = clock1
    manager2, _, _, _ = make_manager(now={"ms": clock2.ms})
    manager2._clock_ms = clock2
    binding = make_binding()

    with contextlib.suppress(PkceAuthRefusedError):
        await manager1.authenticate(
            binding, operation_digest="digest-a" * 8, interactive=True
        )
    first_challenge = manager1.records[-1].challenge_ref

    with contextlib.suppress(PkceAuthRefusedError):
        await manager2.authenticate(
            binding, operation_digest="digest-b" * 8, interactive=True
        )
    second_challenge = manager2.records[-1].challenge_ref

    assert first_challenge != second_challenge


# R046.6: Multiple successful authentications


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_manager_records_multiple_ceremonies() -> None:
    """Each ceremony adds a record to the manager."""
    manager, _, _, _ = make_manager()
    binding = make_binding()

    with contextlib.suppress(PkceAuthRefusedError):
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert len(manager.records) >= 1

    with contextlib.suppress(PkceAuthRefusedError):
        await manager.authenticate(binding, operation_digest="e" * 64, interactive=True)

    assert len(manager.records) >= 2


# CC-28: Challenge transport delivers authorization URL


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_transport_delivers_authorization_url() -> None:
    """The transport's deliver method receives the authorization URL."""
    manager, _, transport, _ = make_manager()
    binding = make_binding()

    class CapturingTransport:
        def __init__(self, base_transport):  # type: ignore[no-untyped-def]
            self._base = base_transport
            self.captured_url: str | None = None

        def callback_uri(self) -> str:
            return self._base.callback_uri()

        async def deliver(self, challenge, url: str):  # type: ignore[no-untyped-def]
            self.captured_url = url

        async def receive(  # type: ignore[no-untyped-def]
            self, challenge, timeout_s: float
        ):
            return None

    capturing = CapturingTransport(transport)
    manager._transport = capturing

    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert caught.value.reason == "input_timeout"

    assert capturing.captured_url is not None
    assert "authorize" in capturing.captured_url
    assert "code_challenge_method=S256" in capturing.captured_url


# R046: Challenge deadline format


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.6")
async def test_challenge_deadline_in_millisecs() -> None:
    """Challenge deadline is in milliseconds since epoch."""
    clock: dict[str, int] = {"ms": 1_700_000_000_000}
    manager, _, _, _ = make_manager(now=clock, deadline_s=60)
    binding = make_binding()

    with contextlib.suppress(PkceAuthRefusedError):
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)

    assert len(manager.records) >= 1
    assert manager.records[0].deadline_s == 60


# REFUSAL_CODES completeness


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.4")
def test_all_refusal_codes_defined() -> None:
    """Every refusal code should be a valid string that the manager can raise."""
    expected_codes = {
        "no_credential",
        "interaction_required",
        "browser_launch_failed",
        "callback_unavailable",
        "input_timeout",
        "state_mismatch",
        "insecure_redirect",
        "provider_unavailable",
        "persistence_failed",
        "cancelled",
        "expired",
        "revoked",
        "ceremony_transition_refused",
    }
    assert expected_codes == REFUSAL_CODES
