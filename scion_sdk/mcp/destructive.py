"""The one destructive-operation declaration and guard for every connector.

A connector never invents its own flag. It declares which operations are
destructive, once, and the SDK does the rest:

* the declaration becomes the MCP ``destructiveHint`` annotation, so the door
  that serves the connector (the gateway) classifies the call and asks a human
  to approve it;
* the SDK refuses the call unless the live caller confirmed it. That is an MCP
  confirmation answered by the gateway from an approved plan, the standard
  per-call ``confirm`` argument for clients that cannot be asked, or the one
  operator setting :data:`ALLOW_DESTRUCTIVE_SETTING` for unattended use.

A client method served as one tool declares itself with
:func:`destructive_operation`. A hand-written action-routed tool declares its destructive actions with
:func:`destructive_actions`. Operations the SDK derives from a client class are
classified by :func:`scion_sdk.mcp.action_dispatch.is_destructive_action` and
need no declaration.

A ``dry_run`` argument waives nothing by itself: a method may take it and ignore
it. The same two declarations say which operations honour it
(``honours_dry_run``), and only those preview without approval or confirmation.
A tool proxied from another server cannot carry the declaration.
"""

from __future__ import annotations

import dis
import functools
import inspect
from collections.abc import Callable, Collection, Mapping
from typing import Any

from mcp.types import InputRequiredResult

from scion_sdk.config import setting
from scion_sdk.mcp.confirmation import confirmation_refusal, ctx_confirm_destructive

__all__ = [
    "ALLOW_DESTRUCTIVE_SETTING",
    "CONFIRM_PARAMETER",
    "declared_destructive_actions",
    "destructive_actions",
    "destructive_operation",
    "guard_destructive",
    "honoured_previews",
    "is_declared_destructive",
    "is_declared_preview",
    "is_dry_run",
    "operator_allows_destructive",
]

#: The argument names that ask for a preview.
PREVIEW_PARAMETERS = ("dry_run", "dryRun")
#: The one operator setting. Unset or false means a destructive call needs a
#: live confirmation; true lets unattended operation proceed.
ALLOW_DESTRUCTIVE_SETTING = "SCION_ALLOW_DESTRUCTIVE"
#: The one per-call argument, for clients that cannot be asked to confirm.
CONFIRM_PARAMETER = "confirm"
_DECLARATION = "__scion_destructive_actions__"
_OPERATION_DECLARATION = "__scion_destructive__"
#: ``True`` on a function that honours a dry run, or the honouring actions of a
#: routed one.
_HONOURS = "__scion_honours_dry_run__"


def is_dry_run(arguments: Mapping[str, Any] | None) -> bool:
    """True only when the call explicitly asks for a dry-run preview.

    The argument must be the boolean ``True`` under ``dry_run`` or ``dryRun``;
    a string, a number or an absent argument is a real execution. Asking is not
    enough to skip a gate: see :func:`is_declared_preview`.
    """
    if not arguments:
        return False
    return arguments.get("dry_run") is True or arguments.get("dryRun") is True


def honoured_previews(
    fn: Callable[..., Any], parameters: Collection[str], action: Any = None
) -> frozenset[str]:
    """The preview arguments ``fn`` declares it honours, among its ``parameters``.

    Empty unless ``fn`` carries ``honours_dry_run`` (for a routed function, for
    this ``action``). A function that takes further arguments in ``params_json``
    honours none.
    """
    mark = getattr(fn, _HONOURS, False)
    honoured = action in mark if isinstance(mark, frozenset) else mark is True
    if not honoured or "params_json" in parameters:
        return frozenset()
    return frozenset(PREVIEW_PARAMETERS).intersection(parameters)


def is_declared_preview(
    arguments: Mapping[str, Any] | None, declared: Collection[str]
) -> bool:
    """True when the call is a dry run that the called operation honours.

    ``declared`` is :func:`honoured_previews`. Every preview argument of the call
    must be in it and be the boolean ``True``; only such a call changes nothing,
    so only it needs no owner approval and no destructive confirmation
    (SCION-CONNECTOR-CONTROL-R935).
    """
    if arguments is None or not is_dry_run(arguments):
        return False
    return all(
        arguments[name] is True and name in declared
        for name in PREVIEW_PARAMETERS
        if name in arguments
    )


def operator_allows_destructive() -> bool:
    """True when the operator allowed unattended destructive operation."""
    return bool(setting(ALLOW_DESTRUCTIVE_SETTING, False))


