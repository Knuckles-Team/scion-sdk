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

from collections.abc import Callable, Iterable, Mapping
from enum import IntEnum
from typing import Any

from scion_sdk.mcp.destructive import guard_destructive

__all__ = [
    "DispatchEffect",
    "dispatch_effect",
    "guard_dispatch",
    "table_classifier",
]


class DispatchEffect(IntEnum):
    """Ordered so that ``max`` is the batch rule."""

    READ = 0
    WRITE = 1
    DESTRUCTIVE = 2


Classifier = Callable[[Any], DispatchEffect | None]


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
