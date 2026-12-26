"""Caller-scoped tool context and ordered progress for every served call.

SCION-CONNECTOR-CONTROL-R050.2-R050.5. :class:`ToolContextMiddleware` runs after
the actor binding and builds one :class:`ToolExecutionContext` per ``tools/call``
from the bound actor, the server name and the tool name. Each call owns one
:class:`OrderedProgress` and one :class:`RequestCache`. A call refuses before
any backend effect on a blank identity, a destructive operation without an
approval reference, or a repeated request id. A tool lookup that fails counts
as destructive, and a call whose tool the gate did not find is answered as
unknown instead of being dispatched. Each call writes one
``tool_call_receipt`` and carries it in ``_meta["scion/receipt"]``; the receipt
holds no cached value, credential or raw argument. Arbora verifies approvals
and stores receipts; the SDK keeps no durable store.

A tool may call tools of its own server while it serves a request. Such an
inner call belongs to the client's call (SCION-CONNECTOR-CONTROL-R969): it is
not a repeated request, its effects and progress are the client call's, and it
runs under the client call's approval and confirmation without asking again. An
inner tool that declares more than the client's tool does (destructive, or an
owner approval) is refused before it runs.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import uuid
from collections import OrderedDict
from collections.abc import Callable, Mapping
from contextlib import nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple, NoReturn

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from fastmcp.tools.function_tool import FunctionTool
from mcp.shared.exceptions import MCPError
from mcp.types import TextContent, ToolAnnotations

from scion_sdk.approved_call import payment_scope
from scion_sdk.config import setting
from scion_sdk.error_text import client_text
from scion_sdk.graphql_call import GraphQLOperation, graphql_scope, stated_documents
from scion_sdk.identity import ANONYMOUS_ACTOR, ActorType, current_actor
from scion_sdk.mcp.approval import (
    APPROVAL_CODES,
    CONFIGURE_HINT,
    ApprovalBasis,
    ApprovalRefused,
    ApprovalState,
    Redemption,
    _continue_proof,
    approval_id_of,
    gate_scope,
    hold_continuation,
    redeem,
)
from scion_sdk.mcp.approval_voucher import (
    VOUCHER_META_KEY,
    _continue_voucher,
    _hold_voucher,
    _voucher_approval_id,
    check_voucher,
)
from scion_sdk.mcp.confirmation import (
    _asked_question,
    _asker,
    _judged_below,
    covered_by_client_call,
)
from scion_sdk.mcp.context import (
    ToolExecutionContext,
    ToolExecutionResult,
    ToolProgress,
    ctx_log,
)
from scion_sdk.mcp.declared_effects import (
    CONSEQUENCE_VALUES,
    CONSEQUENCES_META_KEY,
    _may_move_money,
)
from scion_sdk.mcp.destructive import (
    declared_destructive_actions,
    honoured_previews,
    is_declared_preview,
)
from scion_sdk.mcp.dispatch_effect import (
    EFFECT_BY_CALL_META_KEY,
    DispatchEffect,
    _class_of_call,
    _declared_by_call,
    _judged_as,
)
from scion_sdk.mcp.dispatch_lookup import (
    dispatched_tool,
    repeated_typed_arguments,
    unknown_tool,
)
from scion_sdk.mcp.listing_memo import ListingMemo
from scion_sdk.mcp.progress import OrderedProgress
from scion_sdk.mcp.request_cache import RequestCache
from scion_sdk.mcp.returned_refusals import marked
from scion_sdk.privacy import sanitize_tool_response
from scion_sdk.tool_labels import (
    NOT_DECLARED,
    UNSTATED_SENTENCE,
    declares_destructive,
    needs_approval,
    stated_effect,
    tool_labels,
)

__all__ = [
    "APPROVAL_META_KEY",
    "APPROVAL_STATE_META_KEY",
    "EFFECT_META_KEY",
    "RECEIPT_META_KEY",
    "REFUSAL_CODES",
    "ToolContextMiddleware",
    "ToolRefusal",
    "current_tool_context",
    "current_tool_progress",
    "record_effect",
    "refuse_untouched",
]

APPROVAL_META_KEY = "arbora/approval_ref"
RECEIPT_META_KEY = "scion/receipt"
#: Request meta by which a caller states that no approval is present.
APPROVAL_STATE_META_KEY = "scion/approval"
#: ``stage`` of a refusal that promises that nothing happened.
_STAGE = "before_effect"
#: Result meta of a tool whose class depends on the call: the class that ran.
EFFECT_META_KEY = "scion/effect"
REFUSAL_CODES = frozenset(
    {
        "invalid_context",
        "invalid_progress",
        *APPROVAL_CODES,
        "deadline_exceeded",
        "cancelled",
        "delivery_failed",
        "recovery_unavailable",
    }
)
_LEDGER_ENTRIES = 1024
_REFUSAL_RPC_CODE = -32000
#: Tool metadata flags that name a consequence a class alone does not state.
_CONSEQUENCES = ("owner_approval_required",)
_logger = logging.getLogger(__name__)


class ToolRefusal(Exception):
    """A call was refused; ``code`` is one of :data:`REFUSAL_CODES`."""

    def __init__(self, code: str) -> None:
        if code not in REFUSAL_CODES:
            raise ValueError("unknown refusal code")
        super().__init__(code)
        self.code = code

    def to_error(self) -> MCPError:
        return MCPError(_REFUSAL_RPC_CODE, self.code, {"reason": self.code})


class _Ceiling(NamedTuple):
    """What the client's call declares; no call made inside it may declare more."""

    tool: str
    effect: str
    consequences: frozenset[str]


