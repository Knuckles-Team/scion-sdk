"""An approval is a structured proof bound to one call, redeemed once (SCION-CONNECTOR-CONTROL-R944).

A tool whose effect is destructive or owner-approved runs only after its approval
reference redeems. The reference is the JSON text of an :class:`ApprovalProof`
naming the tool, the digest of the call's arguments, the caller and an expiry; a
reference for any other call, caller or time is refused. The verifier port
(:func:`set_approval_verifier`) redeems it in one step, so the SDK holds no
approval secret and records nothing durable. A connector process gets the
standard verifier (:mod:`scion_sdk.mcp.approval_redeem`) from its deployment
configuration. With no verifier every approved call refuses
``approval_verifier_unconfigured``.

One explicit machine, changed only by :func:`transition`::

    REQUESTED -verify-> APPROVED -spend-> SPENT
    REQUESTED -reject-> REFUSED          APPROVED -refuse_spend-> REFUSED
    REQUESTED, APPROVED -lapse-> EXPIRED

``SPENT``, ``REFUSED`` and ``EXPIRED`` are terminal; every other pair refuses
``approval_transition_refused``. ``SPENT`` is entered only after the verifier
answered that it consumed the proof, so the call executes at most once per
approval. Redemption proves that the issuer said yes once; it cannot stop a
connector that acts without asking.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from enum import StrEnum
from typing import Any, NamedTuple, Protocol, runtime_checkable

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from scion_sdk.identity import ANONYMOUS_ACTOR, current_actor

__all__ = [
    "APPROVAL_CODES",
    "CONFIGURE_HINT",
    "ApprovalBasis",
    "ApprovalProof",
    "ApprovalRefused",
    "ApprovalState",
    "ApprovalVerdict",
    "ApprovalVerifier",
    "Dispatcher",
    "Redemption",
    "approval_gated_tools",
    "approval_id_of",
    "approval_verifier",
    "call_digest",
    "current_approver",
    "gate_admitted",
    "gate_scope",
    "hold_continuation",
    "redeem",
    "set_approval_verifier",
    "take_continuation",
    "transition",
]

_logger = logging.getLogger(__name__)

#: The typed codes an approval refuses with.
APPROVAL_CODES = frozenset(
    {
        "approval_required",
        "approval_unbound",
        "approval_expired",
        "approval_spent",
        "approval_unconfirmed",
        "approval_not_a_person",
        "approval_continuation_refused",
        "approval_verifier_unconfigured",
        "approval_transition_refused",
        "approval_self_approved",
        "approval_contradictory",
        "approval_standing_moves_money",
        "approval_standing_not_accepted",
        "approval_caller_anonymous",
        "approval_gate_required",
        # Why the voucher of a host was refused (:mod:`scion_sdk.mcp.approval_voucher`).
        "approval_voucher_before_start",
        "approval_voucher_expired",
        "approval_voucher_forged",
        "approval_voucher_malformed",
        "approval_voucher_memory_full",
        "approval_voucher_not_yet_valid",
        "approval_voucher_other_arguments",
        "approval_voucher_other_connector",
        "approval_voucher_other_tool",
        "approval_voucher_unconfigured",
        "approval_voucher_used",
    }
)

#: What a refusal for a missing verifier tells the operator.
CONFIGURE_HINT = (
    "destructive tools need an approval issuer: set CONNECTOR_APPROVAL_URL, "
    "CONNECTOR_APPROVAL_CONNECTOR and CONNECTOR_APPROVAL_TOKEN_FILE (or "
    "CONNECTOR_APPROVAL_TOKEN_URL, _CLIENT_ID, _CLIENT_SECRET_REF and "
    "_AUDIENCE) in the connector's deployment"
)

#: Longer than any proof; a longer reference is not parsed at all.
_MAX_REFERENCE = 16_384


class Dispatcher(NamedTuple):
    """The one principal that may make a call for another caller."""

    issuer: str
    tenant: str
    actor_id: str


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


class ApprovalBasis(StrEnum):
    """What a spent approval rests on; the receipt of the call names it."""

    ANOTHER_PERSON = "another_person"
    SOLE_APPROVER_IN_PERSON = "sole_approver_in_person"
    STANDING_APPROVAL = "standing_approval"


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
    tenant: str = Field(min_length=1, max_length=256)
    #: The server registration the proof was issued for.
    connector: str = Field(min_length=1, max_length=256)
    tool: str = Field(min_length=1, max_length=256)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    #: The person or agent that started the call.
    caller: str = Field(min_length=1, max_length=256)
    expires_at: AwareDatetime
    evidence: str = Field(min_length=1, max_length=8192)


class ApprovalVerdict(BaseModel):
    """The issuer's yes: who approved, and the facts an own approval turns on."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)

    approver: str = Field(min_length=1, max_length=512)
    #: The approving person's directory id; empty when no person approved.
    person: str = Field(max_length=512)
    #: The issuer's own answer: the approver is the person who started the call.
    own_approval: bool
    sole_approver_in_person: bool
    #: Nobody looked at this call: the person, or the operator of the host, approved
    #: such calls beforehand. An issuer that does not send the field says no.
    standing_approval: bool = False


