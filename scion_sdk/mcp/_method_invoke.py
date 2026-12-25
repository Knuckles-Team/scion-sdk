"""Tool bodies and result coercion for :mod:`scion_sdk.mcp.method_tools`."""

from __future__ import annotations

import inspect
import logging
import typing
from collections.abc import Callable, Collection
from typing import Annotated, Any

from fastmcp import Context
from mcp.types import InputRequiredResult
from pydantic import Field
from pydantic_core import to_jsonable_python

from scion_sdk.entitlements import require_entitled
from scion_sdk.exceptions import ApiError, AuthError, RefusalError
from scion_sdk.mcp._method_introspect import VERB_PARAMETERS
from scion_sdk.mcp._method_params import _ParamShape
from scion_sdk.mcp.action_dispatch import parse_json_object
from scion_sdk.mcp.approval import gate_admitted
from scion_sdk.mcp.concurrency import invoke_client_method
from scion_sdk.mcp.confirmation import _is_judged_below
from scion_sdk.mcp.context import confirmation_refusal, ctx_confirm_destructive
from scion_sdk.mcp.destructive import (
    _carry_honours,
    honoured_previews,
    is_declared_preview,
)
from scion_sdk.mcp.dispatch_effect import _declared_by_call, effect_by_call
from scion_sdk.mcp.dispatch_lookup import _carry_typed_names

#: Explicit-confirmation argument of every destructive operation tool, for
#: clients that cannot elicit (SCION-CONNECTOR-CONTROL-R026.1).
_CONFIRM_PARAMETER = "confirm"
_CONFIRM_DESCRIPTION = (
    "Explicitly confirm this destructive operation. Needed only when the client "
    "cannot answer a confirmation prompt."
)

#: Named-instance argument advertised on every operation tool of a
#: connector that opts in (SCION-CENTRALIZED-CAPABILITIES-R050).
_INSTANCE_PARAMETER = "instance"
_INSTANCE_FALLBACK_PARAMETER = "upstream_instance"
_INSTANCE_DESCRIPTION = (
    "Name of the upstream instance to call; the connector's default "
    "instance when omitted."
)

#: Owner-approval argument of every owner-approved operation tool
#: (SCION-SCM-R003.3).


def _fallback(value: Any) -> Any:
    status = getattr(value, "status_code", None)
    if isinstance(status, int):
        return {"status_code": status}
    return str(value)


def _approval_refusal(
    method_name: str, code: str = "approval_required"
) -> dict[str, Any]:
    """Refusal for an owner-approved call that the serving gate did not admit.

    The flagged tool makes no client call (SCION-SCM-R003.3); the payload
    carries the typed code (``approval_required`` when none was given) so the
    caller can retry with an owner approval receipt bound to this call.
    """
    return {
        "cancelled": True,
        "operation": method_name,
        "code": code,
        "reason": (
            "owner approval required: the call needs an approval"
            if code == "approval_required"
            else f"the approval was refused: {code}"
        ),
    }


def jsonable_result(result: Any) -> Any:
    """Default result coercion: JSON-ready data for any client return value.

    Pydantic models dump to JSON data, bytes encode as base64, and an
    unserializable object (a raw HTTP response) becomes its status code or text.
    """
    return to_jsonable_python(result, fallback=_fallback, bytes_mode="base64")


_logger = logging.getLogger(__name__)

#: The answer of a call that ran when its result could not be shaped.
_UNSHAPED = {
    "status": "sent",
    "detail": (
        "the call was sent, but its answer could not be returned; "
        "check its effect before you repeat it"
    ),
}


def _fits(value: Any, returns: Any) -> Any:
    """``value`` in the container the tool's output schema declares."""
    origin = typing.get_origin(returns)
    if origin is dict and not isinstance(value, dict):
        return {} if value is None else {"result": value}
    if origin is list and not isinstance(value, list):
        return [] if value is None else [value]
    return value


def _served_returns(returns: Any, writes: bool) -> Any:
    """The answer type a tool states: one that may ask can also answer a refusal."""
    origin = typing.get_origin(returns)
    if not writes or origin not in (dict, list):
        return returns
    return dict[str, Any] if origin is dict else returns | dict[str, Any]