def declared_destructive_actions(fn: Callable[..., Any]) -> frozenset[str]:
    """Actions a tool function declared destructive (empty when none)."""
    return frozenset(getattr(fn, _DECLARATION, ()))


async def guard_destructive(
    ctx: Any,
    operation: str,
    arguments: Mapping[str, Any] | None = None,
    *,
    confirm: bool = False,
) -> Any | None:
    """``None`` when the call may proceed, else the result to return instead."""
    if operator_allows_destructive():
        return None
    confirmation = await ctx_confirm_destructive(
        ctx, operation, confirmation_arguments=arguments, explicit_confirm=confirm
    )
    if isinstance(confirmation, InputRequiredResult):
        return confirmation
    if confirmation is not True:
        return confirmation_refusal(ctx, operation, parameter=CONFIRM_PARAMETER)
    return None


def _reads(code: Any, name: str) -> bool:
    for instruction in dis.get_instructions(code):
        value = instruction.argval
        names = value if isinstance(value, tuple) else (value,)
        if instruction.opname.startswith("LOAD") and name in names:
            return True
    return any(
        _reads(nested, name) for nested in code.co_consts if inspect.iscode(nested)
    )


def _require_dry_run_use(fn: Callable[..., Any]) -> None:
    """Refuse a declaration on a function that cannot be honouring it."""
    target = inspect.unwrap(fn)
    parameters = inspect.signature(target).parameters
    if not any(
        name in parameters and _reads(target.__code__, name)
        for name in PREVIEW_PARAMETERS
    ):
        raise ValueError(
            f"{target.__qualname__}: honours_dry_run needs a dry_run or dryRun "
            "parameter that the body uses"
        )


def _carry_honours(served: Callable[..., Any]) -> None:
    """Mark a function the SDK built to serve an operation that honours a dry run.

    The served function only forwards its arguments, so it cannot pass the
    declaration check itself; the caller reads the operation's own declaration.
    """
    setattr(served, _HONOURS, True)


def destructive_operation(
    method: Callable[..., Any] | None = None, *, honours_dry_run: bool = False
) -> Any:
    """Declare a client method destructive; its served tool then asks first.

    Use it for an operation whose name or HTTP verb the SDK would not
    classify (for example ``suspend_user`` or a POST that revokes access).
    ``honours_dry_run=True`` says that a call with ``dry_run=True`` changes
    nothing, so it runs without approval or confirmation. The method must have
    that parameter and use it.
    """

    def declare(target: Callable[..., Any]) -> Callable[..., Any]:
        setattr(target, _OPERATION_DECLARATION, True)
        if honours_dry_run:
            _require_dry_run_use(target)
            setattr(target, _HONOURS, True)
        return target

    return declare if method is None else declare(method)


def is_declared_destructive(method: Callable[..., Any]) -> bool:
    """True when ``method`` carries :func:`destructive_operation`."""
    return getattr(method, _OPERATION_DECLARATION, False) is True


def destructive_actions(
    *actions: str, honours_dry_run: Collection[str] = ()
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Declare the destructive actions of an action-routed tool function.

    The tool function takes ``action``, optional ``ctx`` (the MCP context) and
    optional ``confirm`` arguments. A call naming a declared action runs
    :func:`guard_destructive` first; every other call passes through.
    ``honours_dry_run`` names the declared actions for which ``dry_run=True``
    changes nothing; such a call passes through too.
    """
    declared = frozenset(actions)
    if not declared:
        raise ValueError("declare at least one destructive action")
    honouring = frozenset(honours_dry_run)
    if not honouring <= declared:
        raise ValueError("honours_dry_run names only declared destructive actions")

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        signature = inspect.signature(fn)
        if honouring:
            _require_dry_run_use(fn)

        @functools.wraps(fn)
        async def guarded(*args: Any, **kwargs: Any) -> Any:
            bound = signature.bind_partial(*args, **kwargs).arguments
            action = bound.get("action")
            previews = honoured_previews(guarded, signature.parameters, action)
            if action in declared and not is_declared_preview(bound, previews):
                refused = await guard_destructive(
                    bound.get("ctx"),
                    str(action),
                    {k: v for k, v in bound.items() if k not in {"ctx", "confirm"}},
                    confirm=bound.get(CONFIRM_PARAMETER) is True,
                )
                if refused is not None:
                    return refused
            result = fn(*args, **kwargs)
            return await result if inspect.isawaitable(result) else result

        setattr(guarded, _DECLARATION, declared | declared_destructive_actions(fn))
        setattr(guarded, _HONOURS, honouring)
        return guarded

    return decorate