@runtime_checkable
class ApprovalVerifier(Protocol):
    """The port that redeems a proof.

    ``redeem`` consumes the approval for exactly the fields of the proof and
    answers the verdict, or ``None`` when the issuer refuses. It consumes before
    it answers, never answers yes twice and may raise :class:`ApprovalRefused`.
    ``connector`` is the registration this process is; without one nothing is
    redeemed. ``dispatch_principal`` is the one principal allowed to make a call
    for another caller, or ``None``.
    """

    connector: str | None
    dispatch_principal: Dispatcher | None

    async def redeem(self, proof: ApprovalProof) -> ApprovalVerdict | None: ...


_verifier: ApprovalVerifier | None = None
_gate_approver: ContextVar[str | None] = ContextVar("scion_approval_gate", default=None)


def set_approval_verifier(verifier: ApprovalVerifier | None) -> None:
    """Install (or, with ``None``, remove) the verifier of this process."""
    global _verifier
    _verifier = verifier


def approval_verifier() -> ApprovalVerifier | None:
    """The configured verifier, or ``None``."""
    return _verifier


def gate_admitted() -> bool:
    """Whether the serving gate already redeemed this call's approval."""
    return _gate_approver.get() is not None


def current_approver() -> str | None:
    """The principal that approved the call being served, or ``None`` when none did.

    A service that must refuse an approval its own caller gave compares this with
    the actor it runs as.
    """
    return _gate_approver.get()


@contextmanager
def gate_scope(approver: str) -> Iterator[None]:
    """Within the block, this call's approval counts as redeemed by the serving gate."""
    token = _gate_approver.set(approver)
    try:
        yield
    finally:
        _gate_approver.reset(token)


