"""The voucher of a host for one approved call (SCION-CONNECTOR-CONTROL-R986.1).

A host that starts a connector itself shares a secret with it. For a call that a person
approved it signs a voucher, which names the call, the person and the facts of the
approval. So a connector on ``stdio``, or one without an identity provider, runs an
approved call without asking an issuer.

Who has the key can approve every call of this connector. A voucher gives no right,
scope or identity: it answers for the approval of one call and for nothing else.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
from collections.abc import Collection, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal, NamedTuple

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from scion_sdk.config import setting
from scion_sdk.exposure import NetworkExposureError
from scion_sdk.identity import ANONYMOUS_ACTOR
from scion_sdk.mcp.approval import (
    ApprovalBasis,
    ApprovalRefused,
    ApprovalState,
    ApprovalVerdict,
    Redemption,
    _approved,
    _digest_matches,
    _hold,
    _take,
    call_digest,
)
from scion_sdk.mcp.listener_key import _FORM, _equals_listener_key

__all__ = [
    "MAX_VOUCHER_SECONDS",
    "VOUCHER_KEY_INVALID",
    "VOUCHER_KEY_SETTING",
    "VOUCHER_META_KEY",
    "ApprovalVoucher",
    "VoucherActor",
    "check_voucher",
    "issue_voucher",
]

#: The environment variable with the secret; there is no command line option.
VOUCHER_KEY_SETTING: Final = "CONNECTOR_APPROVAL_VOUCHER_KEY"
#: The start is refused, because the variable holds no usable key.
VOUCHER_KEY_INVALID: Final = "APPROVAL_VOUCHER_KEY_INVALID"
#: Where the voucher lies in ``_meta`` of a ``tools/call``.
VOUCHER_META_KEY: Final = "arbora/approval_voucher"
#: The longest time between the issue of a voucher and its arrival.
MAX_VOUCHER_SECONDS: Final = 60

_PREFIX = "v1."
_DOMAIN = b"scion-approval-voucher-v1\0"
_MAX_TEXT = 16_384
#: What the clocks of host and connector may differ.
_TOLERANCE = timedelta(seconds=5)
_MAX_NONCES = 4_096
#: How long a call may wait for the answer to a question, like the question itself.
_ANSWER = timedelta(minutes=5)


class VoucherActor(BaseModel):
    """Who started the call, as the host knows it."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    id: str = Field(min_length=1, max_length=256)
    name: str = Field(max_length=512)
    kind: str = Field(min_length=1, max_length=64)
    #: The person at the machine of a host without an identity provider.
    local_person: bool