#: The ceiling of a state that admits nothing stronger than a read.
_NOTHING = _Ceiling("", "read", frozenset())


class _InnerRefusal(MCPError):
    """An inner call was refused; the client's tool gets it as a plain error.

    An approval of the client's call would not lift it, so it is not passed on
    as the refusal of that call.
    """


class _Untouched(MCPError):
    """A tool's own statement that it refused before any effect."""


@dataclass
class _CallState:
    context: ToolExecutionContext
    progress: OrderedProgress
    cache: RequestCache[Any]
    effect_receipt_ref: str | None = None
    effect_started: bool = False
    #: The middleware serving the call, and whether it is still being served.
    gate: object = None
    running: bool = True
    #: The client call's declaration, and the approver of its approval.
    ceiling: _Ceiling = _NOTHING
    approver: str | None = None
    basis: ApprovalBasis | None = None
    counters: dict[str, int] = field(
        default_factory=lambda: {"cache_hits": 0, "notification_loss": 0}
    )


_state: ContextVar[_CallState | None] = ContextVar("scion_tool_call", default=None)


def current_tool_context() -> ToolExecutionContext | None:
    """The context of the call being served, or ``None`` outside one."""
    state = _state.get()
    return state.context if state else None


def current_tool_progress() -> OrderedProgress | None:
    """The ordered progress of the call being served."""
    state = _state.get()
    return state.progress if state else None


def record_effect(receipt_ref: str | None = None) -> None:
    """Mark that a source effect may have happened; optionally its receipt reference."""
    state = _state.get()
    if state is not None:
        state.effect_started = True
        if receipt_ref:
            state.effect_receipt_ref = receipt_ref


def _deadline_seconds() -> int:
    value = setting("SCION_TOOL_DEADLINE_SECONDS", 300, cast=int)
    return value if isinstance(value, int) and 1 <= value <= 3600 else 300


def _asks_for_input(result: Any) -> bool:
    """The call stopped to ask the client for input and will be sent again to continue."""
    return getattr(result, "input_required", None) is not None


