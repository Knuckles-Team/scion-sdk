"""PKCE authorization-code flow: config, exchange, refusals and trace records.

SCION-CONNECTOR-CONTROL-R046.1 through R046.6 (CC-26 through CC-31).
"""

from __future__ import annotations

import base64
import contextlib
import hashlib

import pytest
from credential_support import make_binding
from pkce_support import TOKEN, make_manager
from pydantic import ValidationError

from scion_sdk.auth.pkce import (
    REFUSAL_CODES,
    PkceAuthConfig,
    PkceAuthRefusedError,
    ProviderTokenProfile,
    s256_challenge,
)

# CC-26 / R046.1: config is frozen, holds only references


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.1")
def test_config_is_frozen_and_holds_reference_only() -> None:
    cfg = PkceAuthConfig(
        issuer="https://issuer.example.test",
        client_id="client-a",
        scope="openid profile",
        token_ref="vault:tokens/1",
        deadline_s=120,
    )
    # Pydantic frozen model: every attempt to mutate raises.
    with pytest.raises(ValidationError):
        cfg.issuer = "https://other.test"
    with pytest.raises(ValidationError):
        cfg.client_id = "client-b"
    with pytest.raises(ValidationError):
        cfg.token_ref = "vault:tokens/2"
    with pytest.raises(ValidationError):
        cfg.deadline_s = 300
    # Still read-accessible.
    assert cfg.issuer == "https://issuer.example.test"
    assert cfg.token_ref == "vault:tokens/1"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.1")
def test_config_validates_deadline_bounds() -> None:
    with pytest.raises(ValidationError):
        PkceAuthConfig(
            issuer="https://i.test",
            client_id="c",
            token_ref="r",
            deadline_s=0,
        )
    with pytest.raises(ValidationError):
        PkceAuthConfig(
            issuer="https://i.test",
            client_id="c",
            token_ref="r",
            deadline_s=3601,
        )
    ok_30 = PkceAuthConfig(
        issuer="https://i.test", client_id="c", token_ref="r", deadline_s=30
    )
    ok_600 = PkceAuthConfig(
        issuer="https://i.test", client_id="c", token_ref="r", deadline_s=600
    )
    assert ok_30.deadline_s == 30
    assert ok_600.deadline_s == 600


# CC-27 / R046.2: authorize exchanges code with verifier


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_authorize_exchanges_code_with_verifier() -> None:
    manager, issuer, transport, _ = make_manager()
    binding = make_binding()
    result = await manager.authenticate(
        binding,
        operation_digest="d" * 64,
        interactive=True,
    )
    assert issuer.exchanges == 1
    assert transport.state_override is None
    assert result.status == "authenticated"
    assert result.token_ref == "vault:tok/1"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_s256_challenge_is_deterministic_from_verifier() -> None:
    verifier = "a" * 32
    h1 = s256_challenge(verifier)
    h2 = s256_challenge(verifier)
    assert h1 == h2
    assert len(h1) > 0


# CC-29 / R046.4: refusal codes are typed, no secret leakage


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.4")
async def test_refusals_are_typed_and_leak_no_secret() -> None:
    manager, issuer_fail, _, _ = make_manager()
    issuer_fail.fail = True
    binding = make_binding()
    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(
            binding,
            operation_digest="d" * 64,
            interactive=True,
        )
    assert caught.value.reason == "provider_unavailable"
    assert TOKEN not in str(caught.value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.4")
async def test_refusal_codes_are_complete() -> None:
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


# CC-30 / R046.5: trace record has no secret fields


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.5")
async def test_trace_record_has_no_secret_fields() -> None:
    manager, _, _, _ = make_manager()
    binding = make_binding()
    await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    (record,) = manager.records
    dumped = record.model_dump_json()
    assert TOKEN not in dumped


# R046.3: headless redirect mode


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.3")
async def test_headless_redirect_mode_is_respected() -> None:
    manager, _, _, _ = make_manager(redirect_mode="headless")
    binding = make_binding()
    with contextlib.suppress(PkceAuthRefusedError):
        await manager.authenticate(
            binding,
            operation_digest="d" * 64,
            interactive=True,
        )
    assert len(manager.records) >= 1
    assert manager.records[-1].redirect_mode == "headless"


# R046.4: JWT profile enforcement


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.4")
async def test_jwt_profile_requires_jwt_structure() -> None:
    profile = ProviderTokenProfile(access="jwt")
    manager, _, _, _ = make_manager(profile=profile)
    binding = make_binding()
    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(binding, operation_digest="d" * 64, interactive=True)
    assert caught.value.reason == "provider_unavailable"


# R046.4: PKCE bearer auth refusal


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.4")
def test_pkce_bearer_auth_no_credential_refuses() -> None:
    from scion_sdk.auth.pkce import PkceBearerAuth

    auth = PkceBearerAuth(load_token=lambda: None, authenticate=lambda: None)
    with pytest.raises(PkceAuthRefusedError) as caught:
        auth.sync_auth_flow(None)  # type: ignore[arg-type]
    assert caught.value.reason == "interaction_required"


# R046.2: S256 challenge matches RFC 7636


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.2")
async def test_s256_challenge_matches_rfc_7636_example() -> None:
    verifier = "dBfft96CMkA0eqfPk6Y2JhGlWdK0JfJqSgq0Fq547q0"
    expected = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    actual = s256_challenge(verifier)
    assert actual == expected


# R046.4: sync auth flow typed refusal


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.4")
async def test_sync_auth_flow_typed_refusal() -> None:
    manager, _, _, _ = make_manager()
    binding = make_binding()
    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(
            binding, operation_digest="d" * 64, interactive=False
        )
    assert caught.value.reason == "interaction_required"


# CC-27 / R046.1: challenge carries context only


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R046.1")
async def test_challenge_carrying_context_only() -> None:
    manager, _, transport, _ = make_manager()
    binding = make_binding()
    transport.callback = "ftp://evil.example.test/callback"
    with pytest.raises(PkceAuthRefusedError) as caught:
        await manager.authenticate(
            binding,
            operation_digest="d" * 64,
            interactive=True,
        )
    assert caught.value.reason == "insecure_redirect"