class ApprovalVoucher(BaseModel):
    """What a voucher says; the host signs exactly this text."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    version: Literal[1] = 1
    connector: str = Field(min_length=1, max_length=256)
    tenant: str = Field(min_length=1, max_length=256)
    actor: VoucherActor
    tool: str = Field(min_length=1, max_length=256)
    #: :func:`~scion_sdk.mcp.approval.call_digest` of the arguments as they are sent.
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    approval_id: str = Field(min_length=1, max_length=128)
    plan_digest: str = Field(max_length=128)
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    nonce: str = Field(pattern=r"^[A-Za-z0-9_-]{22,64}$")
    verdict: ApprovalVerdict


class _Held(NamedTuple):
    key: bytes
    #: The registration that the host vouches for; empty means the connector's own name.
    connector: str
    since: datetime


_lock = threading.Lock()
_held: list[_Held] = []
#: Nonce to the time of issue of its voucher.
_nonces: dict[str, datetime] = {}
#: The latest issue among the forgotten nonces. Nothing from before it is accepted, so a
#: clock that is set back does not revive a used voucher.
_forgotten: list[datetime] = []


def _take_voucher_key() -> bool:
    """Take the key out of the environment; whether this process has one.

    Raises:
        NetworkExposureError: ``APPROVAL_VOUCHER_KEY_INVALID``, never with the value.
    """
    key = os.environ.pop("CONNECTOR_APPROVAL_VOUCHER_KEY", None)
    if key is not None:
        usable = _FORM.fullmatch(key) and not _equals_listener_key(key)
        name = str(setting("CONNECTOR_APPROVAL_CONNECTOR", "") or "").strip()
        value = key.encode("ascii") if usable else b""
        _held[:] = [_Held(value, name, datetime.now(UTC))]
    if _held and not _held[0].key:
        raise NetworkExposureError(
            f"{VOUCHER_KEY_INVALID}: {VOUCHER_KEY_SETTING} needs 32 to 256 characters "
            "of A-Z, a-z, 0-9, _ and -, and another value than the listener key"
        )
    return bool(_held)


def _signature(key: bytes, body: str) -> str:
    return hmac.new(key, _DOMAIN + body.encode("utf-8"), hashlib.sha256).hexdigest()


def issue_voucher(
    key: str,
    *,
    connector: str,
    tenant: str,
    actor: VoucherActor,
    tool: str,
    arguments: Mapping[str, Any] | None,
    approval_id: str,
    plan_digest: str,
    verdict: ApprovalVerdict,
    default_false_previews: Collection[str] = (),
    lifetime_seconds: int = 30,
    now: datetime | None = None,
) -> str:
    """The value of :data:`VOUCHER_META_KEY` for exactly one call.

    ``arguments`` are those of the ``tools/call``, unchanged. ``verdict`` holds the
    facts that an issuer answers at a redemption.

    Raises:
        ValueError: the key or a value has another form, or the lifetime is too long.
    """
    if not _FORM.fullmatch(key) or not 1 <= lifetime_seconds <= MAX_VOUCHER_SECONDS:
        raise ValueError("the key or the lifetime of the voucher is not usable")
    issued = now or datetime.now(UTC)
    body = ApprovalVoucher(
        connector=connector,
        tenant=tenant,
        actor=actor,
        tool=tool,
        digest=call_digest(
            tool, arguments, default_false_previews=default_false_previews
        ),
        approval_id=approval_id,
        plan_digest=plan_digest,
        issued_at=issued,
        expires_at=issued + timedelta(seconds=lifetime_seconds),
        nonce=secrets.token_urlsafe(24),
        verdict=verdict,
    ).model_dump_json()
    return f"{_PREFIX}{_signature(key.encode('ascii'), body)}.{body}"


def _refused(reason: str) -> ApprovalRefused:
    return ApprovalRefused(f"approval_voucher_{reason}", ApprovalState.REFUSED)


def _read(text: Any) -> tuple[str, str]:
    """The signature and the signed text of a voucher."""
    if not isinstance(text, str) or len(text) > _MAX_TEXT:
        raise _refused("malformed")
    signature, dot, body = text.removeprefix(_PREFIX).partition(".")
    if not text.startswith(_PREFIX) or not dot or not signature.isascii():
        raise _refused("malformed")
    return signature, body


def _parse(body: str) -> ApprovalVoucher:
    try:
        return ApprovalVoucher.model_validate_json(body)
    except (ValidationError, ValueError):
        raise _refused("malformed") from None


def _require_in_time(voucher: ApprovalVoucher, since: datetime, now: datetime) -> None:
    lifetime = voucher.expires_at - voucher.issued_at
    if not timedelta(0) < lifetime <= timedelta(seconds=MAX_VOUCHER_SECONDS):
        raise _refused("malformed")
    if voucher.issued_at < since:
        # This process has forgotten what an earlier one accepted.
        raise _refused("before_start")
    if voucher.issued_at > now + _TOLERANCE:
        raise _refused("not_yet_valid")
    if now >= voucher.expires_at + _TOLERANCE:
        raise _refused("expired")


def _spend(voucher: ApprovalVoucher, now: datetime) -> None:
    """Remember the nonce until no voucher of that age counts; a full memory refuses.

    The longest lifetime decides, not the one of this voucher: whatever was issued
    before a forgotten one is over as well.
    """
    over = now - timedelta(seconds=MAX_VOUCHER_SECONDS) - _TOLERANCE
    with _lock:
        for nonce, issued in list(_nonces.items()):
            if issued <= over:
                del _nonces[nonce]
                _forgotten[:] = [max([issued, *_forgotten])]
        if voucher.nonce in _nonces:
            raise _refused("used")
        if _forgotten and voucher.issued_at <= _forgotten[0]:
            raise _refused("expired")
        if len(_nonces) >= _MAX_NONCES:
            raise _refused("memory_full")
        _nonces[voucher.nonce] = voucher.issued_at


def check_voucher(
    text: Any,
    *,
    connector: str,
    tool: str,
    arguments: Mapping[str, Any] | None,
    now: datetime,
    default_false_previews: Collection[str] = (),
    standing_refusal: str | None = "approval_standing_not_accepted",
) -> Redemption:
    """Accept a voucher once, for exactly this call; the approver comes back.

    ``connector`` is the name of this connector; ``CONNECTOR_APPROVAL_CONNECTOR`` goes
    before it when the host knows the connector under another one. After the voucher
    the same rules on the approver apply as after a redemption, with the same
    ``standing_refusal``.

    Raises:
        ApprovalRefused: a code for each reason. The call has not begun.
    """
    signature, body = _read(text)
    if not _held or not _held[0].key:
        raise _refused("unconfigured")
    held = _held[0]
    if not hmac.compare_digest(signature, _signature(held.key, body)):
        raise _refused("forged")
    voucher = _parse(body)
    if voucher.connector != (held.connector or connector):
        raise _refused("other_connector")
    if voucher.tool != tool:
        raise _refused("other_tool")
    if not _digest_matches(voucher, tool, arguments, default_false_previews):
        raise _refused("other_arguments")
    _require_in_time(voucher, held.since, now)
    if voucher.actor.id == ANONYMOUS_ACTOR.actor_id and not voucher.actor.local_person:
        raise ApprovalRefused("approval_caller_anonymous", ApprovalState.REFUSED)
    redemption = _approved(
        voucher.actor.id, voucher.verdict, ApprovalState.REQUESTED, standing_refusal
    )
    _spend(voucher, now)
    return redemption


def _hold_voucher(
    text: str,
    approver: str,
    *,
    asker: tuple[str, ...],
    question: str,
    now: datetime,
    basis: ApprovalBasis = ApprovalBasis.ANOTHER_PERSON,
) -> None:
    """The call that this voucher admitted waits for the answer to its own question."""
    voucher = _parse(_read(text)[1])
    _hold(text, voucher, approver, asker, question, now + _ANSWER, now, basis)


def _continue_voucher(
    text: Any,
    *,
    tool: str,
    arguments: Mapping[str, Any] | None,
    asker: tuple[str, ...],
    question: object,
    now: datetime,
    default_false_previews: Collection[str],
) -> Redemption | None:
    """The approval, once, when the held call comes back with its answer.

    Its nonce is used and its time may be over. The whole text has to be the one that
    was accepted.
    """
    if not isinstance(text, str):
        return None
    return _take(text, tool, arguments, asker, question, now, default_false_previews)


def _voucher_approval_id(text: Any) -> str | None:
    """All of a voucher that may be logged."""
    try:
        return _parse(_read(text)[1]).approval_id
    except ApprovalRefused:
        return None
