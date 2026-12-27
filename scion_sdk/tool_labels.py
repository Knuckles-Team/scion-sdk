"""What a tool is known to do, and the labels that say it (SCION-CONNECTOR-CONTROL-R045.8.1).

A tool whose effect nobody stated is served with the question of a destructive one. That
question is a precaution and no fact, so a reader must be able to tell the two apart: here
such a tool has no effect, and its label is ``not declared``.

A label is derived from the one declaration and never typed by hand. It is a help to find
and to filter, and it never gives a right (SCION-CONNECTOR-CONTROL-R974.1).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from scion_sdk.manifest.tool_schema import read_field

__all__ = [
    "CALLER_ANSWERS",
    "NOT_DECLARED",
    "NOT_STATED",
    "PAYING_NAME_WORDS",
    "UNSTATED_SENTENCE",
    "declares_destructive",
    "functions_behind",
    "needs_approval",
    "stated_effect",
    "tool_labels",
    "tools_behind",
]

NOT_DECLARED = "not declared"
#: The entry of ``EFFECTS`` for a tool that somebody still has to judge. It is no effect.
NOT_STATED = "not stated"
#: What a person reads in the question about such a tool.
UNSTATED_SENTENCE = "The connector does not say what this does."
#: The arguments by which a caller would confirm its own call (SCION-CONNECTOR-CONTROL-R994).
CALLER_ANSWERS = frozenset({"confirm", "confirmed", "explicit_confirm", "confirmation"})
#: The mark of ``destructive_operation`` on a function.
DECLARED_DESTRUCTIVE = "__scion_destructive__"
#: Words of a tool name that say that it destroys something.
DESTRUCTIVE_NAME_WORDS = frozenset(
    {
        "cancel",
        "deactivate",
        "delete",
        "destroy",
        "drop",
        "disable",
        "erase",
        "exec",
        "invite",
        "kill",
        "publish",
        "prune",
        "purge",
        "remove",
        "restart",
        "restore",
        "revoke",
        "rollback",
        "send",
        "sign",
        "terminate",
        "truncate",
        "unassign",
        "uninstall",
        "wipe",
    }
)
#: Words of a tool name that say that it pays.
PAYING_NAME_WORDS = frozenset(
    {
        "buy",
        "charge",
        "checkout",
        "donate",
        "escrow",
        "invoice",
        "offer",
        "order",
        "orders",
        "pay",
        "payment",
        "payments",
        "payout",
        "payouts",
        "purchase",
        "refund",
        "refunds",
        "sell",
        "subscription",
        "swap",
        "trade",
        "trades",
        "wallet",
        "withdraw",
        "withdrawal",
        "x402",
    }
)
_CONSEQUENCES = "scion/consequences"
_SENSITIVE = "scion/sensitive"
#: A proxied tool gets the hints of a destructive one until its connector says more.
_UPSTREAM = "scion/upstream"
_LABEL_OF = {"read": "reads", "write": "writes", "destructive": "destructive"}


def _meta(tool: Any) -> Mapping[str, Any]:
    meta = read_field(tool, "_meta", "meta", attr_names=("meta", "_meta"))
    return meta if isinstance(meta, Mapping) else {}


def stated_effect(tool: Any) -> str | None:
    """``read``, ``write`` or ``destructive``; ``None`` when nobody stated the effect.

    The stricter statement wins: a tool is no read when one of its hints says that it
    destroys. A bare hint on a tool that is named for destroying something settles nothing.
    """
    meta = _meta(tool)
    if meta.get("effect_unresolved") is True:
        return None
    hints = read_field(tool, "annotations")
    destroys = read_field(hints, "destructiveHint", attr_names=("destructive_hint",))
    if meta.get("effect") in _LABEL_OF:
        # The hints of a proxied tool state nothing, so there the declaration stands.
        stricter = destroys is True and _UPSTREAM not in meta
        return "destructive" if stricter else str(meta["effect"])
    if _UPSTREAM in meta or ("effect" in meta and meta["effect"] is None):
        return None
    reads = read_field(hints, "readOnlyHint", attr_names=("read_only_hint",))
    if destroys is True:
        return "destructive"
    if _named_for_more(tool):
        return None
    # A hint is no statement of a write: that needs its reason (R960.15).
    return "read" if reads is True else None


def _named_for_more(tool: Any) -> bool:
    words = str(read_field(tool, "name") or "").casefold().split("_")
    return bool(DESTRUCTIVE_NAME_WORDS.intersection(words))


def declares_destructive(tool: Any) -> bool:
    """Whether the function behind ``tool`` declares itself destructive."""
    return any(
        getattr(function, DECLARED_DESTRUCTIVE, False) is True
        for function in functions_behind(tool)
    )


def functions_behind(tool: Any) -> Iterator[Any]:
    """The functions that a call of ``tool`` can run.

    The tool of a mounted server hides its function, and a renamed tool stands before
    another one, so both are looked through.
    """
    for each in tools_behind(tool):
        if (function := getattr(each, "fn", None)) is not None:
            yield function


def tools_behind(tool: Any) -> Iterator[Any]:
    """``tool`` and each tool that a call of it goes through."""
    yield tool
    if (before := getattr(tool, "parent_tool", None)) is not None:
        yield from tools_behind(before)
    server = getattr(tool, "_server", None)
    name = getattr(tool, "_original_name", None)
    if server is not None and name:
        yield from _tools_in(server, str(name), 0)


def _tools_in(server: Any, name: str, depth: int) -> Iterator[Any]:
    """The same of a mounted server; each mount can put a word before the name."""
    for provider in getattr(server, "providers", ()):
        while (inner := getattr(provider, "_inner", None)) is not None:
            provider = inner
        for held in (getattr(provider, "_components", None) or {}).values():
            own = str(getattr(held, "name", ""))
            if own and (name == own or name.endswith(f"_{own}")):
                yield from tools_behind(held)
        below = getattr(provider, "server", None)
        if below is not None and depth < 8:
            yield from _tools_in(below, name, depth + 1)


def needs_approval(tool: Any) -> bool:
    """Whether a call of ``tool`` waits for an approval.

    A destructive one does, and one about which nothing is stated at all: a missing hint
    means destructive in MCP, and silence is never a permission. A bare hint settles
    neither a write nor a tool that is named for destroying something: the connector
    states the effect.
    """
    if declares_destructive(tool):
        # The function was registered by hand, without the hint it declares.
        return True
    hints = read_field(tool, "annotations")
    destroys = read_field(hints, "destructiveHint", attr_names=("destructive_hint",))
    reads = read_field(hints, "readOnlyHint", attr_names=("read_only_hint",))
    stated = _meta(tool).get("effect") in ("read", "write")
    if destroys is True:
        return True
    if reads is True:
        return not stated and _named_for_more(tool)
    return not stated


def tool_labels(tool: Any) -> frozenset[str]:
    """The label of the effect, and one for each consequence and each sensitive content."""
    effect = stated_effect(tool)
    named = _meta(tool).get(_CONSEQUENCES)
    labels = {str(each) for each in named} if isinstance(named, list | tuple) else set()
    holds = _meta(tool).get(_SENSITIVE)
    if isinstance(holds, list | tuple):
        labels |= {f"sensitive-{each}" for each in holds}
    labels.add(NOT_DECLARED if effect is None else _LABEL_OF[effect])
    return frozenset(labels)