async def _answer(
    result: Any,
    coercer: Callable[[Any], Any],
    returns: Any,
    *,
    may_have_written: bool,
) -> Any:
    """The tool result of a call that ran (SCION-CONNECTOR-CONTROL-R967).

    After a possible write, a fault in shaping the answer is not an error: a
    caller would repeat the write. A declared refusal of the coercer stands.
    """
    try:
        value = coercer(result)
        if inspect.isawaitable(value):
            value = await value
        return _fits(value, returns)
    except (ApiError, AuthError, RefusalError):
        raise
    except Exception as error:
        if not may_have_written:
            raise
        # The kind only: the text can hold what the vendor echoed back.
        _logger.warning(
            "the answer of a sent call could not be shaped (%s)", type(error).__name__
        )
        return dict(_UNSHAPED)


async def _resolve_client(get_client: Any) -> Any:
    client = get_client()
    if inspect.isawaitable(client):
        return await client
    return client


def _context_name(params: list[inspect.Parameter]) -> str:
    taken = {p.name for p in params}
    return "ctx" if "ctx" not in taken else "mcp_ctx"


def _instance_name(params: list[inspect.Parameter]) -> str:
    taken = {p.name for p in params}
    if _INSTANCE_PARAMETER not in taken:
        return _INSTANCE_PARAMETER
    return _INSTANCE_FALLBACK_PARAMETER


async def _invoke(
    method_name: str,
    get_client: Any,
    *,
    kwargs: dict[str, Any],
    ctx: Any,
    destructive: bool,
    writes: bool,
    coercer: Callable[[Any], Any],
    confirm: bool = False,
    instance: str | None = None,
    instances: Any = None,
    approval_required: bool = False,
    previews: frozenset[str] = frozenset(),
    returns: Any = Any,
    judged_by_class: bool = False,
    declared: Collection[str] = (),
) -> Any:
    if not writes and any(
        name.casefold() in VERB_PARAMETERS for name in kwargs if name not in declared
    ):
        # Only an open argument list lets such a name through to a stated read.
        raise RefusalError(
            "INVALID_ARGUMENT", "a tool that only reads takes no HTTP method"
        )
    preview = is_declared_preview(kwargs, previews)
    if approval_required and not preview and not gate_admitted():
        # The serving gate redeems the approval for the served tool name; a
        # tool reached any other way has no approval to honour, so it refuses.
        return _approval_refusal(method_name, "approval_gate_required")
    # A tool whose class function judged this very call lower asks nothing.
    if destructive and not preview and not (judged_by_class and _is_judged_below()):
        confirmation = await ctx_confirm_destructive(
            ctx,
            method_name,
            confirmation_arguments=kwargs,
            explicit_confirm=confirm,
        )
        if isinstance(confirmation, InputRequiredResult):
            return confirmation
        if confirmation is not True:
            return confirmation_refusal(ctx, method_name)
    if instances is not None and instance is not None:
        # The caller's entitlement check applies per instance, before any
        # instance client is built (SCION-CENTRALIZED-CAPABILITIES-R050).
        require_entitled(instances.namespace, instance)
        client = instances.client_for(instance)
    else:
        client = await _resolve_client(get_client)
    method = getattr(client, method_name)
    result = await invoke_client_method(method, **kwargs)
    return await _answer(result, coercer, returns, may_have_written=writes)


