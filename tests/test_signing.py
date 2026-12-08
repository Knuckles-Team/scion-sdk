"""Ed25519 datapoint signing: round trip, tamper detection and fail-closed verify."""

from __future__ import annotations

import base64
import json

import pytest

from scion_sdk import signing

SEED = bytes(range(32))


def _table_b64(entries: dict[str, dict[str, object]]) -> str:
    return base64.b64encode(json.dumps(entries).encode()).decode()


@pytest.fixture(autouse=True)
def _clean_knobs(monkeypatch: pytest.MonkeyPatch) -> None:
    for knob in (
        signing.KEY_ID_SETTING,
        signing.KEY_EPOCH_SETTING,
        signing.KEY_TABLE_SETTING,
        signing.PQ_SCHEME_SETTING,
    ):
        monkeypatch.delenv(knob, raising=False)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R901")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R901.2")
def test_signature_round_trips_over_canonical_json() -> None:
    public = signing.public_key_b64(SEED)
    signature = signing.sign_datapoint({"b": 2, "a": 1}, SEED)
    assert signing.verify_datapoint({"a": 1, "b": 2}, signature, public)
    assert signing.verify_datapoint('{"a":1,"b":2}', signature, public)


# spec: SCION-CONNECTOR-CONTROL-R901.4
@pytest.mark.parametrize(
    ("datapoint", "signature", "public"),
    [
        ({"a": 2}, "good", "good"),
        ({"a": 1}, "AAAA", "good"),
        ({"a": 1}, "good", signing.public_key_b64(bytes(32))),
        ({"a": 1}, "", "good"),
        ({"a": 1}, "good", "not base64!"),
    ],
)
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R901.5")
def test_any_mismatch_fails_closed(
    datapoint: object, signature: str, public: str
) -> None:
    good_sig = signing.sign_datapoint({"a": 1}, SEED)
    good_pub = signing.public_key_b64(SEED)
    signature = good_sig if signature == "good" else signature
    public = good_pub if public == "good" else public
    assert signing.verify_datapoint(datapoint, signature, public) is False


# spec: SCION-CONNECTOR-CONTROL-R901.4, SCION-CONNECTOR-CONTROL-R901.6
def test_configured_seed_is_used_and_malformed_seed_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(signing.SEED_SETTING, raising=False)
    assert signing.is_configured() is False
    assert signing.verify_datapoint(
        "x", signing.sign_datapoint("x"), signing.public_key_b64()
    )
    monkeypatch.setenv(signing.SEED_SETTING, base64.b64encode(SEED).decode())
    assert signing.is_configured() is True
    assert signing.public_key_b64() == signing.public_key_b64(SEED)
    monkeypatch.setenv(signing.SEED_SETTING, base64.b64encode(b"short").decode())
    with pytest.raises(signing.SigningKeyError):
        signing.sign_datapoint("x")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R901.3")
