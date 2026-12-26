"""Which write may run without a question (SCION-CONNECTOR-CONTROL-R960.15).

A plain write adds or changes something, and the earlier state can be had again through the
same system or loses nothing. To overwrite without a history, to send something to people
outside, to give access, to end or stop what runs and to move money are no plain writes.

The HTTP method alone does not settle it, so a person does: ``EFFECTS`` of the connector's
``connector_contracts`` states ``write`` and ``PLAIN_WRITES`` says in half a sentence why
nothing is lost. Without both the effect is not stated, and the call asks. A word, a path or
an argument that shows more than a write keeps the call asking, until the entry names it as
``considered``. What deletes, pays, sends, gives access or lets the caller choose the
operation asks whatever the entry says. This is
the one rule for the method tools, the generated runtime and the tools of an upstream; no
setting, argument, hint or command states a write.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Final

from scion_sdk.mcp._method_introspect import VERB_PARAMETERS
from scion_sdk.mcp.declared_effects import _declared_table
from scion_sdk.tool_labels import DESTRUCTIVE_NAME_WORDS, PAYING_NAME_WORDS

__all__ = [
    "WRITE_CODES",
    "WRITE_DOUBTED",
    "WRITE_NEEDS_REASON",
    "WRITE_NOT_STATED",
    "PlainWrite",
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
_MORE = (
    DESTRUCTIVE_NAME_WORDS
    | PAYING_NAME_WORDS
    | {
        "announce",
        "eval",
        "format",
        "impersonate",
        "message",
        "reboot",
        "shutdown",
        "trash",
        "tweet",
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
        "payment",
        "permission",
        "purchase",
        "query",
        "quit",
        "refund",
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
)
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
#: What no entry settles: to delete, to pay, to send, to give access, and an operation
#: that the caller chooses. A word counts in each form of its verb, so ``deleted`` does
#: and ``sender`` does not.
_ALWAYS_VERBS = frozenset(
    {
        "broadcast",
        "command",
        "delete",
        "deletion",
        "destroy",
        "drop",
        "erase",
        "exec",
        "execute",
        "grant",
        "graphql",
        "invite",
        "mutation",
        "notify",
        "override",
        "paid",
        "pay",
        "payment",
        "permission",
        "prune",
        "publish",
        "purchase",
        "purge",
        "refund",
        "removal",
        "remove",
        "revoke",
        "rpc",
        "send",
        "sent",
        "share",
        "sql",
        "truncate",
        "uninstall",
        "wipe",
    }
)


def _forms(verb: str) -> set[str]:
    stem = verb.removesuffix("e")
    doubled = verb + verb[-1]
    past = {f"{stem}ed", f"{doubled}ed", f"{verb.removesuffix('y')}ied"}
    return {verb, f"{verb}s", *past, f"{stem}ing", f"{doubled}ing"}


_ALWAYS = frozenset().union(*map(_forms, sorted(_ALWAYS_VERBS)))
#: Words that settle it only in the name or the address of a tool: a sentence about it
#: uses them for other things. They pay, give access, tell somebody, publish or end.
_ALWAYS_NAMED = (PAYING_NAME_WORDS - {"invoice", "offer", "order", "orders"}) | {
    "admin",
    "announce",
    "ban",
    "credential",
    "credentials",
    "eval",
    "impersonate",
    "kick",
    "member",
    "members",
    "message",
    "messages",
    "password",
    "poweroff",
    "public",
    "reboot",
    "reply",
    "role",
    "roles",
    "secret",
    "secrets",
    "shutdown",
    "sms",
    "token",
    "tokens",
    "trash",
    "tweet",
}
#: Words that need a reason only there: in a sentence, ``post`` is the HTTP method.
_MORE_NAMED = frozenset({"post", "posts"})
#: Two words that say it only together.
_ALWAYS_PAIRS = frozenset({("api", "key"), ("access", "key"), ("api", "keys")})
#: Arguments that give access or address other people, whatever the tool is called.
_GIVING = frozenset(
    {
        "admin",
        "is_admin",
        "isadmin",
        "permissions",
        "recipient",
        "recipients",
        "role",
        "roles",
        "scopes",
        "visibility",
    }
)
#: Arguments that need a reason only under exactly this name.
_NAMED_ALONE = frozenset({"amount", "code", "price", "to"})
#: Arguments that carry another operation than the one the tool names.
_CARRYING = VERB_PARAMETERS | {"header", "headers", "script", "statement"}
_MANY = frozenset({"batch", "bulk"})
_WORD = re.compile(r"[xX]402|[A-Z]+(?![a-z])|[A-Z]?[a-z]+")


@dataclass(frozen=True)
class PlainWrite:
    """What a person says about one plain write."""

    #: Why nothing is lost.
    why: str
    #: The words and arguments that speak against it and that the person has weighed.
    considered: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Doubt:
    """One sign that an operation can do more than write."""

    #: The word or the argument, as an entry names it; empty when it has no name.
    name: str
    text: str
    #: No entry settles it.
    always: bool = False


def _entry(tool: str, entry: Any) -> PlainWrite:
    given = entry if isinstance(entry, Mapping) else {"why": entry}
    why, considered = given.get("why"), given.get("considered", ())
    if not isinstance(why, str) or len(why.split()) < 3:
        raise ValueError(
            f"PLAIN_WRITES says in half a sentence why nothing is lost: {tool!r}"
        )
    if (
        given.keys() - {"why", "considered"}
        or not isinstance(considered, list | tuple | set | frozenset)
        or not all(isinstance(each, str) and each for each in considered)
    ):
        raise ValueError(
            "PLAIN_WRITES takes a reason, or 'why' and a list 'considered' of words "
            f"and arguments: {tool!r}"
        )
    return PlainWrite(why, frozenset(considered))


def plain_writes(package: str) -> dict[str, PlainWrite]:
    """The ``PLAIN_WRITES`` table: tool name to what a person says about its write.

    An entry is the reason, or ``{"why": reason, "considered": ["status"]}``.
    """
    table = _declared_table(package, "PLAIN_WRITES")
    return {tool: _entry(tool, entry) for tool, entry in table.items()}


def _spoken(text: str, *, named: bool) -> Iterator[tuple[str, str, bool]]:
    """Each word of ``text`` that speaks of more than a write.

    With the word it is of, and whether no entry settles it. ``named`` text is the name
    or the address of the tool, and no sentence about it.
    """
    words = [word.lower() for word in _WORD.findall(text)]
    if named:
        for pair in itertools.pairwise(words):
            if pair in _ALWAYS_PAIRS:
                yield " ".join(pair), "", True
    for word in words:
        if word in _ALWAYS or (named and word in _ALWAYS_NAMED):
            yield word, word, True
            continue
        if named and word in _MORE_NAMED:
            yield word, word, False
            continue
        for more in sorted(_MORE):
            if word in (more, f"{more}s") or (len(more) > 3 and word.startswith(more)):
                yield word, more, False
                break


def _open_arguments(
    schema: Any, defs: Mapping[str, Any], at: str, above: frozenset[str]
) -> Iterator[_Doubt]:
    """Each argument by which the caller can ask for more than the tool says."""
    if not isinstance(schema, Mapping):
        yield _Doubt(at, f"argument {at} takes any value", not at)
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
    for value in [*(schema.get("enum") or ()), schema.get("const")]:
        # A value that the caller can choose says what the argument does.
        for word in map(str.lower, _WORD.findall(str(value or ""))):
            if at and word in _ALWAYS:
                yield _Doubt(at, f"argument {at} offers {value!r}", True)
    kind = schema.get("type")
    if kind == "array":
        yield from _open_arguments(schema.get("items"), defs, at, above)
    elif kind == "object" or "properties" in schema:
        fields = schema.get("properties") or {}
        extra = schema.get("additionalProperties", bool(at) or None)
        if (not fields and at) or extra:
            yield _Doubt(at, f"argument {at or 'list'} takes any field", not at)
        for name, field in fields.items():
            where = f"{at}.{name}" if at else str(name)
            words = {str(name).casefold(), *map(str.lower, _WORD.findall(str(name)))}
            always = bool(words & (_CARRYING | _ALWAYS | _GIVING))
            alone = str(name).casefold() in _NAMED_ALONE
            if (
                always
                or alone
                or words & _CHOOSING
                or any(_spoken(str(name), named=False))
            ):
                yield _Doubt(where, f"argument {where}", always)
            yield from _open_arguments(field, defs, where, above)
    elif kind is None and "enum" not in schema and "const" not in schema:
        yield _Doubt(at, f"argument {at} takes any value", not at)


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


def _doubts(words: Iterable[str], schema: Mapping[str, Any] | None) -> Iterator[_Doubt]:
    many = False
    for text in words:
        # A sentence has a space; a name and an address have none.
        named = " " not in text.strip()
        for word, more, always in _spoken(text, named=named):
            many = many or more in _MANY
            yield _Doubt(word, f"speaks of {word!r}", always)
    if schema is None:
        yield _Doubt("", "its arguments are not typed", True)
        return
    defs = {**schema.get("$defs", {}), **schema.get("definitions", {})}
    for each in _open_arguments(schema, defs, "", frozenset()):
        # Many records at once in a form that nobody listed: no entry can weigh that.
        everything = many and " takes any " in each.text
        yield _Doubt(each.name, each.text, each.always or everything)


def write_doubt(
    words: Iterable[str],
    schema: Mapping[str, Any] | None,
    considered: Collection[str] = (),
) -> str:
    """Why an operation can do more than write; empty when nothing shows it.

    ``words`` are its name, its address and the first sentence about it; ``schema`` is
    the input schema that its caller sees. ``considered`` names the words and arguments
    that a person has weighed. What always asks comes first and says so.
    """
    open_doubts = [
        each
        for each in _doubts(words, schema)
        if each.always or each.name not in considered
    ]
    for each in open_doubts:
        if each.always:
            return f"{each.text}, which always asks"
    return open_doubts[0].text if open_doubts else ""


def weighable_doubts(
    words: Iterable[str], schema: Mapping[str, Any] | None
) -> list[str]:
    """The words and arguments that an entry can answer, without what always asks."""
    return sorted({each.name for each in _doubts(words, schema) if not each.always})


def settled_write(
    verb: str | None,
    *,
    stated: str | None,
    why: PlainWrite | None,
    words: Iterable[str],
    schema: Mapping[str, Any] | None,
    consequences: Collection[str] | None = None,
) -> tuple[str | None, str, str]:
    """The effect of an operation that is no read, the code when it is open, and why.

    ``destructive`` for a DELETE, a statement of it or a named consequence; ``write`` for
    a reasoned statement that answers what speaks against it; else no effect, and the
    call asks.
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
    if doubt := write_doubt(words, schema, why.considered):
        return None, WRITE_DOUBTED, doubt
    return "write", "", ""
