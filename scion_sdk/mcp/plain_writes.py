"""Which write may run without a question (SCION-CONNECTOR-CONTROL-R960.15).

A plain write adds or changes something, and the earlier state can be had again through the
same system or loses nothing. To overwrite without a history, to send something to people
outside, to give access, to end or stop what runs and to move money are no plain writes.

The HTTP method alone does not settle it, so a person does: ``EFFECTS`` of the connector's
``connector_contracts`` states ``write`` and ``PLAIN_WRITES`` says in half a sentence why
nothing is lost. Without both the effect is not stated, and the call asks. A statement does
not count for an operation whose words, path or arguments show that it can do more. This is
the one rule for the method tools, the generated runtime and the tools of an upstream; no
setting, argument, hint or command states a write.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from typing import Any, Final

from scion_sdk.mcp._method_introspect import VERB_PARAMETERS
from scion_sdk.mcp.declared_effects import _declared_table
from scion_sdk.tool_labels import DESTRUCTIVE_NAME_WORDS

__all__ = [
    "WRITE_CODES",
    "WRITE_DOUBTED",
    "WRITE_NEEDS_REASON",
    "WRITE_NOT_STATED",
    "closed",
    "plain_writes",
    "settled_write",
    "undeclared",
    "write_doubt",
]

#: Nobody states whether the operation only writes.
WRITE_NOT_STATED: Final = "EFFECT_WRITE_NOT_STATED"
#: ``EFFECTS`` says ``write`` and ``PLAIN_WRITES`` does not say why nothing is lost.
WRITE_NEEDS_REASON: Final = "EFFECT_WRITE_NEEDS_REASON"
#: The operation is stated as a write and shows that it can do more.
WRITE_DOUBTED: Final = "EFFECT_WRITE_DOUBTED"
#: The statements of a write that a person has to settle before a release.
WRITE_CODES = frozenset({WRITE_NEEDS_REASON, WRITE_DOUBTED})

#: Words that speak of more than a write; a longer word that begins with one counts too.
_MORE = DESTRUCTIVE_NAME_WORDS | {
    "approve",
    "archive",
    "assign",
    "batch",
    "block",
    "broadcast",
    "bulk",
    "clear",
    "close",
    "command",
    "deploy",
    "email",
    "empty",
    "execute",
    "finish",
    "forward",
    "grant",
    "graphql",
    "leave",
    "lock",
    "mail",
    "merge",
    "move",
    "mutation",
    "notify",
    "override",
    "overwrite",
    "pay",
    "permission",
    "query",
    "quit",
    "reject",
    "release",
    "replace",
    "reset",
    "rotate",
    "rpc",
    "run",
    "share",
    "sms",
    "sql",
    "stop",
    "submit",
    "suspend",
    "transfer",
    "trigger",
    "unpublish",
}
#: Arguments by which a caller ends, hides or chooses something.
_CHOOSING = VERB_PARAMETERS | {
    "action",
    "actions",
    "active",
    "archived",
    "closed",
    "data",
    "deleted",
    "disabled",
    "enabled",
    "force",
    "header",
    "headers",
    "json",
    "lifecycle",
    "op",
    "operation",
    "operations",
    "overwrite",
    "payload",
    "raw",
    "script",
    "stage",
    "state",
    "statement",
    "status",
}
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")


def plain_writes(package: str) -> dict[str, str]:
    """The ``PLAIN_WRITES`` table: tool name to why its write loses nothing."""
    table = _declared_table(package, "PLAIN_WRITES")
    for tool, why in table.items():
        if not isinstance(why, str) or len(why.split()) < 3:
            raise ValueError(
                f"PLAIN_WRITES says in half a sentence why nothing is lost: {tool!r}"
            )
    return table


def _speaks_of_more(text: str) -> str:
    for word in map(str.lower, _WORD.findall(text)):
        for more in _MORE:
            if word in (more, f"{more}s") or (len(more) > 3 and word.startswith(more)):
                return word
    return ""


def _open_arguments(
    schema: Any, defs: Mapping[str, Any], at: str, above: frozenset[str]
) -> Iterator[str]:
    """Each argument by which the caller can ask for more than the tool says."""
    if not isinstance(schema, Mapping):
        yield f"{at} takes any value"
        return
    if reference := schema.get("$ref"):
        name = str(reference).rpartition("/")[2]
        if name not in above:
            yield from _open_arguments(defs.get(name), defs, at, above | {name})
        return
    forms = [
        form for key in ("anyOf", "oneOf", "allOf") for form in schema.get(key, ())
    ]
    for form in forms:
        yield from _open_arguments(form, defs, at, above)
    if forms:
        return
    kind = schema.get("type")
    if kind == "array":
        yield from _open_arguments(schema.get("items"), defs, at, above)
    elif kind == "object" or "properties" in schema:
        fields = schema.get("properties") or {}
        extra = schema.get("additionalProperties", bool(at) or None)
        if (not fields and at) or extra:
            yield f"{at or 'the call'} takes any field"
        for name, field in fields.items():
            where = f"{at}.{name}" if at else str(name)
            words = {str(name).casefold(), *map(str.lower, _WORD.findall(str(name)))}
            if words & _CHOOSING or _speaks_of_more(str(name)):
                yield where
            yield from _open_arguments(field, defs, where, above)
    elif kind is None and "enum" not in schema and "const" not in schema:
        yield f"{at} takes any value"


def closed(schema: Any) -> Any:
    """``schema`` where each object that lists its fields takes no other field.

    It fits only a tool that refuses or drops such a field (:func:`undeclared`).
    """
    if isinstance(schema, list):
        return [closed(each) for each in schema]
    if not isinstance(schema, Mapping):
        return schema
    found = {key: closed(value) for key, value in schema.items()}
    if isinstance(schema.get("properties"), Mapping):
        found.setdefault("additionalProperties", False)
    return found


def undeclared(schema: Any, value: Any, defs: Mapping[str, Any] | None = None) -> str:
    """The first field of ``value`` that ``schema`` does not list; empty without one."""
    if not isinstance(schema, Mapping):
        return ""
    if defs is None:
        defs = {**schema.get("$defs", {}), **schema.get("definitions", {})}
    if reference := schema.get("$ref"):
        return undeclared(defs.get(str(reference).rpartition("/")[2]), value, defs)
    forms = [
        form for key in ("anyOf", "oneOf", "allOf") for form in schema.get(key, ())
    ]
    if forms:
        # A form of a simple type says nothing about an object or a list.
        simple = ("boolean", "integer", "null", "number", "string")
        found = [
            undeclared(form, value, defs)
            for form in forms
            if not isinstance(value, list | Mapping) or form.get("type") not in simple
        ]
        return "" if "" in found else next(iter(found), "")
    if isinstance(value, list):
        inner = (undeclared(schema.get("items"), each, defs) for each in value)
        return next(filter(None, inner), "")
    fields = schema.get("properties")
    if not isinstance(value, Mapping) or not isinstance(fields, Mapping):
        return ""
    for name, held in value.items():
        if name not in fields:
            return str(name)
        if below := undeclared(fields[name], held, defs):
            return f"{name}.{below}"
    return ""


def write_doubt(words: Iterable[str], schema: Mapping[str, Any] | None) -> str:
    """Why an operation can do more than write; empty when nothing shows it.

    ``words`` are its name, its address and the first sentence about it; ``schema`` is
    the input schema that its caller sees.
    """
    for text in words:
        if found := _speaks_of_more(text):
            return f"speaks of {found!r}"
    if schema is None:
        return "its arguments are not typed"
    defs = {**schema.get("$defs", {}), **schema.get("definitions", {})}
    first = next(_open_arguments(schema, defs, "", frozenset()), "")
    return f"argument {first}" if first else ""


def settled_write(
    verb: str | None,
    *,
    stated: str | None,
    why: str | None,
    words: Iterable[str],
    schema: Mapping[str, Any] | None,
    consequences: Collection[str] | None = None,
) -> tuple[str | None, str, str]:
    """The effect of an operation that is no read, the code when it is open, and why.

    ``destructive`` for a DELETE, a statement of it or a named consequence; ``write`` for
    a reasoned statement that nothing speaks against; else no effect, and the call asks.
    """
    if verb == "DELETE" or stated == "destructive":
        return "destructive", "", ""
    if stated != "write":
        if consequences:
            return "destructive", "", ""
        return None, WRITE_NOT_STATED, ""
    if consequences:
        return None, WRITE_DOUBTED, "names " + ", ".join(sorted(consequences))
    if not why:
        return None, WRITE_NEEDS_REASON, ""
    if doubt := write_doubt(words, schema):
        return None, WRITE_DOUBTED, doubt
    return "write", "", ""
