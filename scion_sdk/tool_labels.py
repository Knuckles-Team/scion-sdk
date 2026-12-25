"""What a tool is known to do, and the labels that say it (SCION-CONNECTOR-CONTROL-R045.8.1).

A tool whose effect nobody stated is served with the question of a destructive one. That
question is a precaution and no fact, so a reader must be able to tell the two apart: here
such a tool has no effect, and its label is ``not declared``.

A label is derived from the one declaration and never typed by hand. It is a help to find
and to filter, and it never gives a right (SCION-CONNECTOR-CONTROL-R974.1).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from scion_sdk.manifest.tool_schema import read_field

__all__ = ["NOT_DECLARED", "needs_approval", "stated_effect", "tool_labels"]

NOT_DECLARED = "not declared"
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
    destroys. A bare read hint on a tool that is named for destroying something settles
    nothing.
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
    if reads is True:
        words = str(read_field(tool, "name") or "").casefold().split("_")
        return None if DESTRUCTIVE_NAME_WORDS.intersection(words) else "read"
    return "write" if destroys is False else None


def needs_approval(tool: Any) -> bool:
    """Whether a call of ``tool`` waits for an approval.

    A destructive one does, and one about which nothing is stated at all: a missing hint
    means destructive in MCP, and silence is never a permission.
    """
    if getattr(getattr(tool, "fn", None), DECLARED_DESTRUCTIVE, False) is True:
        # The function was registered by hand, without the hint it declares.
        return True
    hints = read_field(tool, "annotations")
    destroys = read_field(hints, "destructiveHint", attr_names=("destructive_hint",))
    reads = read_field(hints, "readOnlyHint", attr_names=("read_only_hint",))
    if destroys is not None or reads is True:
        return destroys is True
    return _meta(tool).get("effect") not in ("read", "write")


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
