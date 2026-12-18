"""An approval is a structured proof bound to one call, redeemed once (SCION-CONNECTOR-CONTROL-R944).

A tool whose effect is destructive or owner-approved runs only after its approval
reference redeems. The reference is the JSON text of an :class:`ApprovalProof`
naming the tool, the digest of the call's arguments, the caller and an expiry; a
reference for any other call, caller or time is refused. The proof is checked and
spent by the verifier port the host supplies (:func:`set_approval_verifier`), so
the SDK holds no approval secret and records nothing durable. With no verifier
configured every approved call refuses ``approval_verifier_unconfigured``.

One explicit machine, changed only by :func:`transition`::

    REQUESTED -verify-> APPROVED -spend-> SPENT
    REQUESTED -reject-> REFUSED          APPROVED -refuse_spend-> REFUSED
    REQUESTED, APPROVED -lapse-> EXPIRED

``SPENT``, ``REFUSED`` and ``EXPIRED`` are terminal; every other pair refuses
``approval_transition_refused``. ``SPENT`` is entered only after the verifier
accepted the proof and then atomically spent its identifier, so the call
executes at most once per approval.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, ValidationError

__all__ = [
    "APPROVAL_CODES",
    "DIGEST_EXCLUDED",
    "ApprovalProof",
    "ApprovalRefused",
    "ApprovalState",
    "ApprovalVerifier",
    "approval_verifier",
    "call_digest",
    "gate_admitted",
    "gate_scope",
    "redeem",
    "set_approval_verifier",
    "transition",
]

#: The typed codes an approval refuses with.
APPROVAL_CODES = frozenset(
    {
        "approval_required",
        "approval_unbound",
        "approval_expired",
        "approval_spent",
        "approval_verifier_unconfigured",
        "approval_transition_refused",
    }
)

#: Arguments that are not part of what an approval binds: the reference itself,
#: the confirmation flag, and the preview flag (a preview needs no approval).
DIGEST_EXCLUDED = frozenset({"approval_ref", "confirm", "dry_run", "dryRun"})


class ApprovalState(StrEnum):
    """The closed states of one approval."""

    REQUESTED = "requested"
    APPROVED = "approved"
    SPENT = "spent"
    REFUSED = "refused"
    EXPIRED = "expired"


_EDGES: dict[tuple[ApprovalState, str], ApprovalState] = {
    (ApprovalState.REQUESTED, "verify"): ApprovalState.APPROVED,
    (ApprovalState.REQUESTED, "reject"): ApprovalState.REFUSED,
    (ApprovalState.REQUESTED, "lapse"): ApprovalState.EXPIRED,
    (ApprovalState.APPROVED, "spend"): ApprovalState.SPENT,
    (ApprovalState.APPROVED, "refuse_spend"): ApprovalState.REFUSED,
    (ApprovalState.APPROVED, "lapse"): ApprovalState.EXPIRED,
}


class ApprovalRefused(Exception):
    """An approval did not redeem; ``code`` is one of :data:`APPROVAL_CODES`."""

    def __init__(self, code: str, state: ApprovalState) -> None:
        if code not in APPROVAL_CODES:
            raise ValueError("unknown approval refusal code")
        super().__init__(code)
        self.code = code
        self.state = state


def transition(state: ApprovalState, event: str) -> ApprovalState:
    """The one function that moves an approval; any other pair refuses."""
    try:
        return _EDGES[(state, event)]
    except KeyError:
        raise ApprovalRefused("approval_transition_refused", state) from None


class ApprovalProof(BaseModel):
    """What an approval reference carries: the call it is bound to, and its evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    approval_id: str = Field(min_length=1, max_length=128)
    tool: str = Field(min_length=1, max_length=256)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    caller: str = Field(min_length=1, max_length=256)
    expires_at: datetime
    evidence: str = Field(min_length=1, max_length=8192)


@runtime_checkable
class ApprovalVerifier(Protocol):
    """The port the host supplies; arbora owns the one implementation.

    ``verify`` answers whether ``evidence`` is genuine for exactly the bound
    fields of the proof (identifier, tool, digest, caller, expiry). ``spend``
    atomically marks the identifier spent and returns ``False`` when it already
    was, so two calls racing on one approval cannot both execute.
    """

    async def verify(self, proof: ApprovalProof) -> bool: ...

    async def spend(self, approval_id: str) -> bool: ...


_verifier: ApprovalVerifier | None = None
_gate_admitted: ContextVar[bool] = ContextVar("scion_approval_gate", default=False)


def set_approval_verifier(verifier: ApprovalVerifier | None) -> None:
    """Install (or, with ``None``, remove) the verifier of this process."""
    global _verifier
    _verifier = verifier


def approval_verifier() -> ApprovalVerifier | None:
    """The configured verifier, or ``None``."""
    return _verifier


def gate_admitted() -> bool:
    """Whether the serving gate already redeemed this call's approval."""
    return _gate_admitted.get()


@contextmanager
def gate_scope() -> Iterator[None]:
    """Within the block, this call's approval counts as redeemed by the serving gate."""
    token = _gate_admitted.set(True)
    try:
        yield
    finally:
        _gate_admitted.reset(token)


def call_digest(tool: str, arguments: Mapping[str, Any] | None) -> str:
    """The sha256 of the tool name and the canonical arguments an approval binds."""
    bound = {
        key: value
        for key, value in (arguments or {}).items()
        if key not in DIGEST_EXCLUDED
    }
    text = json.dumps(
        {"tool": tool, "arguments": bound},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse(reference: str) -> ApprovalProof:
    try:
        return ApprovalProof.model_validate(json.loads(reference))
    except (ValueError, ValidationError, TypeError):
        raise ApprovalRefused("approval_unbound", ApprovalState.REFUSED) from None


async def redeem(
    reference: Any,
    *,
    tool: str,
    arguments: Mapping[str, Any] | None,
    caller: str,
    now: datetime,
) -> ApprovalState:
    """Redeem ``reference`` for this exact call; return ``SPENT`` or raise :class:`ApprovalRefused`.

    ``now`` must be timezone-aware. The verifier is consulted only for a proof
    already bound to this call and still in date, and the identifier is spent
    only after the verifier accepted it.
    """
    state = ApprovalState.REQUESTED
    if not isinstance(reference, str) or not reference:
        raise ApprovalRefused("approval_required", state)
    verifier = _verifier
    if verifier is None:
        raise ApprovalRefused(
            "approval_verifier_unconfigured", transition(state, "reject")
        )
    proof = _parse(reference)
    if (
        proof.tool != tool
        or proof.caller != caller
        or not caller
        or proof.digest != call_digest(tool, arguments)
    ):
        raise ApprovalRefused("approval_unbound", transition(state, "reject"))
    if now >= proof.expires_at:
        raise ApprovalRefused("approval_expired", transition(state, "lapse"))
    if not await verifier.verify(proof):
        raise ApprovalRefused("approval_unbound", transition(state, "reject"))
    state = transition(state, "verify")
    if not await verifier.spend(proof.approval_id):
        raise ApprovalRefused("approval_spent", transition(state, "refuse_spend"))
    return transition(state, "spend")
