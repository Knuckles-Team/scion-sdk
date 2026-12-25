"""Fail-closed destructive confirmation across supported MCP protocol eras."""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
import time
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from mcp.shared.exceptions import MCPError
from mcp.types import (
    ClientCapabilities,
    ElicitationCapability,
    ElicitRequest,
    ElicitRequestFormParams,
    InputRequiredResult,
)
from pydantic import BaseModel, StrictBool

from scion_sdk.approved_call import require_approved_payment
from scion_sdk.identity import current_actor
from scion_sdk.mcp.approval import gate_admitted

_logger = logging.getLogger(__name__)

_MODERN_MCP_PROTOCOL = "2026-07-28"
_CONFIRMATION_INPUT_KEY = "destructive_action_confirmation"

#: How long a question may wait for its answer.
_ANSWER_SECONDS = 300.0
#: The most questions waiting at once; the oldest is forgotten first.
_MAX_PENDING = 1024
#: One-use value of a question -> (digest of the call, asker, deadline). It stays
#: in this process: after a restart the person is asked again.
_pending: dict[str, tuple[str, tuple[str, ...], float]] = {}


#: Set while an inner call runs under a client's call that a person approved.
_covered: ContextVar[bool] = ContextVar("scion_confirmation_covered", default=False)


#: Set while a call runs that its class function put below destructive.
_below: ContextVar[bool] = ContextVar("scion_judged_below", default=False)


@contextmanager
def _judged_below() -> Iterator[None]:
    """Within the block nothing destructive was judged, so nothing answers for it."""
    token = _below.set(True)
    try:
        yield
    finally:
        _below.reset(token)


def _is_judged_below() -> bool:
    return _below.get()


@contextmanager
def covered_by_client_call() -> Iterator[None]:
    """Within the block, the client's approved call already answered the question."""
    token = _covered.set(True)
    try:
        yield
    finally:
        _covered.reset(token)


def is_covered() -> bool:
    """True inside an inner call of a client's approved call."""
    return _covered.get()


def _open_question(digest: str, who: tuple[str, ...]) -> str:
    """Remember a question and return its random one-use value."""
    while len(_pending) >= _MAX_PENDING:
        del _pending[next(iter(_pending))]
    value = secrets.token_urlsafe(32)
    _pending[value] = (digest, who, time.monotonic() + _ANSWER_SECONDS)
    return value


def _take_question(value: object, digest: str, who: tuple[str, ...]) -> bool:
    """True once, for the same call by the same asker, before the deadline."""
    held = _pending.pop(value, None) if isinstance(value, str) else None
    return held is not None and held[:2] == (digest, who) and time.monotonic() < held[2]


def _asked_question(result: Any) -> str | None:
    """The one-use value when ``result`` asks the SDK's own confirmation question.

    That question is asked before the tool's effect, so the answered call is the
    same execution; a question of the tool's own says nothing about what it did.
    """
    # Never `or`: a question is falsy, so that a boolean guard stays closed.
    asked = getattr(result, "input_required", None)
    asked = result if asked is None else asked
    value = getattr(asked, "request_state", None)
    return value if isinstance(value, str) and value in _pending else None


def _asker(ctx: Any) -> tuple[str, ...]:
    """Who is asking: the principal, and the transport session when it has one."""
    actor = current_actor()
    request = getattr(getattr(ctx, "request_context", None), "request", None)
    headers = getattr(request, "headers", None) or {}
    return (actor.tenant_id, actor.actor_id, headers.get("mcp-session-id", ""))


class _DestructiveActionConfirmation(BaseModel):
    confirmed: StrictBool


class _FailClosedInputRequiredResult(InputRequiredResult):
    """Keep legacy boolean guards fail-closed while new callers propagate us."""

    def __bool__(self) -> bool:
        return False


