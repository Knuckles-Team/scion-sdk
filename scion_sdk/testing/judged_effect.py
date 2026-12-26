"""What a served tool does, as one judgement for each check (SCION-CONNECTOR-CONTROL-R960.17).

The server can settle a tool that the SDK built from a client method. Of a tool that was
written by hand it sees only the statement, and not what the function sends. A check that
has read the source gives the HTTP methods it found, and the rule of a plain write weighs
them. So a gate needs no list of words of its own.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any, NamedTuple

from scion_sdk.mcp.method_tools import EFFECT_NOT_STATED, OPERATION_TAG
from scion_sdk.mcp.plain_writes import plain_writes, settled_write
from scion_sdk.tool_labels import stated_effect
from scion_sdk.upstream_wire import UPSTREAM_META_KEY

__all__ = ["READ_SENDS_MORE", "READ_UNPROVEN", "JudgedEffect", "judged_effect"]

#: Only a hint of the tool says that it reads; the caller decides what that is worth.
READ_UNPROVEN = "READ_EFFECT_UNPROVEN"
#: The connector states a read, and its code sends a method that changes something.
READ_SENDS_MORE = "READ_SENDS_MORE"


class JudgedEffect(NamedTuple):
    """The effect of one tool; ``code`` and ``why`` say what is open or wrong."""

    effect: str | None
    code: str = ""
    why: str = ""


def judged_effect(
    tool: Any, *, package: str, sends: Collection[str] = ()
) -> JudgedEffect:
    """The effect of a served ``tool`` of the connector ``package``.

    ``sends`` are the HTTP methods that its code was seen to send. They count for a tool
    written by hand; the server has weighed every other one. A stated read that sends
    more keeps its effect and gets :data:`READ_SENDS_MORE`: its reason is for a person.
    """
    meta: Mapping[str, Any] = tool.meta or {}
    effect = stated_effect(tool)
    if effect is None:
        code = meta.get("effect_unresolved_reason") or EFFECT_NOT_STATED
        return JudgedEffect(None, str(code), str(meta.get("scion/effectDoubt") or ""))
    if effect != "destructive" and meta.get("effect") != effect:
        if effect == "read":
            return JudgedEffect(effect, READ_UNPROVEN)
        return JudgedEffect(None, EFFECT_NOT_STATED, "only a hint says that it writes")
    weighed = OPERATION_TAG in (tool.tags or ()) or UPSTREAM_META_KEY in meta
    more = sorted(set(sends) - {"GET", "HEAD", "OPTIONS"})
    if effect == "read" and more and not weighed:
        return JudgedEffect(effect, READ_SENDS_MORE, f"it sends {', '.join(more)}")
    if effect != "write" or weighed or not sends:
        return JudgedEffect(effect)
    return JudgedEffect(
        *settled_write(
            "DELETE" if "DELETE" in sends else None,
            stated="write",
            why=plain_writes(package).get(tool.name),
            words=[tool.name, (tool.description or "").partition(".")[0]],
            schema=tool.parameters,
            consequences=meta.get("scion/consequences"),
        )
    )