def call_digest(
    tool: str,
    arguments: Mapping[str, Any] | None,
    *,
    default_false_previews: Collection[str] = (),
) -> str:
    """The sha256 of the tool name and the canonical arguments an approval binds.

    The issuer of an approval and the gate both use this function. ``dry_run``
    and ``dryRun`` are ordinary arguments, so an approval for a preview cannot
    be spent on the real change, nor the reverse.

    ``default_false_previews`` is what the issuer needs to know about the call:
    the names among ``dry_run``/``dryRun`` that the operation declares it honours
    (``honours_dry_run``, for this ``action`` of a routed tool) and that default
    to ``False``. For exactly those, ``False`` and an absent argument are the
    same call. Only a function of the serving process can honour one (not
    proxied, mounted or rewritten), with no further arguments and no
    ``params_json``. An issuer that does not know this leaves it empty; the
    digest then differs only for a call that spells the ``False`` out, and that
    call is refused.
    """
    bound = {
        key: value
        for key, value in (arguments or {}).items()
        if not (key in default_false_previews and value is False)
    }
    # Plain JSON only: two different values must never give one text.
    text = json.dumps(
        {"tool": tool, "arguments": bound},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def approval_gated_tools(server: Any) -> list[str]:
    """The names of the tools ``server`` serves that run only on an approval.

    A host that serves any of them should refuse to start without a verifier
    (:func:`approval_verifier`), rather than refuse each call at run time.
    """
    gated = []
    for tool in await server.list_tools():
        annotations = getattr(tool, "annotations", None)
        if getattr(annotations, "destructive_hint", False):
            gated.append(tool.name)
    return sorted(gated)


def approval_id_of(reference: Any) -> str | None:
    """The identifier a reference names: all of a reference that may be logged."""
    if not isinstance(reference, str) or not reference:
        return None
    try:
        return _parse(reference).approval_id
    except ApprovalRefused:
        return None


def _speaks_for(proof: ApprovalProof, caller: str, tenant: str) -> bool:
    """The transport actor is the proof's caller, or the configured dispatcher."""
    if proof.caller == ANONYMOUS_ACTOR.actor_id:
        return False
    if proof.caller == caller and proof.tenant == tenant:
        return True
    dispatcher = getattr(_verifier, "dispatch_principal", None)
    actor = current_actor()
    return (
        dispatcher is not None
        and actor.authenticated
        and caller == actor.actor_id
        and dispatcher == (actor.issuer, actor.tenant_id, actor.actor_id)
    )


class _Bound(Protocol):
    """What binds an approval to its call: a proof, or the voucher of a host."""

    @property
    def tool(self) -> str: ...

    @property
    def digest(self) -> str: ...


def _digest_matches(
    proof: _Bound,
    tool: str,
    arguments: Mapping[str, Any] | None,
    default_false_previews: Collection[str],
) -> bool:
    try:
        digest = call_digest(
            tool, arguments, default_false_previews=default_false_previews
        )
    except (TypeError, ValueError):
        return False
    return proof.tool == tool and proof.digest == digest


def _parse(reference: str) -> ApprovalProof:
    try:
        if len(reference) > _MAX_REFERENCE:
            raise ValueError("the reference is too long")
        return ApprovalProof.model_validate(json.loads(reference))
    except (ValueError, ValidationError, TypeError, RecursionError):
        raise ApprovalRefused("approval_unbound", ApprovalState.REFUSED) from None


class _Held(NamedTuple):
    """One admitted call that stopped at the SDK's own question, before its tool ran."""

    bound: _Bound
    approver: str
    asker: tuple[str, ...]
    #: The one-use value of the question: the identity of the call to continue.
    question: str
    until: datetime
    basis: ApprovalBasis


#: Calls waiting for the client's answer (approval id or voucher -> held). The answer
#: is the same execution, so it runs without a second redemption, once.
_continuations: dict[str, _Held] = {}


def _hold(
    key: str,
    bound: _Bound,
    approver: str,
    asker: tuple[str, ...],
    question: str,
    until: datetime,
    now: datetime,
    basis: ApprovalBasis,
) -> None:
    for old, held in list(_continuations.items()):
        if held.until <= now:
            del _continuations[old]
    _continuations[key] = _Held(bound, approver, asker, question, until, basis)


def _take(
    key: str,
    tool: str,
    arguments: Mapping[str, Any] | None,
    asker: tuple[str, ...],
    question: object,
    now: datetime,
    default_false_previews: Collection[str],
) -> Redemption | None:
    held = _continuations.get(key)
    if (
        held is None
        or (held.asker, held.question) != (asker, question)
        or not _digest_matches(held.bound, tool, arguments, default_false_previews)
    ):
        return None
    del _continuations[key]
    if now >= held.until:
        return None
    return Redemption(ApprovalState.SPENT, held.approver, held.basis)


def hold_continuation(
    reference: str,
    approver: str,
    *,
    asker: tuple[str, ...],
    question: str,
    now: datetime,
    basis: ApprovalBasis = ApprovalBasis.ANOTHER_PERSON,
) -> None:
    """Remember that the call this reference admitted awaits its answer."""
    proof = _parse(reference)
    _hold(
        proof.approval_id,
        proof,
        approver,
        asker,
        question,
        proof.expires_at,
        now,
        basis,
    )


def take_continuation(
    reference: Any,
    *,
    tool: str,
    arguments: Mapping[str, Any] | None,
    asker: tuple[str, ...],
    question: object,
    now: datetime,
    default_false_previews: Collection[str] = (),
) -> str | None:
    """The approver, once, when this is the answer to the held question.

    The reference, tool and argument digest must be those the call was admitted
    on, asked by the same asker with the same one-use value, and in date.
    """
    continued = _continue_proof(
        reference,
        tool=tool,
        arguments=arguments,
        asker=asker,
        question=question,
        now=now,
        default_false_previews=default_false_previews,
    )
    return continued.approver if continued else None


def _continue_proof(
    reference: Any,
    *,
    tool: str,
    arguments: Mapping[str, Any] | None,
    asker: tuple[str, ...],
    question: object,
    now: datetime,
    default_false_previews: Collection[str],
) -> Redemption | None:
    """:func:`take_continuation` with all that is known of the approval."""
    if not isinstance(reference, str) or not reference:
        return None
    try:
        proof = _parse(reference)
    except ApprovalRefused:
        return None
    held = _continuations.get(proof.approval_id)
    if held is None or held.bound != proof:
        return None
    return _take(
        proof.approval_id,
        tool,
        arguments,
        asker,
        question,
        now,
        default_false_previews,
    )


class Redemption(NamedTuple):
    """A spent approval, the principal that approved it and what it rests on."""

    state: ApprovalState
    approver: str
    basis: ApprovalBasis = ApprovalBasis.ANOTHER_PERSON


async def redeem(
    reference: Any,
    *,
    tool: str,
    arguments: Mapping[str, Any] | None,
    caller: str,
    tenant: str,
    now: datetime,
    default_false_previews: Collection[str] = (),
    standing_refusal: str | None = "approval_standing_not_accepted",
) -> Redemption:
    """Redeem ``reference`` for this exact call; return ``SPENT`` or raise :class:`ApprovalRefused`.

    ``now`` must be timezone-aware. ``caller`` and ``tenant`` are the
    authenticated transport actor. The verifier is asked once, and only for a
    proof already bound to this call and still in date. ``standing_refusal`` is the
    code that refuses a standing approval of this call; only ``None`` accepts one.
    """
    state = ApprovalState.REQUESTED
    if not isinstance(reference, str) or not reference:
        raise ApprovalRefused("approval_required", state)
    if caller == ANONYMOUS_ACTOR.actor_id:
        raise ApprovalRefused("approval_caller_anonymous", transition(state, "reject"))
    verifier = _verifier
    if verifier is None:
        raise ApprovalRefused(
            "approval_verifier_unconfigured", transition(state, "reject")
        )
    proof = _parse(reference)
    registration = verifier.connector
    if (
        not _speaks_for(proof, caller, tenant)
        or not registration
        or proof.connector != registration
        or not _digest_matches(proof, tool, arguments, default_false_previews)
    ):
        raise ApprovalRefused("approval_unbound", transition(state, "reject"))
    if now >= proof.expires_at:
        raise ApprovalRefused("approval_expired", transition(state, "lapse"))
    verdict = await _ask(verifier, proof, state)
    return _approved(proof.caller, verdict, state, standing_refusal)


def _approved(
    caller: str,
    verdict: ApprovalVerdict,
    state: ApprovalState,
    standing_refusal: str | None,
) -> Redemption:
    """The rules on who approved, for the answer of an issuer and for a voucher alike."""
    own = verdict.own_approval or caller in (verdict.approver, verdict.person)
    basis = _basis(verdict)
    code = None
    if not verdict.person:
        code = "approval_not_a_person"
    elif verdict.standing_approval and verdict.sole_approver_in_person:
        # Nobody looked, and somebody looked in person: one of the two is untrue.
        code = "approval_contradictory"
    elif verdict.standing_approval:
        code = standing_refusal
    elif own and basis is ApprovalBasis.ANOTHER_PERSON:
        code = "approval_self_approved"
    if code is not None:
        raise ApprovalRefused(code, transition(state, "reject"))
    state = transition(state, "verify")
    return Redemption(transition(state, "spend"), verdict.approver, basis)


def _basis(verdict: ApprovalVerdict) -> ApprovalBasis:
    if verdict.standing_approval:
        return ApprovalBasis.STANDING_APPROVAL
    if verdict.sole_approver_in_person:
        return ApprovalBasis.SOLE_APPROVER_IN_PERSON
    return ApprovalBasis.ANOTHER_PERSON


async def _ask(
    verifier: ApprovalVerifier, proof: ApprovalProof, state: ApprovalState
) -> ApprovalVerdict:
    """The issuer's verdict; anything but a clear yes refuses."""
    try:
        verdict = await verifier.redeem(proof)
    except ApprovalRefused:
        raise
    except Exception as error:
        # The kind only: an error's text can hold the token or the answer.
        _logger.warning(
            "approval_unconfirmed: %s for approval %s",
            type(error).__name__,
            proof.approval_id,
        )
        raise ApprovalRefused(
            "approval_unconfirmed", transition(state, "reject")
        ) from None
    if verdict is None:
        raise ApprovalRefused("approval_unbound", transition(state, "reject"))
    if not isinstance(verdict, ApprovalVerdict):
        raise ApprovalRefused("approval_unconfirmed", transition(state, "reject"))
    return verdict