def _confirmation_binding(
    action_description: str, arguments: Mapping[str, Any] | None
) -> str | None:
    """Bind a modern confirmation response to this action and its arguments."""
    try:
        payload = json.dumps(
            {"action": action_description, "arguments": dict(arguments or {})},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _input_required_result(
    action_description: str, question: str
) -> InputRequiredResult:
    """Ask for an explicit boolean confirmation in a modern MCP round trip."""
    return _FailClosedInputRequiredResult(
        result_type="input_required",
        input_requests={
            _CONFIRMATION_INPUT_KEY: ElicitRequest(
                method="elicitation/create",
                params=ElicitRequestFormParams(
                    message=f"Are you sure you want to {action_description}?",
                    requested_schema={
                        "type": "object",
                        "properties": {
                            "confirmed": {
                                "type": "boolean",
                                "title": "Confirm this destructive action",
                            }
                        },
                        "required": ["confirmed"],
                    },
                ),
            )
        },
        request_state=question,
    )


def _accepted_modern_response(response: Any) -> bool:
    content = getattr(response, "content", None)
    return bool(
        getattr(response, "action", None) == "accept"
        and isinstance(content, Mapping)
        and content.get("confirmed") is True
    )


def _confirm_modern_destructive(
    ctx: Any,
    action_description: str,
    arguments: Mapping[str, Any] | None,
) -> bool | InputRequiredResult:
    binding = _confirmation_binding(action_description, arguments)
    if binding is None:
        _logger.warning("Could not bind destructive confirmation; operation denied")
        return False

    responses = getattr(ctx, "input_responses", None)
    request_state = getattr(ctx, "request_state", None)
    if responses is None and request_state is None:
        question = _open_question(binding, _asker(ctx))
        return _input_required_result(action_description, question)
    answered = _take_question(request_state, binding, _asker(ctx))
    if not answered or not isinstance(responses, Mapping):
        return False
    return _accepted_modern_response(responses.get(_CONFIRMATION_INPUT_KEY))


async def _confirm_legacy_destructive(ctx: Any, action_description: str) -> bool:
    try:
        result = await ctx.elicit(
            f"Are you sure you want to {action_description}?",
            response_type=_DestructiveActionConfirmation,
        )
    except Exception:
        _logger.warning("Elicitation failed; destructive operation denied")
        return False
    return bool(
        result.action == "accept" and getattr(result.data, "confirmed", None) is True
    )


def elicitation_unavailable(ctx: Any) -> bool:
    """True when the live client did not advertise the elicitation capability.

    Such a client can neither answer a legacy elicitation nor resume a modern
    input-required result, so asking would fail the call at the protocol level.
    A context that exposes no capability check is not judged here.
    """
    session = getattr(ctx, "session", None)
    check = getattr(session, "check_client_capability", None)
    if not callable(check):
        return False
    try:
        return not check(ClientCapabilities(elicitation=ElicitationCapability()))
    except Exception:
        return False


def _require_approval() -> None:
    """Refuse a destructive step of a call that no redeemed approval stands behind.

    The client answers a question, and the client can be the agent that asks for the
    call. So an answer is never the approval: it only adds to one.
    """
    if gate_admitted():
        return
    raise MCPError(
        -32000,
        "approval_required",
        {"reason": "approval_required", "effect": "destructive", "because": "step"},
    )


def confirmation_refusal(ctx: Any, operation: str) -> dict[str, Any]:
    """Cancellation payload for a destructive call that no person confirmed.

    When the client cannot elicit, the payload says what the call needs. It never
    names an argument that would let the caller confirm the call itself.
    """
    payload: dict[str, Any] = {"cancelled": True, "operation": operation}
    if elicitation_unavailable(ctx):
        payload["reason"] = (
            "a person must approve this call: this client cannot show the question, "
            "so make the call through a host that asks the person; an argument of "
            "the call is never an approval"
        )
    return payload


async def ctx_confirm_destructive(
    ctx: Any,
    action_description: str,
    *,
    confirmation_arguments: Mapping[str, Any] | None = None,
) -> bool | InputRequiredResult:
    """Put a question of the tool's own to the person behind an approved call.

    Without a redeemed approval the step refuses with ``approval_required`` and asks
    nothing (SCION-CONNECTOR-CONTROL-R994.2). Ask before the tool's first effect: an answered question starts the tool
    again from the beginning, on the same approval.

    Modern MCP returns an input request and only continues when the client
    retries with an accepted response. The request carries a random one-use
    value; the digest of the action and arguments stays in this process, so the
    answer counts once, for that call, from that caller, within five minutes.
    Earlier protocol versions use FastMCP's elicitation request. Any missing
    context, response, or protocol identity denies by default.

    No argument of the call answers the question, because the caller may be an
    agent. A client that cannot elicit is refused, never sent an input request it
    cannot answer.
    """
    if _covered.get():
        return True
    _require_approval()
    return await _ask_destructive(ctx, action_description, confirmation_arguments)


async def confirm_this_call(
    ctx: Any, operation: str, arguments: Mapping[str, Any] | None = None
) -> bool | InputRequiredResult:
    """Whether the call itself may run, for the guards of the SDK.

    An approval that the serving gate redeemed was given for exactly this tool and
    these arguments, so it is the answer; without one the call refuses with
    ``approval_required``. A question of the tool's own about something it found goes
    to :func:`ctx_confirm_destructive` and is asked in the approved call.
    """
    if gate_admitted():
        return True
    return await ctx_confirm_destructive(
        ctx, operation, confirmation_arguments=arguments
    )


async def _ask_destructive(
    ctx: Any, action_description: str, arguments: Mapping[str, Any] | None
) -> bool | InputRequiredResult:
    """Put the question to the person behind the live client; deny by default."""
    if not ctx:
        return False
    if elicitation_unavailable(ctx):
        _logger.warning("Client cannot elicit; destructive operation denied")
        return False
    request_context = getattr(ctx, "request_context", None)
    protocol_version = getattr(request_context, "protocol_version", None)
    if not isinstance(protocol_version, str):
        return False
    if protocol_version >= _MODERN_MCP_PROTOCOL:
        return _confirm_modern_destructive(ctx, action_description, arguments)
    return await _confirm_legacy_destructive(ctx, action_description)


def ctx_payment_approver(ctx: Any) -> Callable[[Any], Awaitable[bool]]:
    """An approver for ``PaymentAuthorization`` that shows the payment through ``ctx``.

    It asks only in an approved call of a tool that names ``money``, and refuses any
    other call without a question. The question shows the amount and the payee, which
    the approval of the call may not hold; an input request in the modern era denies,
    since a payment cannot resume mid-call.
    """

    async def approve(challenge: Any) -> bool:
        description = (
            f"pay {challenge.amount} {challenge.currency} to {challenge.payee}"
        )
        require_approved_payment()
        return await _ask_destructive(ctx, description, None) is True

    return approve
