"""Ed25519 signing and verification of published catalog datapoints.

A publisher signs each datapoint it advertises, and a consumer verifies the
signature against the publisher's public key before trusting the entry.
Datapoints are signed over canonical JSON (sorted keys, no whitespace).

The private key is a 32-byte seed read from ``ARD_SIGNING_PRIVATE_KEY`` as
base64 (standard or URL-safe), or passed explicitly. Without a configured
seed, a random key lives for the process only and :func:`is_configured`
reports ``False``, so the caller can advertise the catalog as unsigned.
Verification fails closed: any malformed key or signature returns ``False``.

Key rotation (SCION-CONNECTOR-CONTROL-R901.7): :func:`sign_envelope` wraps
the datapoint, its Ed25519 ``signature``, a ``key_id`` and an ``epoch`` into
one envelope. :func:`verify_envelope` resolves the envelope's ``key_id``
against the key table of ``ARD_SIGNING_KEY_TABLE``, a base64 JSON document
mapping each ``key_id`` to its public key and epoch; the table is the
rotation window, so a retiring key verifies until it leaves the table.

Post-quantum migration (SCION-CONNECTOR-CONTROL-R901.8): each key-table
entry names its ``scheme`` (``ed25519`` by default or ``ml_dsa_65``, the
FIPS 204-class signature the ecosystem crypto-agility standard adopts as
its migration target); with ``ARD_SIGNING_PQ_SCHEME=ml_dsa_65`` the
envelope also carries ``signature_pq`` over the same canonical JSON, and
verification checks the scheme the table entry names. Algorithm selection
stays in this module: consumers never name an algorithm themselves.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from scion_sdk.config import setting

__all__ = [
    "SigningKeyError",
    "canonical",
    "is_configured",
    "pq_public_key_b64",
    "public_key_b64",
    "sign_datapoint",
    "sign_envelope",
    "verify_datapoint",
    "verify_envelope",
]

SEED_SETTING = "ARD_SIGNING_PRIVATE_KEY"
KEY_ID_SETTING = "ARD_SIGNING_KEY_ID"
KEY_EPOCH_SETTING = "ARD_SIGNING_KEY_EPOCH"
KEY_TABLE_SETTING = "ARD_SIGNING_KEY_TABLE"
PQ_SCHEME_SETTING = "ARD_SIGNING_PQ_SCHEME"

#: The schemes a key-table entry may name. ``ml_dsa_65`` is the FIPS 204
#: class the crypto-agility standard adopts as the signature migration
#: target; ``ed25519`` stays valid authentication during the migration.
SCHEME_ED25519 = "ed25519"
SCHEME_ML_DSA_65 = "ml_dsa_65"

#: Domain separation for the deterministic FIPS 204-class key derived
#: from the deployment signing seed, so one seed never signs under two
#: unrelated key meanings.
_PQ_SEED_DOMAIN = b"scion-sdk signing ml_dsa_65 v1"

_PROCESS_SEED = os.urandom(32)


class SigningKeyError(ValueError):
    """The configured signing seed is not 32 bytes of base64.

    ``code`` names the closed refusal code for the new-envelope refusals
    (``SIGNING_KEY_EPOCH_INVALID``, ``SIGNING_PQ_SCHEME_UNKNOWN``,
    ``SIGNING_PQ_UNAVAILABLE``); it is empty for the seed refusals above.
    """

    def __init__(self, message: str, code: str = "") -> None:
        self.code = code
        super().__init__(message)


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    text = text.strip().replace("-", "+").replace("_", "/")
    return base64.b64decode(text + "=" * (-len(text) % 4), validate=True)


def canonical(datapoint: Any) -> str:
    """Canonical JSON of ``datapoint``; a string is taken as already canonical."""
    if isinstance(datapoint, str):
        return datapoint
    return json.dumps(datapoint, sort_keys=True, separators=(",", ":"))


def _configured_seed() -> str:
    return str(setting(SEED_SETTING, default="") or "").strip()


def is_configured() -> bool:
    """Whether a deployment signing seed is configured."""
    return bool(_configured_seed())


def _seed_bytes(seed: bytes | None) -> bytes:
    if seed is not None:
        return seed
    configured = _configured_seed()
    if not configured:
        return _PROCESS_SEED
    try:
        return _b64d(configured)
    except ValueError as exc:
        raise SigningKeyError("signing seed is not base64") from exc


def _private_key(seed: bytes | None) -> ed25519.Ed25519PrivateKey:
    resolved = _seed_bytes(seed)
    if len(resolved) != 32:
        raise SigningKeyError("signing seed must be 32 bytes")
    return ed25519.Ed25519PrivateKey.from_private_bytes(resolved)


def public_key_b64(seed: bytes | None = None) -> str:
    """The base64url Ed25519 public key for ``seed`` (or the configured key)."""
    raw = (
        _private_key(seed)
        .public_key()
        .public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    )
    return _b64e(raw)


def sign_datapoint(datapoint: Any, seed: bytes | None = None) -> str:
    """The base64url Ed25519 signature of ``datapoint``."""
    return _b64e(_private_key(seed).sign(canonical(datapoint).encode()))


def verify_datapoint(datapoint: Any, signature_b64: str, public_key: str) -> bool:
    """Whether ``signature_b64`` signs ``datapoint`` under ``public_key``."""
    if not signature_b64 or not public_key:
        return False
    try:
        key = ed25519.Ed25519PublicKey.from_public_bytes(_b64d(public_key))
        key.verify(_b64d(signature_b64), canonical(datapoint).encode())
    except Exception:
        return False
    return True


def _mldsa65_classes() -> tuple[Any, Any] | None:
    """The pinned dependency's FIPS 204-class primitives, or ``None``.

    ``None`` means the deployment stays on the classical scheme: signing
    refuses with ``SIGNING_PQ_UNAVAILABLE`` instead of substituting another
    primitive.
    """
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa
    except ImportError:  # pragma: no cover - pinned dependency ships mldsa
        return None
    return mldsa.MLDSA65PrivateKey, mldsa.MLDSA65PublicKey


def _pq_seed(seed: bytes | None) -> bytes:
    resolved = _seed_bytes(seed)
    return hashlib.sha256(_PQ_SEED_DOMAIN + resolved).digest()


def _pq_private_key(seed: bytes | None) -> Any:
    classes = _mldsa65_classes()
    if classes is None:
        raise SigningKeyError(
            "the pinned crypto dependency does not offer the FIPS 204-class primitive",
            code="SIGNING_PQ_UNAVAILABLE",
        )
    private, _ = classes
    return private.from_seed_bytes(_pq_seed(seed))


def pq_public_key_b64(seed: bytes | None = None) -> str:
    """The base64url FIPS 204-class public key for ``seed``.

    A publisher records it in the key table under the ``key_id`` its
    envelopes carry, with ``scheme`` ``ml_dsa_65``.
    """
    classes = _mldsa65_classes()
    if classes is None:
        raise SigningKeyError(
            "the pinned crypto dependency does not offer the FIPS 204-class primitive",
            code="SIGNING_PQ_UNAVAILABLE",
        )
    private, _ = classes
    raw = private.from_seed_bytes(_pq_seed(seed)).public_key().public_bytes_raw()
    return _b64e(raw)


def _resolve_scheme(value: str) -> str:
    scheme = value.strip() or SCHEME_ED25519
    if scheme not in (SCHEME_ED25519, SCHEME_ML_DSA_65):
        raise SigningKeyError(
            f"unknown signing scheme {scheme!r}",
            code="SIGNING_PQ_SCHEME_UNKNOWN",
        )
    return scheme


def _resolve_epoch(epoch: Any) -> int:
    if epoch is None:
        raw = str(setting(KEY_EPOCH_SETTING, default="") or "").strip()
        if not raw:
            return 1
        epoch = raw
    resolved: int
    if isinstance(epoch, bool):
        raise SigningKeyError(
            "the signing epoch is not an integer",
            code="SIGNING_KEY_EPOCH_INVALID",
        )
    if isinstance(epoch, str):
        try:
            resolved = int(epoch)
        except ValueError as exc:
            raise SigningKeyError(
                "the signing epoch is not an integer",
                code="SIGNING_KEY_EPOCH_INVALID",
            ) from exc
    elif isinstance(epoch, int):
        resolved = epoch
    else:
        raise SigningKeyError(
            "the signing epoch is not an integer",
            code="SIGNING_KEY_EPOCH_INVALID",
        )
    if resolved <= 0:
        raise SigningKeyError(
            "the signing epoch must be a positive integer",
            code="SIGNING_KEY_EPOCH_INVALID",
        )
    return resolved


def sign_envelope(
    datapoint: Any,
    seed: bytes | None = None,
    *,
    key_id: str | None = None,
    epoch: int | None = None,
) -> dict[str, Any]:
    """One rotation envelope: the datapoint, its signature, key id, epoch.

    ``key_id`` defaults to the base64url Ed25519 public key of the signing
    seed and ``epoch`` to 1; ``ARD_SIGNING_KEY_ID`` and
    ``ARD_SIGNING_KEY_EPOCH`` override the defaults. With
    ``ARD_SIGNING_PQ_SCHEME=ml_dsa_65`` the envelope also carries
    ``signature_pq``, a FIPS 204-class signature over the same canonical
    JSON, beside the Ed25519 ``signature``.
    """
    text = canonical(datapoint)
    resolved_seed = _seed_bytes(seed)
    identity = key_id or str(setting(KEY_ID_SETTING, default="") or "").strip()
    envelope: dict[str, Any] = {
        "datapoint": text,
        "signature": _b64e(_private_key(resolved_seed).sign(text.encode())),
        "key_id": identity or public_key_b64(resolved_seed),
        "epoch": _resolve_epoch(epoch),
    }
    scheme = _resolve_scheme(str(setting(PQ_SCHEME_SETTING, default="") or ""))
    if scheme == SCHEME_ML_DSA_65:
        envelope["signature_pq"] = _b64e(
            _pq_private_key(resolved_seed).sign(text.encode())
        )
    return envelope


def _table_entries(table_b64: str) -> dict[str, Any] | None:
    try:
        decoded = json.loads(_b64d(table_b64.strip()))
    except Exception:
        return None
    if not isinstance(decoded, dict):
        return None
    return decoded


def _verify_scheme(
    scheme: str, entry: Any, envelope: dict[str, Any], text: str
) -> bool:
    if not isinstance(entry, dict):
        return False
    public = entry.get("public_key")
    if not isinstance(public, str) or not public:
        return False
    signature = envelope.get("signature")
    if scheme == SCHEME_ED25519:
        return isinstance(signature, str) and verify_datapoint(text, signature, public)
    pq_signature = envelope.get("signature_pq")
    if not isinstance(pq_signature, str) or not pq_signature:
        return False
    classes = _mldsa65_classes()
    if classes is None:
        return False
    _, public_class = classes
    try:
        public_class.from_public_bytes(_b64d(public)).verify(
            _b64d(pq_signature), text.encode()
        )
    except Exception:
        return False
    return True


def verify_envelope(envelope: Any, table_b64: str | None = None) -> bool:
    """Whether the envelope verifies under the key table's entry for it.

    The table (``ARD_SIGNING_KEY_TABLE`` when not passed) is the rotation
    window: an unknown ``key_id``, an epoch outside the table entry, a
    malformed field or a signature mismatch all fail closed with ``False``.
    The entry's ``scheme`` names which signature is verified, so either
    scheme verifies during the migration and a classical-only entry keeps
    verifying its Ed25519 ``signature``.
    """
    if not isinstance(envelope, dict):
        return False
    text = envelope.get("datapoint")
    key_id = envelope.get("key_id")
    epoch = envelope.get("epoch")
    if (
        not isinstance(text, str)
        or not isinstance(key_id, str)
        or not key_id
        or isinstance(epoch, bool)
        or not isinstance(epoch, int)
        or epoch <= 0
    ):
        return False
    table = (
        table_b64
        if table_b64 is not None
        else str(setting(KEY_TABLE_SETTING, default="") or "")
    )
    if not table.strip():
        return False
    entries = _table_entries(table)
    if entries is None:
        return False
    entry = entries.get(key_id)
    if not isinstance(entry, dict):
        return False
    if entry.get("epoch") != epoch:
        return False
    scheme = entry.get("scheme", SCHEME_ED25519)
    if not isinstance(scheme, str) or scheme not in (
        SCHEME_ED25519,
        SCHEME_ML_DSA_65,
    ):
        return False
    return _verify_scheme(scheme, entry, envelope, text)
