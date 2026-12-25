"""The effect of a dispatch call is the effect of the operations inside it.

A generic dispatch tool (``execute``, ``command_run``, ``batch``) carries
operations the tool listing cannot show. Annotating the tool read-only or
destructive as a whole would either block every harmless edit or let a hidden
send, save-over, payment or script through. The rule instead is resolved at
call time, before anything runs:

* each inner operation is classified by the connector's own classifier;
* a batch takes the highest effect of its members;
* an inner operation the classifier cannot name, free code or a script counts
  as destructive, and so does an empty classification.

A destructive result goes through the one destructive guard, so the approval
path is the same as for a plain destructive tool.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from enum import IntEnum
from typing import Any, NamedTuple

from scion_sdk.mcp.declared_effects import CONSEQUENCE_VALUES
from scion_sdk.mcp.destructive import guard_destructive

__all__ = [
    "CallClass",
    "DispatchEffect",
    "dispatch_effect",
    "effect_by_call",
    "guard_dispatch",
    "judged_state",
    "table_classifier",
]


class DispatchEffect(IntEnum):
    """Ordered so that ``max`` is the batch rule."""

    READ = 0
    WRITE = 1
    DESTRUCTIVE = 2


_logger = logging.getLogger(__name__)

Classifier = Callable[[Any], DispatchEffect | None]


#: Tool meta that says the class of this tool depends on the call.
EFFECT_BY_CALL_META_KEY = "scion/effect_by_call"
_BY_CALL = "__scion_effect_by_call__"


class CallClass(NamedTuple):
    """The class of one call, and the consequences this call can have."""

    effect: DispatchEffect
    consequences: tuple[str, ...] = ()
    #: What the function saw and judged by; the tool reads it with
    #: :func:`judged_state` and refuses when it no longer holds.
    state: Any = None


#: How long an async class function may take; after it the call is destructive.
_JUDGE_SECONDS = 2.0
_judged: ContextVar[Any] = ContextVar("scion_judged_state", default=None)


def judged_state() -> Any:
    """The ``state`` the class of this call was judged by, or ``None``."""
    return _judged.get()


@contextmanager
def _judged_as(state: Any) -> Iterator[None]:
    token = _judged.set(state)
    try:
        yield
    finally:
        _judged.reset(token)


ByCall = Callable[[Mapping[str, Any]], Awaitable[CallClass | None] | CallClass | None]


def effect_by_call(classify: ByCall) -> Callable[[Any], Any]:
    """Declare that the class of one call of this tool follows from its arguments.

    The tool must itself be declared destructive and declare its consequences;
    ``classify`` can only lower the class of a call, to ``READ`` or ``WRITE``.
    It gets every argument of the call and runs before the tool does, so it must
    change nothing; it may be async, to ask the application, and then has two
    seconds. What it saw can change before the tool runs: where the
    application cannot check the condition in the action itself, return it as
    ``state`` and compare :func:`judged_state` directly before the effect.
    A consequence of this call, ``None``, any other answer or an
    exception leaves the call destructive. The serving gate uses it for a
    client's call and for an inner call alike.
    """

    def declare(target: Any) -> Any:
        setattr(target, _BY_CALL, classify)
        return target

    return declare


def _declared_by_call(fn: Any) -> ByCall | None:
    return getattr(fn, _BY_CALL, None)


async def _class_of_call(
    classify: ByCall, arguments: Mapping[str, Any] | None
) -> tuple[DispatchEffect, str, Any, bool]:
    """The class of this call, why, what it was judged by, and whether it moves money.

    A call whose class is unknown counts as one that does.
    """
    try:
        answer = classify(dict(arguments or {}))
        if inspect.isawaitable(answer):
            answer = await asyncio.wait_for(answer, _JUDGE_SECONDS)
        if not isinstance(answer, CallClass) or not isinstance(
            answer.effect, DispatchEffect
        ):
            return DispatchEffect.DESTRUCTIVE, "unknown", None, True
        consequences = tuple(answer.consequences)
        named = set(consequences)
        if len(named) != len(consequences) or not named <= CONSEQUENCE_VALUES:
            return DispatchEffect.DESTRUCTIVE, "unknown", answer.state, True
    except Exception as error:
        # The kind only: the text can hold an argument of the call.
        _logger.warning(
            "effect_by_call failed (%s); the call is destructive", type(error).__name__
        )
        return DispatchEffect.DESTRUCTIVE, "error", None, True
    if consequences:
        moves_money = "money" in named
        return DispatchEffect.DESTRUCTIVE, "consequence", answer.state, moves_money
    return answer.effect, "declared", answer.state, False


def table_classifier(
    table: Mapping[str, DispatchEffect], *, name_of: Callable[[Any], str] | None = None
) -> Classifier:
    """A classifier from a name table; a name not in the table is unknown."""

    def classify(call: Any) -> DispatchEffect | None:
        name = name_of(call) if name_of else call
        return table.get(name) if isinstance(name, str) else None

    return classify


def dispatch_effect(calls: Iterable[Any], classify: Classifier) -> DispatchEffect:
    """The highest effect among ``calls``; unknown or no call is destructive."""
    effect: DispatchEffect | None = None
    for call in calls:
        inner = classify(call)
        inner = DispatchEffect.DESTRUCTIVE if inner is None else DispatchEffect(inner)
        effect = inner if effect is None else max(effect, inner)
        if effect is DispatchEffect.DESTRUCTIVE:
            break
    return DispatchEffect.DESTRUCTIVE if effect is None else effect


async def guard_dispatch(
    ctx: Any,
    operation: str,
    calls: Iterable[Any],
    classify: Classifier,
    arguments: Mapping[str, Any] | None = None,
    *,
    confirm: bool = False,
) -> Any | None:
    """``None`` when the dispatch may run, else the result to return instead.

    Reads and working-copy writes proceed; a destructive effect waits for the
    live confirmation, resolved before any inner operation runs.
    """
    if dispatch_effect(calls, classify) is not DispatchEffect.DESTRUCTIVE:
        return None
    return await guard_destructive(ctx, operation, arguments, confirm=confirm)