def _typed_tool(
    method_name: str,
    get_client: Any,
    shape: _ParamShape,
    *,
    destructive: bool,
    writes: bool,
    coercer: Callable[[Any], Any],
    returns: Any = Any,
    instances: Any = None,
    approval_required: bool = False,
    method: Callable[..., Any] | None = None,
) -> Callable[..., Any]:
    """A tool whose signature mirrors the operation's typed parameters."""
    params = shape.params
    ctx_name = _context_name(params)
    inst_name = _instance_name(params) if instances is not None else None
    declared = {p.name for p in params}
    with_confirm = destructive and _CONFIRM_PARAMETER not in declared
    # Only the method's own declaration makes a dry run a preview; a method that
    # takes further arguments is never believed.
    previews = (
        frozenset()
        if shape.extra_json or method is None
        else honoured_previews(method, declared)
    )

    async def _tool(**arguments: Any) -> Any:
        ctx = arguments.pop(ctx_name, None)
        confirm = (
            bool(arguments.pop(_CONFIRM_PARAMETER, False)) if with_confirm else False
        )
        instance = arguments.pop(inst_name, None) if inst_name else None
        extra = parse_json_object(arguments.pop("params_json", None))
        repeated = sorted(typed_names & extra.keys())
        if repeated:
            # A typed argument has one source, the one its schema validated.
            raise RefusalError(
                "INVALID_ARGUMENT",
                f"params_json repeats a typed argument: {', '.join(repeated)}",
            )
        kwargs = {
            k: v
            for k, v in arguments.items()
            if k in declared and v is not None and v is not inspect.Parameter.empty
        }
        kwargs.update({k: v for k, v in extra.items() if v is not None})
        return await _invoke(
            method_name,
            get_client,
            kwargs=kwargs,
            ctx=ctx,
            destructive=destructive,
            writes=writes,
            coercer=coercer,
            confirm=confirm,
            instance=instance,
            instances=instances,
            approval_required=approval_required,
            previews=previews,
            returns=returns,
            judged_by_class=method is not None
            and _declared_by_call(method) is not None,
            declared=declared,
        )

    typed_names = declared | {"params_json"}
    if with_confirm:
        typed_names.add(_CONFIRM_PARAMETER)
    if inst_name:
        typed_names.add(inst_name)

    ordered = [p for p in params if p.default is inspect.Parameter.empty] + [
        p for p in params if p.default is not inspect.Parameter.empty
    ]
    if shape.extra_json:
        ordered.append(
            inspect.Parameter(
                "params_json",
                inspect.Parameter.KEYWORD_ONLY,
                default="{}",
                annotation=str,
            )
        )
    if with_confirm:
        ordered.append(
            inspect.Parameter(
                _CONFIRM_PARAMETER,
                inspect.Parameter.KEYWORD_ONLY,
                default=False,
                annotation=Annotated[bool, Field(description=_CONFIRM_DESCRIPTION)],
            )
        )
    if inst_name:
        ordered.append(
            inspect.Parameter(
                inst_name,
                inspect.Parameter.KEYWORD_ONLY,
                default=None,
                annotation=Annotated[
                    str | None, Field(description=_INSTANCE_DESCRIPTION)
                ],
            )
        )
    ordered.append(
        inspect.Parameter(
            ctx_name,
            inspect.Parameter.KEYWORD_ONLY,
            default=None,
            annotation=Context | None,
        )
    )
    if shape.extra_json:
        # The serving gate refuses a repeat before an approval is redeemed.
        _carry_typed_names(_tool, typed_names)
    if previews:
        # The serving gate reads the declaration from the served function.
        _carry_honours(_tool)
    if method is not None and (classify := _declared_by_call(method)) is not None:
        effect_by_call(classify)(_tool)
    # The conformance kit calls the connector's own method tools.
    _tool.__dict__["__scion_method__"] = method_name
    answers = _served_returns(returns, writes)
    _tool.__signature__ = inspect.Signature(  # type: ignore[attr-defined]
        ordered, return_annotation=answers
    )
    _tool.__annotations__ = {p.name: p.annotation for p in ordered} | {
        "return": answers
    }
    return _tool


def _untyped_tool(
    method_name: str,
    get_client: Any,
    *,
    destructive: bool,
    writes: bool,
    coercer: Callable[[Any], Any],
    instances: Any = None,
    approval_required: bool = False,
) -> Callable[..., Any]:
    """A ``params_json`` tool for an operation with no typed surface."""

    async def _tool(
        params_json: str = Field(
            default="{}", description="JSON object of arguments for this operation."
        ),
        confirm: bool = Field(default=False, description=_CONFIRM_DESCRIPTION),
        ctx: Context | None = None,
        instance: Annotated[
            str | None, Field(description=_INSTANCE_DESCRIPTION)
        ] = None,
    ) -> Any:
        kwargs = parse_json_object(params_json)
        kwargs = {k: v for k, v in kwargs.items() if v is not None}
        return await _invoke(
            method_name,
            get_client,
            kwargs=kwargs,
            ctx=ctx,
            destructive=destructive,
            writes=writes,
            coercer=coercer,
            confirm=destructive and confirm is True,
            instance=instance if instances is not None else None,
            instances=instances,
            approval_required=approval_required,
        )

    signature = inspect.signature(_tool)
    if not destructive:
        signature = signature.replace(
            parameters=[p for p in signature.parameters.values() if p.name != "confirm"]
        )
        _tool.__annotations__.pop("confirm", None)
    if instances is None:
        signature = signature.replace(
            parameters=[
                p
                for p in signature.parameters.values()
                if p.name != _INSTANCE_PARAMETER
            ]
        )
        _tool.__annotations__.pop(_INSTANCE_PARAMETER, None)
    _tool.__signature__ = signature  # type: ignore[attr-defined]
    return _tool