class ToolContextMiddleware(Middleware):
    """Build and bind one execution context per ``tools/call``."""

    def __init__(
        self,
        connector_id: str,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._connector = connector_id
        self._clock = clock or (lambda: datetime.now(UTC))
        self._ledger: OrderedDict[str, str] = OrderedDict()
        self._listed = ListingMemo(_as_listed)

    async def on_list_tools(
        self, context: MiddlewareContext[Any], call_next: Any
    ) -> Any:
        return [self._listed(tool) for tool in await call_next(context)]

    async def on_call_tool(
        self, context: MiddlewareContext[Any], call_next: Any
    ) -> Any:
        fast_ctx = context.fastmcp_context
        tool = str(getattr(context.message, "name", ""))
        meta = _message_meta(fast_ctx)
        _withhold_meta(fast_ctx)
        resumed = (_asker(fast_ctx), getattr(fast_ctx, "request_state", None))
        judged = await _judge(fast_ctx, context.message)
        if not judged.found:
            call_next = _refuse_unknown
        if judged.repeated:
            # Before the approval, so that a refused call spends none.
            raise MCPError(
                _REFUSAL_RPC_CODE,
                "INVALID_ARGUMENT: params_json repeats a typed argument: "
                + ", ".join(judged.repeated),
                {"reason": "INVALID_ARGUMENT"},
            )
        try:
            execution = self._execution(fast_ctx, tool, meta)
            outer = self._outer(execution)
            admitted = await self._admit(
                tool, execution, meta, judged, context.message.arguments, outer, resumed
            )
            approver = admitted.approver if admitted else None
        except ToolRefusal as refusal:
            raise _gate_refusal(refusal.code, judged, _state.get()) from None
        state = self._state_for(execution, fast_ctx, outer)
        preview = is_declared_preview(context.message.arguments, judged.previews)
        ceiling = outer.ceiling if outer else _ceiling(tool, judged)
        if preview:
            # A dry run changes nothing, so nothing inside it may change anything.
            state.ceiling = _Ceiling(tool, "dry run", frozenset())
        else:
            state.ceiling = ceiling
            state.approver = approver or (outer.approver if outer else None)
            source = admitted or outer
            state.basis = source.basis if source else None
        # A call its own declaration puts below destructive is not asked about.
        lowered = bool(judged.because) and not judged.destructive
        covered = not preview and bool(outer and outer.approver)
        if outer is not None and not preview and not judged.read_only:
            # Once an inner call above read is entered, the outer call may no
            # longer say that nothing happened.
            outer.effect_started = True
        # A read can stop at any moment; what a change did by then nobody could say.
        limit = _deadline_seconds() if judged.read_only and outer is None else None
        with (
            gate_scope(approver) if approver else nullcontext(),
            payment_scope(bool(approver) and not preview and judged.moves_money),
            covered_by_client_call() if covered else nullcontext(),
            _judged_below() if lowered and not covered else nullcontext(),
            _judged_as(judged.state),
            graphql_scope(
                reads=judged.read_only or preview,
                judged=judged.state,
                # A call that has to be approved is here only when it was.
                approved=judged.destructive,
                documents=judged.documents,
            ),
        ):
            try:
                result = await self._serve(
                    fast_ctx, tool, state, meta, context, call_next, limit
                )
            except MCPError as raised:
                entered = _refusal_after_entry(raised)
                if outer is not None:
                    raise _inner(entered) from None
                # Only the gate, and a tool through refuse_untouched, can say that
                # nothing happened. Above a read, any other refusal may follow an
                # effect, so it is an answer and not a request to send again.
                untouched = isinstance(entered, _Untouched) and not state.effect_started
                if entered is None or not judged.found or judged.read_only or untouched:
                    raise (entered or raised) from None
                result = _failed_after_possible_write(entered)
            except Exception as exc:
                if not judged.because or judged.read_only:
                    raise
                result = _failed_after_possible_write(exc)
        if judged.because or (result.meta or {}).get("reason") in REFUSAL_CODES:
            # A preview changes nothing. Written last: a tool cannot state its own.
            stated = "read" if preview else _effect(judged)
            # A question for more input is sent as its own object, with its meta.
            asked = getattr(result, "input_required", None)
            target = result if asked is None else asked
            target.meta = {**(target.meta or {}), EFFECT_META_KEY: stated}
        if outer is None and approver and _asks_for_input(result):
            question = _asked_question(result)
            if question is None or state.effect_started:
                answer = _failed_after_possible_write(
                    ToolRefusal("approval_continuation_refused").to_error()
                )
                # The effect and receipt of the call that asked stay on the answer.
                asked = getattr(result, "input_required", None)
                told = result if asked is None else asked
                answer.meta = {
                    **(told.meta or {}),
                    **(answer.meta or {}),
                    EFFECT_META_KEY: _effect(judged),
                }
                return answer
            voucher = meta.get(VOUCHER_META_KEY)
            hold = hold_continuation if voucher is None else _hold_voucher
            hold(
                str(meta[APPROVAL_META_KEY] if voucher is None else voucher),
                approver,
                asker=resumed[0],
                question=question,
                now=self._clock(),
                basis=state.basis or ApprovalBasis.ANOTHER_PERSON,
            )
        return result

    async def _serve(
        self,
        fast_ctx: Any,
        tool: str,
        state: _CallState,
        meta: dict[str, Any],
        context: MiddlewareContext[Any],
        call_next: Any,
        limit: float | None = None,
    ) -> Any:
        outer = self._outer(state.context)
        token = _state.set(state)
        reason, outcome = "succeeded", "succeeded"
        try:
            async with asyncio.timeout(limit):
                answer = await call_next(context)
            result = marked(answer, REFUSAL_CODES)
            if result is not answer:
                reason = str(result.meta["reason"])
                outcome = "uncertain" if state.effect_started else "failed"
        except ToolRefusal as refusal:
            reason = outcome = refusal.code
            raise refusal.to_error() from None
        except ToolError as error:
            refused = _refusal_of(error)
            reason = str((refused.error.data or {})["reason"]) if refused else "failed"
            outcome = "uncertain" if state.effect_started else "failed"
            if refused is None:
                raise
            raise refused from None
        except TimeoutError:
            reason = outcome = "deadline_exceeded"
            raise ToolRefusal("deadline_exceeded").to_error() from None
        except BaseException:
            reason = "failed"
            outcome = "uncertain" if state.effect_started else "failed"
            raise
        finally:
            _state.reset(token)
            state.running = False
            if outer is None:
                self._remember(_ledger_key(state.context), outcome)
            elif state.effect_started:
                outer.effect_started = True
                outer.effect_receipt_ref = (
                    state.effect_receipt_ref or outer.effect_receipt_ref
                )
            await self._receipt(fast_ctx, state, tool, reason, outcome, meta)
        return _with_receipt(
            result, state, tool, reason, outcome, meta, self._connector
        )

    def _execution(
        self, fast_ctx: Any, tool: str, meta: dict[str, Any]
    ) -> ToolExecutionContext:
        actor = current_actor()
        # An unauthenticated caller has no tenant; it runs in the reserved
        # "anonymous" scope and holds no entitlements (the tool refuses it).
        tenant = actor.tenant_id or (
            "anonymous" if actor.actor_type is ActorType.ANONYMOUS else ""
        )
        request_id = str(getattr(fast_ctx, "request_id", "") or uuid.uuid4().hex)
        session = _session(fast_ctx)
        token = meta.get("progressToken")
        try:
            return ToolExecutionContext(
                tenant_id=tenant,
                actor_id=actor.actor_id,
                session_id=session,
                request_id=request_id,
                connector_id=self._connector,
                operation_id=tool,
                deadline=self._clock() + timedelta(seconds=_deadline_seconds()),
                progress_token=token if isinstance(token, str | int) else None,
            )
        except ValueError:
            raise ToolRefusal("invalid_context") from None

    def _outer(self, execution: ToolExecutionContext) -> _CallState | None:
        """The running call of this server, for this request, that makes this one.

        The state is bound in this process only, so a client cannot claim it. A
        call made after the client's call ended is not part of it.
        """
        state = _state.get()
        if state is None or state.gate is not self or not state.running:
            return None
        same = _ledger_key(state.context) == _ledger_key(execution)
        return state if same else None

    async def _admit(
        self,
        tool: str,
        execution: ToolExecutionContext,
        meta: dict[str, Any],
        judged: _Judgement,
        arguments: dict[str, Any] | None = None,
        outer: _CallState | None = None,
        resumed: tuple[tuple[str, ...], object] = ((), None),
    ) -> Redemption | None:
        """Admit the call; the approval when one was redeemed for it (SCION-CONNECTOR-CONTROL-R944)."""
        if outer is None and _ledger_key(execution) in self._ledger:
            raise ToolRefusal("recovery_unavailable")
        preview = is_declared_preview(arguments, judged.previews)
        if outer is not None:
            if preview:
                return None
            _require_within(outer.ceiling, tool, judged)
            return _of_the_outer_call(outer, judged)
        if not judged.destructive or preview:
            return None
        if meta.get(APPROVAL_STATE_META_KEY) == "absent":
            # The caller says it has not asked anyone: nothing else is consent.
            raise ToolRefusal("approval_required")
        voucher = meta.get(VOUCHER_META_KEY)
        if voucher is not None:
            # It decides alone: a refused one is never followed by a redemption.
            return self._vouched(voucher, tool, execution, judged, arguments, resumed)
        reference = meta.get(APPROVAL_META_KEY)
        continued = _continue_proof(
            reference,
            tool=tool,
            arguments=arguments,
            asker=resumed[0],
            question=resumed[1],
            now=self._clock(),
            default_false_previews=judged.default_false_previews,
        )
        if continued:
            return continued
        try:
            return await redeem(
                reference,
                tool=tool,
                arguments=arguments,
                caller=execution.actor_id,
                tenant=execution.tenant_id,
                now=self._clock(),
                default_false_previews=judged.default_false_previews,
                standing_refusal=_standing_refusal(judged),
            )
        except ApprovalRefused as refused:
            raise ToolRefusal(refused.code) from None

    def _vouched(
        self,
        voucher: Any,
        tool: str,
        execution: ToolExecutionContext,
        judged: _Judgement,
        arguments: dict[str, Any] | None,
        resumed: tuple[tuple[str, ...], object],
    ) -> Redemption:
        """The approval that the voucher of the host states for this call."""
        if execution.actor_id == ANONYMOUS_ACTOR.actor_id:
            raise ToolRefusal("approval_caller_anonymous")
        now, previews = self._clock(), judged.default_false_previews
        try:
            return _continue_voucher(
                voucher,
                tool=tool,
                arguments=arguments,
                asker=resumed[0],
                question=resumed[1],
                now=now,
                default_false_previews=previews,
            ) or check_voucher(
                voucher,
                connector=self._connector,
                tool=tool,
                arguments=arguments,
                now=now,
                default_false_previews=previews,
                standing_refusal=_standing_refusal(judged),
            )
        except ApprovalRefused as refused:
            raise ToolRefusal(refused.code) from None

    def _state_for(
        self,
        execution: ToolExecutionContext,
        fast_ctx: Any,
        outer: _CallState | None,
    ) -> _CallState:
        if outer is not None:
            return _CallState(
                context=execution,
                progress=outer.progress,
                cache=outer.cache,
                gate=self,
                counters=outer.counters,
            )
        counters = {"cache_hits": 0, "notification_loss": 0}

        async def send(token: str | int, progress: ToolProgress) -> None:
            try:
                await fast_ctx.report_progress(
                    progress=progress.completed,
                    total=progress.total,
                    message=progress.message,
                )
            except Exception:
                counters["notification_loss"] += 1
                raise ToolRefusal("delivery_failed") from None

        state = _CallState(
            context=execution,
            progress=OrderedProgress(execution, send, lambda text: text),
            cache=RequestCache(execution, lambda value: True),
            gate=self,
        )
        state.counters = counters
        return state

    def _remember(self, request_id: str, outcome: str) -> None:
        self._ledger[request_id] = outcome
        self._ledger.move_to_end(request_id)
        while len(self._ledger) > _LEDGER_ENTRIES:
            self._ledger.popitem(last=False)

    async def _receipt(
        self,
        fast_ctx: Any,
        state: _CallState,
        tool: str,
        reason: str,
        outcome: str,
        meta: dict[str, Any],
    ) -> None:
        body = _receipt_body(state, tool, reason, outcome, meta, self._connector)
        await ctx_log(
            fast_ctx,
            json.dumps({"event": "tool_call_receipt", **body}, sort_keys=True),
            logger=_logger,
        )


def _message_meta(fast_ctx: Any) -> dict[str, Any]:
    raw = getattr(getattr(fast_ctx, "request_context", None), "meta", None)
    if raw is None:
        return {}
    dump = raw.model_dump() if hasattr(raw, "model_dump") else dict(raw)
    return {k: v for k, v in dump.items() if v is not None}


def _withhold_meta(fast_ctx: Any) -> None:
    """Take the approval's request meta away from everything the call reaches.

    A proxied tool forwards the request meta to its upstream server, which must
    never receive an approval proof.
    """
    raw = getattr(getattr(fast_ctx, "request_context", None), "meta", None)
    if not isinstance(raw, dict):
        return
    # Only these: the run id (``scion/run``) is read further down the call.
    for key in [
        k for k in raw if str(k).startswith("arbora/") or k == APPROVAL_STATE_META_KEY
    ]:
        del raw[key]


def _ledger_key(execution: ToolExecutionContext) -> str:
    """A request id is only unique within one client's session, so key the ledger by both."""
    return f"{execution.tenant_id}\x00{execution.session_id}\x00{execution.request_id}"


def _session(fast_ctx: Any) -> str:
    try:
        return str(fast_ctx.session_id)
    except Exception:
        return "local"


class _Judgement(NamedTuple):
    """What the gate learned about the called tool."""

    found: bool
    destructive: bool
    previews: frozenset[str] = frozenset()
    default_false_previews: frozenset[str] = frozenset()
    #: Keys of ``params_json`` that name a typed argument of the tool.
    repeated: tuple[str, ...] = ()
    read_only: bool = False
    #: Consequences the tool declares beyond its class.
    consequences: frozenset[str] = frozenset()
    #: Why a tool whose class depends on the call has this class; else empty.
    because: str = ""
    #: What its class function judged the call by.
    state: Any = None
    #: The tool says nothing about its effect, which is why its call asks.
    unstated: bool = False
    #: By the declaration of the tool or the class of this call; true as well when
    #: one of them cannot be read.
    moves_money: bool = False
    #: The GraphQL documents that the tool states to send.
    documents: frozenset[GraphQLOperation] = frozenset()


def _default_false(tool: Any, names: frozenset[str]) -> frozenset[str]:
    """The declared previews for which ``False`` and no argument are one call."""
    return frozenset(
        name
        for name in names
        if tool.parameters["properties"][name].get("default") is False
    )


def _previews(tool: Any, arguments: Mapping[str, Any]) -> frozenset[str]:
    """The preview arguments the called tool declares it honours.

    Only a function of this server can carry the declaration: a proxied, mounted
    or rewritten tool, and a tool that takes further arguments, has none.
    """
    if type(tool) is not FunctionTool:
        return frozenset()
    schema = tool.parameters
    properties = schema.get("properties", {})
    if schema.get("additionalProperties") is not False:
        return frozenset()
    return honoured_previews(tool.fn, properties, arguments.get("action"))


async def _judge(fast_ctx: Any, message: Any) -> _Judgement:
    """Whether the call's tool was found, and whether it must be approved.

    A lookup that fails says nothing about the tool, so it counts as
    destructive (SCION-CONNECTOR-CONTROL-R944.2).
    """
    try:
        tool = await dispatched_tool(fast_ctx.fastmcp, message)
    except Exception:
        _logger.warning(
            "tool lookup failed; the call is treated as destructive", exc_info=True
        )
        return _Judgement(True, True, moves_money=True)
    annotations = getattr(tool, "annotations", None)
    routed = declared_destructive_actions(getattr(tool, "fn", _judge))
    destructive = tool is not None and (
        needs_approval(tool) or (message.arguments or {}).get("action") in routed
    )
    read_only = bool(getattr(annotations, "read_only_hint", False))
    because, state, moves_money = "", None, False
    classify = _declared_by_call(getattr(tool, "fn", None))
    if classify is not None:
        _require_flaggable(tool)
        effect, because, state, moves_money = await _class_of_call(
            classify, message.arguments
        )
        destructive = effect is DispatchEffect.DESTRUCTIVE
        read_only = effect is DispatchEffect.READ
    previews = _previews(tool, message.arguments or {})
    return _Judgement(
        tool is not None,
        destructive,
        previews,
        _default_false(tool, previews),
        repeated_typed_arguments(getattr(tool, "fn", None), message.arguments),
        read_only,
        frozenset(
            name
            for name in _CONSEQUENCES
            if (getattr(tool, "meta", None) or {}).get(name) is True
        ),
        because,
        state,
        unstated=destructive and _unstated(tool, routed),
        moves_money=moves_money or _may_move_money(getattr(tool, "meta", None) or {}),
        documents=stated_documents(getattr(tool, "fn", None)),
    )


def _unstated(tool: Any, routed: frozenset[str]) -> bool:
    """Whether an asking tool has no statement of its effect: that is why it asks."""
    if tool is None or routed:
        return False
    return not declares_destructive(tool) and stated_effect(tool) is None


def _standing_refusal(judged: _Judgement) -> str | None:
    """Why this connector takes no standing approval for the call; ``None`` takes it."""
    if judged.moves_money:
        return "approval_standing_moves_money"
    # A value that is no plain yes refuses, so a typing error never opens anything.
    if not setting("CONNECTOR_APPROVAL_ACCEPT_STANDING", True):
        return "approval_standing_not_accepted"
    return None


def _of_the_outer_call(outer: _CallState, judged: _Judgement) -> Redemption | None:
    """The approval of the client's call, for a destructive call made inside it.

    A standing approval covers there only what it would cover as a call of its own.
    """
    if not judged.destructive or outer.approver is None:
        return None
    basis = outer.basis or ApprovalBasis.ANOTHER_PERSON
    if basis is ApprovalBasis.STANDING_APPROVAL and (code := _standing_refusal(judged)):
        raise ToolRefusal(code)
    return Redemption(ApprovalState.SPENT, outer.approver, basis)


def _require_flaggable(tool: Any) -> None:
    """A per-call class only lowers a destructive tool with no further consequence."""
    meta = getattr(tool, "meta", None) or {}
    named = [name for name in _CONSEQUENCES if meta.get(name) is True]
    destructive = getattr(tool.annotations, "destructive_hint", False)
    if not destructive or named:
        raise ValueError(
            f"{tool.name}: effect_by_call needs a destructive tool without "
            "an owner approval"
        )
    declared = meta.get(CONSEQUENCES_META_KEY)
    if not isinstance(declared, list) or not all(
        isinstance(value, str) and value in CONSEQUENCE_VALUES for value in declared
    ):
        raise ValueError(
            f"{tool.name}: effect_by_call needs declared consequences, a list of "
            f"{sorted(CONSEQUENCE_VALUES)}"
        )


def _mark_by_call(tool: Any) -> Any:
    """``tool`` as listed: its meta says when its class depends on the call."""
    if _declared_by_call(getattr(tool, "fn", None)) is None:
        # Only a class function makes the flag true; a copied one is dropped.
        if EFFECT_BY_CALL_META_KEY not in (tool.meta or {}):
            return tool
        meta = {k: v for k, v in tool.meta.items() if k != EFFECT_BY_CALL_META_KEY}
        return tool.model_copy(update={"meta": meta})
    _require_flaggable(tool)
    meta = {**(tool.meta or {}), EFFECT_BY_CALL_META_KEY: True}
    return tool.model_copy(update={"meta": meta})


def _mark_unstated(tool: Any) -> Any:
    """``tool`` as listed: one that states no effect says that it asks, and why."""
    hints = getattr(tool, "annotations", None)
    if getattr(hints, "destructive_hint", None) is True or not needs_approval(tool):
        return tool
    asking = (hints or ToolAnnotations()).model_copy(
        update={"destructive_hint": True, "read_only_hint": False}
    )
    meta = dict(tool.meta or {})
    if declares_destructive(tool):
        meta["effect"] = "destructive"
    else:
        meta["effect_unresolved"] = True
    return tool.model_copy(update={"annotations": asking, "meta": meta})


#: Tag names that only a declaration gives; a tag typed by hand never takes one.
_LABELS = CONSEQUENCE_VALUES | {"reads", "writes", "destructive", NOT_DECLARED}


def _as_listed(tool: Any) -> Any:
    """``tool`` as a client sees it, with its labels as tags (R974.1).

    The labels are written last, so nothing in this server decides by them.
    """
    tool = _mark_unstated(_mark_by_call(tool))
    tags = {str(tag) for tag in tool.tags} - _LABELS | tool_labels(tool)
    return tool if tags == tool.tags else tool.model_copy(update={"tags": tags})


def _refusal_of(error: BaseException) -> MCPError | None:
    """The refusal a tool raised, which FastMCP wrapped in a plain error."""
    cause = error.__cause__ if isinstance(error, ToolError) else error
    if isinstance(cause, ToolRefusal):
        return cause.to_error()
    if isinstance(cause, _InnerRefusal):
        return None
    if isinstance(cause, MCPError) and _reason_of(cause.error.data):
        return cause
    return None


def _reason_of(data: object) -> str:
    """The closed refusal code in the data of an error, else empty."""
    reason = data.get("reason") if isinstance(data, dict) else None
    return reason if isinstance(reason, str) and reason in REFUSAL_CODES else ""


def _refusal_after_entry(error: MCPError) -> MCPError | None:
    """``error`` as a refusal from inside a tool: its closed code and nothing else.

    A downstream server's ``effect``, ``stage`` or ``because`` is not taken.
    """
    if isinstance(error, _Untouched):
        return error
    reason = _reason_of(error.error.data)
    if not reason:
        return None
    return MCPError(error.error.code, client_text(error), {"reason": reason})


def _inner(refusal: MCPError | None) -> MCPError:
    """An inner call's refusal, which the client's tool gets as a plain error."""
    error = refusal.error if refusal else None
    return _InnerRefusal(
        error.code if error else _REFUSAL_RPC_CODE,
        str(sanitize_tool_response(error.message)) if error else "refused",
        sanitize_tool_response(error.data) if error else None,
    )


def refuse_untouched(code: str = "approval_required") -> NoReturn:
    """Refuse from inside a tool that has done nothing yet.

    The caller is told that nothing happened, and may ask for the approval and
    send the call again. Call it only before the first effect.

    Raises:
        RuntimeError: an effect of this call was already recorded.
    """
    state = _state.get()
    if state is None or state.effect_started:
        raise RuntimeError("refuse_untouched: only in a tool that has had no effect")
    if code not in REFUSAL_CODES:
        raise ValueError("unknown refusal code")
    data = {"reason": code, "stage": _STAGE}
    if code == "approval_required":
        data["effect"] = "destructive"
    raise _Untouched(_REFUSAL_RPC_CODE, code, data)


def _failed_after_possible_write(error: Exception) -> ToolResult:
    """The error answer of a tool that ran and may have written, as a result.

    A raised error carries no meta, and the caller must learn the effect. A
    refusal keeps its code and data there. The text is redacted like that of a
    raised error.
    """
    meta: dict[str, Any] = {}
    if isinstance(error, MCPError):
        meta = {
            "scion/code": error.error.code,
            **sanitize_tool_response(error.error.data or {}),
        }
    text = str(sanitize_tool_response(str(error)))
    return ToolResult(
        content=[TextContent(type="text", text=text)],
        meta=meta or None,
        is_error=True,
    )


def _gate_refusal(code: str, judged: _Judgement, running: object) -> MCPError:
    """A refusal before the tool is entered; only it promises that nothing happened.

    A call made inside a running call gets the plain inner refusal instead.
    """
    data = {"reason": code, "stage": _STAGE}
    if code == "approval_required":
        reason = "unstated" if judged.unstated else "declared"
        data |= {"effect": "destructive", "because": judged.because or reason}
        if data["because"] == "unstated":
            data["detail"] = UNSTATED_SENTENCE
    if code == "approval_verifier_unconfigured":
        data["configure"] = CONFIGURE_HINT
    if getattr(running, "running", False):
        return _InnerRefusal(_REFUSAL_RPC_CODE, code, {"reason": code})
    return MCPError(_REFUSAL_RPC_CODE, code, data)


def _effect(judged: _Judgement) -> str:
    if judged.destructive:
        return "destructive"
    return "read" if judged.read_only else "write"


def _ceiling(tool: str, judged: _Judgement) -> _Ceiling:
    return _Ceiling(tool, _effect(judged), judged.consequences)


def _declared(effect: str, consequences: frozenset[str]) -> str:
    return ", ".join([effect, *sorted(consequences)])


def _require_within(ceiling: _Ceiling, tool: str, judged: _Judgement) -> None:
    """Refuse an inner tool that declares more than the client's tool does."""
    hidden = judged.destructive and ceiling.effect != "destructive"
    if not hidden and judged.consequences <= ceiling.consequences:
        return
    raise _InnerRefusal(
        _REFUSAL_RPC_CODE,
        f"approval_required: {ceiling.tool} "
        f"({_declared(ceiling.effect, ceiling.consequences)}) may not call {tool} "
        f"({_declared(_effect(judged), judged.consequences)})",
        {"reason": "approval_required"},
    )


async def _refuse_unknown(context: MiddlewareContext[Any]) -> Any:
    raise unknown_tool(context.message.name)


def _accepted_approval(meta: dict[str, Any]) -> str | None:
    """The id of the approval that admitted the call; nobody checks one on a read."""
    voucher = meta.get(VOUCHER_META_KEY)
    if voucher is not None:
        return _voucher_approval_id(voucher)
    return approval_id_of(meta.get(APPROVAL_META_KEY))


def _receipt_body(
    state: _CallState,
    tool: str,
    reason: str,
    outcome: str,
    meta: dict[str, Any],
    connector: str,
) -> dict[str, Any]:
    execution = state.context
    last = state.progress.last
    result = ToolExecutionResult(
        state=outcome
        if outcome in {"succeeded", "failed", "cancelled", "uncertain"}
        else "failed",  # type: ignore[arg-type]
        last_sequence=last.sequence if last else 0,
        effect_receipt_ref=state.effect_receipt_ref,
    )
    return {
        "tenant": execution.tenant_id,
        "actor": execution.actor_id,
        "connector": connector,
        "operation": tool,
        "request_id": execution.request_id,
        "trace_id": execution.request_id,
        "schema_digest": hashlib.sha256(tool.encode()).hexdigest(),
        "last_sequence": result.last_sequence,
        "terminal_reason": reason,
        "state": result.state,
        "approval_ref": _accepted_approval(meta) if state.approver else None,
        "approval_basis": state.basis,
        "effect_receipt_ref": result.effect_receipt_ref,
        "counters": dict(state.counters),
    }


def _with_receipt(
    result: Any,
    state: _CallState,
    tool: str,
    reason: str,
    outcome: str,
    meta: dict[str, Any],
    connector: str,
) -> Any:
    body = _receipt_body(state, tool, reason, outcome, meta, connector)
    existing = dict(getattr(result, "meta", None) or {})
    result.meta = {**existing, RECEIPT_META_KEY: body}
    return result