def test_configured_signing_seed_reads_through_sdk_setting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    real_setting = signing.setting

    def setting(name: str, *args: object, **kwargs: object) -> object:
        calls.append(name)
        return real_setting(name, *args, **kwargs)

    monkeypatch.setattr(signing, "setting", setting)
    monkeypatch.setenv(signing.SEED_SETTING, base64.b64encode(SEED).decode())

    assert signing.public_key_b64() == signing.public_key_b64(SEED)
    assert signing.SEED_SETTING in calls


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R901.7")
def test_rotation_window_accepts_a_retiring_key_and_refuses_outside_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    retiring_seed = bytes(range(32))
    joined_seed = bytes(range(1, 33))
    retiring_id = signing.public_key_b64(retiring_seed)
    joined_id = signing.public_key_b64(joined_seed)

    retiring_env = signing.sign_envelope({"v": 1}, retiring_seed)
    assert retiring_env["key_id"] == retiring_id
    assert retiring_env["epoch"] == 1
    joined_env = signing.sign_envelope({"v": 1}, joined_seed, key_id=joined_id, epoch=2)

    window = _table_b64(
        {
            retiring_id: {"public_key": retiring_id, "epoch": 1},
            joined_id: {"public_key": joined_id, "epoch": 2},
        }
    )
    assert signing.verify_envelope(retiring_env, window) is True
    assert signing.verify_envelope(joined_env, window) is True

    # The retiring key leaves the table: its envelope refuses, the new key
    # keeps verifying.
    switchover = _table_b64({joined_id: {"public_key": joined_id, "epoch": 2}})
    assert signing.verify_envelope(retiring_env, switchover) is False
    assert signing.verify_envelope(joined_env, switchover) is True

    # Outside the window: an unknown key, an epoch the entry does not name,
    # and a malformed envelope all fail closed.
    stale = _table_b64({retiring_id: {"public_key": retiring_id, "epoch": 2}})
    assert signing.verify_envelope(retiring_env, stale) is False
    assert signing.verify_envelope({**joined_env, "epoch": 3}, switchover) is False
    assert (
        signing.verify_envelope(
            {"datapoint": "{}", "key_id": "unknown", "epoch": 1}, switchover
        )
        is False
    )
    assert signing.verify_envelope({"key_id": joined_id}, switchover) is False

    # The knobs override the defaults, and the table knob is the window.
    monkeypatch.setenv(signing.KEY_ID_SETTING, "kid-9")
    monkeypatch.setenv(signing.KEY_EPOCH_SETTING, "9")
    monkeypatch.setenv(signing.KEY_TABLE_SETTING, window)
    overridden = signing.sign_envelope({"v": 1}, retiring_seed)
    assert overridden["key_id"] == "kid-9"
    assert overridden["epoch"] == 9
    assert signing.verify_envelope(retiring_env) is True

    # A non-positive or non-integer epoch refuses at signing.
    for bad in (0, -1, True, 1.5, "abc", "1.5"):
        with pytest.raises(signing.SigningKeyError) as refused:
            signing.sign_envelope({"v": 1}, retiring_seed, epoch=bad)
        assert refused.value.code == "SIGNING_KEY_EPOCH_INVALID"
    monkeypatch.setenv(signing.KEY_EPOCH_SETTING, "0")
    with pytest.raises(signing.SigningKeyError) as refused:
        signing.sign_envelope({"v": 1}, retiring_seed)
    assert refused.value.code == "SIGNING_KEY_EPOCH_INVALID"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R901.8")
def test_transition_window_verifies_either_scheme_from_the_epoch_table(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seed = bytes(range(32))
    classical_id = signing.public_key_b64(seed)
    pq_id = signing.pq_public_key_b64(seed)

    env = signing.sign_envelope({"a": 1}, seed)
    assert "signature_pq" not in env

    classical = _table_b64(
        {classical_id: {"public_key": classical_id, "epoch": 1, "scheme": "ed25519"}}
    )
    assert signing.verify_envelope(env, classical) is True

    monkeypatch.setenv(signing.PQ_SCHEME_SETTING, signing.SCHEME_ML_DSA_65)
    transition = signing.sign_envelope({"a": 1}, seed)
    assert transition["signature"] == env["signature"]
    assert transition["signature_pq"]
    assert transition["signature_pq"] != transition["signature"]
    assert signing.pq_public_key_b64(seed) == pq_id

    # Either scheme verifies during the transition: the table entry names
    # which signature is checked.
    pq_entry = _table_b64(
        {classical_id: {"public_key": pq_id, "epoch": 1, "scheme": "ml_dsa_65"}}
    )
    assert signing.verify_envelope(transition, pq_entry) is True
    # A classical-only entry keeps verifying its own signature.
    assert signing.verify_envelope(transition, classical) is True
    # The PQ entry demands the PQ signature; a tampered one refuses.
    assert signing.verify_envelope(env, pq_entry) is False
    tampered = {
        **transition,
        "signature_pq": base64.b64encode(b"junk-signature").decode(),
    }
    assert signing.verify_envelope(tampered, pq_entry) is False

    # An unknown scheme refuses at signing and fails closed at verification.
    monkeypatch.setenv(signing.PQ_SCHEME_SETTING, "rsa-pss")
    with pytest.raises(signing.SigningKeyError) as refused:
        signing.sign_envelope({"a": 1}, seed)
    assert refused.value.code == "SIGNING_PQ_SCHEME_UNKNOWN"
    unknown = _table_b64(
        {classical_id: {"public_key": pq_id, "epoch": 1, "scheme": "dilithium"}}
    )
    assert signing.verify_envelope(transition, unknown) is False

    # Without the pinned FIPS 204-class primitive, signing refuses and the
    # deployment stays on the classical scheme.
    monkeypatch.setenv(signing.PQ_SCHEME_SETTING, signing.SCHEME_ML_DSA_65)
    monkeypatch.setattr(signing, "_mldsa65_classes", lambda: None)
    with pytest.raises(signing.SigningKeyError) as refused:
        signing.sign_envelope({"a": 1}, seed)
    assert refused.value.code == "SIGNING_PQ_UNAVAILABLE"
    assert signing.verify_envelope(env, classical) is True
    assert signing.verify_envelope(transition, pq_entry) is False
