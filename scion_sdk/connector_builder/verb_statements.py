"""State the HTTP method of each operation that states none, by one rule (SCION-CONNECTOR-CONTROL-R960.12).

``scion-connector verbs [repo]`` builds the connector's server without a network,
follows each client method (:mod:`.verb_trace`) and judges it:

- *reads*: it sends only GET or HEAD, and neither its name, the end of an address nor
  a value that it sends says an action;
- *changes*: it can send a write, or a GET names an action;
- *asks*: the trace cannot follow it, or a caller chooses the address.

``--write`` puts the method and the address into the docstring, where the server
reads it (SCION-CONNECTOR-CONTROL-R960.6). A GET that names an action is never
written: a person declares it, or it goes on asking.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import io
import re
import textwrap
import tokenize
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any, get_args, get_type_hints
from unittest.mock import patch

from pydantic import BaseModel

from scion_sdk.secret_names import KEY_HOLDERS, KEY_KINDS

from ._verb_sources import GRAPHQL_QUERY, WRITE_VERBS
from .verb_trace import NEXT_PAGE, Trace, followed_verbs, proposed_verb

__all__ = [
    "ACTION_WORDS",
    "Judgement",
    "contradictions",
    "described_action",
    "judge",
    "judged_operations",
    "named_action",
    "review_digest",
    "spoken_action",
    "unreviewed_reads",
    "write_statements",
]

READS, CHANGES, ASKS = "reads", "changes", "asks"
#: Words of an action in a name or an address. A GET that has one is looked at by a
#: person: some services start, delete or send with a GET.
ACTION_WORDS = frozenset(
    [
        "abort",
        "accept",
        "ack",
        "acknowledge",
        "activate",
        "add",
        "allocate",
        "analyze",
        "apply",
        "approve",
        "archive",
        "assign",
        "attach",
        "authenticate",
        "authorize",
        "backup",
        "ban",
        "block",
        "boot",
        "build",
        "bump",
        "call",
        "callback",
        "cancel",
        "change",
        "charge",
        "clean",
        "cleanup",
        "clear",
        "clone",
        "close",
        "commit",
        "compact",
        "confirm",
        "connect",
        "consume",
        "convert",
        "copy",
        "create",
        "cron",
        "deactivate",
        "decline",
        "delete",
        "deny",
        "deploy",
        "destroy",
        "detach",
        "disable",
        "disconnect",
        "dispatch",
        "download",
        "drain",
        "drop",
        "duplicate",
        "eject",
        "empty",
        "enable",
        "encrypt",
        "decrypt",
        "enqueue",
        "erase",
        "evict",
        "exec",
        "execute",
        "exit",
        "expire",
        "extract",
        "fire",
        "flush",
        "force",
        "forget",
        "format",
        "generate",
        "grab",
        "grant",
        "halt",
        "handle",
        "handshake",
        "heal",
        "impersonate",
        "import",
        "increment",
        "index",
        "ingest",
        "init",
        "initialize",
        "insert",
        "install",
        "invalidate",
        "invite",
        "invoke",
        "join",
        "kick",
        "kill",
        "launch",
        "leave",
        "load",
        "lock",
        "login",
        "logout",
        "mark",
        "merge",
        "migrate",
        "modify",
        "mount",
        "move",
        "mute",
        "mutate",
        "notify",
        "open",
        "optimize",
        "order",
        "pause",
        "pay",
        "perform",
        "persist",
        "ping",
        "play",
        "poll",
        "post",
        "power",
        "prepare",
        "print",
        "process",
        "promote",
        "provision",
        "prune",
        "publish",
        "pull",
        "purge",
        "push",
        "put",
        "queue",
        "reactivate",
        "read_all",
        "reboot",
        "rebuild",
        "recalculate",
        "recheck",
        "reconcile",
        "reconnect",
        "record",
        "recover",
        "redirect",
        "redeem",
        "redeploy",
        "refresh",
        "refund",
        "regenerate",
        "register",
        "reindex",
        "reject",
        "release",
        "reload",
        "remove",
        "rename",
        "renew",
        "reopen",
        "repair",
        "replace",
        "replay",
        "report",
        "request",
        "rescan",
        "resend",
        "reset",
        "resize",
        "resolve",
        "restart",
        "restore",
        "resume",
        "retry",
        "reveal",
        "revert",
        "revoke",
        "rollback",
        "rotate",
        "run",
        "save",
        "scan",
        "schedule",
        "seed",
        "send",
        "set",
        "shutdown",
        "sign",
        "signin",
        "signout",
        "signup",
        "skip",
        "snapshot",
        "spawn",
        "start",
        "step",
        "stop",
        "submit",
        "subscribe",
        "suspend",
        "swap",
        "switch",
        "sync",
        "synchronize",
        "terminate",
        "test",
        "toggle",
        "touch",
        "transfer",
        "transition",
        "trash",
        "trigger",
        "truncate",
        "tune",
        "turn",
        "unassign",
        "unban",
        "unblock",
        "uninstall",
        "unlink",
        "unlock",
        "unmount",
        "unmute",
        "unpause",
        "unpublish",
        "unregister",
        "unsubscribe",
        "update",
        "upgrade",
        "upload",
        "validate",
        "vacuum",
        "verify",
        "wake",
        "warm",
        "wipe",
        "withdraw",
        "write",
    ]
)
#: Action words that also name a thing: ``insight_transfer_category`` reads transfers. In
#: the middle of a name they are no action, and ``list_queue`` of ``/queue`` reads it.
_THINGS = frozenset(
    [
        "archive",
        "attach",
        "backup",
        "block",
        "build",
        "call",
        "callback",
        "change",
        "charge",
        "compact",
        "connect",
        "copy",
        "draft",
        "drop",
        "enable",
        "export",
        "extract",
        "format",
        "forward",
        "grant",
        "hold",
        "image",
        "increment",
        "index",
        "invite",
        "issue",
        "join",
        "launch",
        "lease",
        "leave",
        "load",
        "lock",
        "mark",
        "match",
        "merge",
        "mount",
        "move",
        "notify",
        "open",
        "order",
        "pause",
        "pay",
        "ping",
        "play",
        "poll",
        "post",
        "power",
        "print",
        "process",
        "publish",
        "put",
        "queue",
        "record",
        "redirect",
        "release",
        "report",
        "request",
        "resolve",
        "review",
        "schedule",
        "seed",
        "sign",
        "snapshot",
        "step",
        "stream",
        "subscribe",
        "tag",
        "transfer",
        "transition",
        "turn",
        "update",
        "upgrade",
        "watch",
        "write",
    ]
)
#: The same for these, unless one of them alone ends the address: ``list_runs`` of
#: ``/runs/{id}/jobs`` reads, and a GET of ``/jobs/{id}/run`` may start the job. In
#: ``get_resume_items`` of ``/items/resume`` the word belongs to the next one.
_DEEDS = frozenset(
    [
        "clean",
        "cleanup",
        "commit",
        "deploy",
        "duplicate",
        "empty",
        "pull",
        "reset",
        "resume",
        "run",
        "save",
        "start",
        "sync",
    ]
)
_READING = frozenset(
    [
        "browse",
        "count",
        "describe",
        "exists",
        "fetch",
        "filter",
        "find",
        "get",
        "has",
        "head",
        "inspect",
        "is",
        "list",
        "lookup",
        "query",
        "read",
        "retrieve",
        "search",
        "show",
        "view",
    ]
)
#: Words that are an action wherever they are a whole part of an address. A run and a
#: commit are also things that a system lists: ``/run/{id}``.
_PURE_ACTIONS = ACTION_WORDS - _THINGS - (_DEEDS & {"commit", "run"})
#: Words of a credential or of a payload that is not only read. They ask at any place.
_GUARDED_WORDS = frozenset(
    [
        "apikey",
        "apikeys",
        "credential",
        "credentials",
        "handoff",
        "impersonation",
        "login",
        "logins",
        "oauth",
        "otp",
        "passcode",
        "password",
        "passwords",
        "secret",
        "secrets",
        "session",
        "sessions",
        "support_packet",
        "token",
        "tokens",
        "webhook",
        "webhooks",
    ]
)
#: The same inside words that are written together: ``validateservicecredentials``.
_GUARDED_PART = re.compile(r"credential|oauth|password|secret|webhook")
#: A whole part of an address where a person signs in, agrees or switches something on.
_STATIONS = frozenset({"activate", "authorize", "callback", "redirect"})
#: A download that takes one of these makes the system itself fetch something.
_FOREIGN = frozenset({"link", "magnet", "source", "uri", "url"})
#: A caller who fills one of these in an address chooses the resource.
_PLACES = frozenset(
    [
        "action",
        "address",
        "cmd",
        "command",
        "endpoint",
        "func",
        "function",
        "href",
        "link",
        "location",
        "method",
        "mode",
        "next",
        "op",
        "operation",
        "path",
        "resource",
        "route",
        "suffix",
        "target",
        "uri",
        "url",
        "verb",
    ]
)
#: ``endpoint_id`` in an address names one endpoint and not the address.
_IDENTIFIERS = frozenset({"id", "ids", "key", "name", "number", "slug", "uid", "uuid"})
#: A caller who fills one of these in a fixed address chooses what the request does.
_SELECTORS = frozenset(
    ["action", "cmd", "cmnd", "command", "func", "function", "op", "operation", "verb"]
)
#: The same for an operation that does not say that it reads: a list filters by it.
_SWITCHED = frozenset({"state"})
#: Words of a sign-in in an address that every operation of a client reaches.
_SIGN_IN = frozenset(
    [
        "auth",
        "authenticate",
        "login",
        "oauth",
        "oauth2",
        "session",
        "sessions",
        "signin",
        "token",
        "tokens",
    ]
)
#: From how many operations on a request that nearly all of them share is a sign-in.
_SHARED_FROM = 5
#: Fields of a request that say where a list begins, how it is sorted and written.
_PAGING = frozenset({"format", "order", "skip", "start", "step"})
#: ``api_key`` is a credential; the ``key`` of a process definition is its name.
_GUARDED_KEY = re.compile(
    rf"(?:(?:{'|'.join(KEY_KINDS)}|gpg|public|security|ssh|user)[_\-/ ]?keys?"
    rf"|{'|'.join(KEY_HOLDERS)})(?![a-z])",
    re.IGNORECASE,
)
#: Before ``keys``, these say that a key is the name of an entry and opens nothing.
_ENTRY_KEYS = frozenset(
    [
        "business",
        "cache",
        "field",
        "foreign",
        "issue",
        "object",
        "partition",
        "primary",
        "project",
        "property",
        "sort",
        "translation",
    ]
)
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
_BRACES = re.compile(r"\{([^{}]*)\}")
_START = re.compile(r"^(?:[a-z]+://[^/{]*|\{[^{}]*\})+", re.IGNORECASE)


@dataclass(frozen=True)
class Judgement:
    """What the source of one operation says about its effect."""

    tool: str
    method: str
    effect: str
    verb: str | None
    #: Why it is no read: a code of the trace, a word or an open address.
    reason: str
    addresses: tuple[str, ...]
    file: str
    line: int
    #: The verb the connector states already.
    stated: str | None = None
    #: The action its own description names, although the rule calls it a read.
    described: str = ""
    #: What a review of the operation belongs to: its code and the calls it reaches.
    digest: str = ""
    #: The client method carries its own declaration that it changes something.
    declared: bool = False

    @property
    def requests(self) -> tuple[tuple[str, str], ...]:
        """The method and the address of each request."""
        return tuple((self.verb or "", each) for each in self.addresses)


def _words(text: str) -> set[str]:
    return {word.casefold() for word in _WORD.findall(text)}


def named_action(
    name: str, paths: Iterable[str], values: Iterable[str], *, tool: str = ""
) -> str:
    """The word by which an operation does more than read, or an empty text.

    A word of a secret counts at any place. The word of an action counts where it says
    what the operation does: at its place in the name, or at the end of an address. A
    value of the request counts only as a whole. The name of the ``tool`` can say more
    than the name of its method. Every other word names an object
    (SCION-CONNECTOR-CONTROL-R960.12).
    """
    paths = [_TERMS.sub("term", _BRACES.sub("{}", path)) for path in paths]
    queries = [query for path in paths for query in _query_words(path)]
    values = [value.casefold() for value in (*values, *queries)]
    guarded = _guarded_word([name, tool, *paths], values)
    paths = [path.partition("?")[0] for path in paths]
    spoken = [each.casefold() for each in _WORD.findall(_TERMS.sub("term", name))]
    reads = _begins_to_read(spoken) or bool({"get", "list", "retrieve"} & {*spoken})
    actions = ACTION_WORDS - _THINGS if reads else ACTION_WORDS
    return (
        guarded
        or _spoken_word(spoken)
        or next(filter(None, (_last_word(path, spoken) for path in paths)), "")
        or next(iter(sorted({*values} & actions)), "")
    )


#: Terms of a trade in which the word of an action is part of a noun.
_TERMS = re.compile(
    r"cron[_\- ]?jobs?|cron(?=[_\- ](?:get|list|status))|kill[_\- ]?chains?|merge[_\- ]?requests?"
    r"|(?:replica|data)[_\- ]?sets?",
    re.IGNORECASE,
)


def _query_words(path: str) -> list[str]:
    """The fixed values of a query, and the fields that may switch an action on."""
    found = []
    for pair in filter(None, path.partition("?")[2].split("&")):
        field, _, value = pair.partition("=")
        if "{" not in value:
            found += [field, value]
        elif field.casefold() not in _THINGS:
            found.append(field)
    return [each for each in found if each not in _PAGING]


def _opens_something(text: str) -> bool:
    """Whether a part of ``text`` ends with a key that is not known to be a mere name.

    ``beta_keys`` may be the keys themselves. ``by_key`` chooses, and the key of
    ``key_metrics`` belongs to the next word.
    """
    for part in text.split("/"):
        words = [each.casefold() for each in _WORD.findall(part)]
        for before, word in pairwise(words):
            last = word == "key" and words[-1] == word and "by" not in words
            if (word == "keys" or last) and before not in _ENTRY_KEYS:
                return True
    return False


def _guarded_word(texts: Sequence[str], values: Sequence[str]) -> str:
    for text in texts:
        if _GUARDED_KEY.search(text) or _opens_something(text):
            return "key"
        if found := sorted(_words(text) & _GUARDED_WORDS):
            return found[0]
        if part := _GUARDED_PART.search(text.casefold()):
            return str(part.group(0))
        if {"backup", "download"} <= _words(text):
            return "backup"
    return next(iter(sorted({*values} & _GUARDED_WORDS)), "")


#: What follows an action word that is part of a noun: ``installment``, ``testing``.
_NOUN = re.compile(r"(?:l?ations?|ments?|e?rs?|ors?|able|ances?|ings?|ed|e?s)$")
#: Words that begin with an action and name a thing: ``address``, ``health``.
_NOT_JOINED = re.compile(
    r"add(?:ress|on|ition)|executi|firewall|health|run(?:time|n|book)|set(?:t|up)"
)
_SHORT = ("add", "run", "set")


def _joined_action(word: str) -> str:
    """The action at the start of words that are written together: ``createcategory``."""
    if _NOT_JOINED.match(word):
        return ""
    whole = sorted(ACTION_WORDS - _THINGS - _DEEDS, key=len, reverse=True)
    for action in (*(each for each in whole if len(each) > 3), *_SHORT):
        rest = word.removeprefix(action)
        if rest != word and len(rest) > 2 and not _NOUN.fullmatch(rest):
            return action
    return ""


def _begins_to_read(spoken: Sequence[str]) -> bool:
    first = next(iter(spoken), "")
    joined = re.match(r"(?:get|list(?!en)|find|fetch|search|retrieve)(\w{3,})", first)
    return first in _READING or bool(joined and not _NOUN.fullmatch(joined[1]))


def _spoken_word(spoken: Sequence[str]) -> str:
    """The action that a name speaks of, before any word of reading."""
    if _begins_to_read(spoken):
        # ``get_and_reset_count``, ``get_or_create_room``
        after = [then for word, then in pairwise(spoken) if word in {"and", "or"}]
        return next((word for word in after if word in ACTION_WORDS), "")
    verbs = ACTION_WORDS - _THINGS - _DEEDS
    for place, word in enumerate(spoken):
        if word in _READING:
            return ""
        if word in verbs:
            return word
        # ``report_check_retrieve`` retrieves the check of a report.
        named = word in _THINGS | _DEEDS and {"get", "retrieve"} & {*spoken}
        if word in ACTION_WORDS and place in (0, len(spoken) - 1) and not named:
            return word
        if joined := _joined_action(word):
            return joined
    return ""


#: At the end of an address these are the list itself: ``/queue``.
_LISTS = frozenset({"backup", "index", "queue", "record", "release", "report"})
#: What a system tells about an action: ``/sync_preview``.
_ABOUT = frozenset({"history", "log", "logs", "preview", "status"})


def _last_word(path: str, spoken: Sequence[str]) -> str:
    """The action that an address ends with, or a place where a person signs in."""
    parts = [part for part in path.casefold().split("/") if part]
    if found := sorted({*parts} & _STATIONS):
        return found[0]
    # ``/restart/{name}``, ``/stats/reset/all``: a whole part is the action itself.
    if found := [part for part in parts if part in _PURE_ACTIONS]:
        return found[-1]
    reads = _begins_to_read(spoken)
    ends = path.rstrip("/").rpartition("/")[2]
    words: list[str] = [each.casefold() for each in _WORD.findall(ends)]
    if ends and words:
        first = words[0]
        if len(words) == 1:
            if first == "keys" or (first == "backup" and "backups" not in spoken):
                return first
            if first not in ACTION_WORDS or _belongs(first, spoken):
                return ""
            # ``get_lock`` of ``/lock`` names what it reads.
            named = first in _THINGS and any(each.startswith(first) for each in spoken)
            named = named or (reads and first in _LISTS)
            return "" if named else first
        if first not in ACTION_WORDS or words[-1] in _ABOUT:
            return ""
        # ``/test_connection`` asks; ``/run-items`` of ``get_run_items`` is a noun.
        nouns = reads or bool({"get", "list"} & {*spoken})
        return "" if first in _THINGS | _DEEDS and nouns else first
    literal = next((part for part in reversed(parts) if part != "{}"), "")
    return literal if literal == "keys" else ""


def _belongs(word: str, spoken: Sequence[str]) -> bool:
    """Whether the name of a reading operation uses ``word`` for the word after it."""
    return _begins_to_read(spoken) and any(
        each == word and after not in {"by", "for", "using", "v"}
        for each, after in pairwise(spoken)
    )


def _open_address(address: str) -> bool:
    """Whether a caller can choose the resource and not only its identifier."""
    start = _START.match(address)
    if start and start.group().endswith(NEXT_PAGE):
        # The system named it in the answer to the request before.
        return False
    rest = address[start.end() :] if start else address
    if not re.match(r"/|[\w.\-$]+(?:[/?]|$)", rest):
        return True
    return any(_chooses(hole) for hole in _BRACES.findall(rest))


def _chooses(hole: str) -> bool:
    words = [word.casefold() for word in _WORD.findall(hole)]
    return bool(_PLACES & set(words)) and words[-1] not in _IDENTIFIERS


#: What a description says when the call does more than answer.
_SAYS_MORE = re.compile(
    r"\b(will (?:create|delete|remove|start)|side.effects?|marks? .{1,40} as"
    r"|invalidat\w+|one.time|consumes?|creates? an?|generates? an?|opens? an?)\b",
    re.IGNORECASE,
)


#: A generated description may only repeat the request: "Call GET /instances".
_CALLS_A_READ = re.compile(r"^\s*(?:Calls?|Executes?) (?:GET|HEAD) /\S*\s*")


def described_action(text: str) -> str:
    """The action a description names: its first verb, or a phrase of a change."""
    text = _CALLS_A_READ.sub("", text)
    first = next(iter(re.findall(r"[A-Za-z]+", text)), "").casefold()
    for word in (first, first.removesuffix("s"), first.removesuffix("es")):
        if word in ACTION_WORDS | _DEEDS:
            return word
    said = _SAYS_MORE.search(text.partition("\n\n")[0])
    return said.group(0).casefold() if said else ""


def spoken_action(package: str, name: str, text: str) -> str:
    """The action that the name or the description of a tool speaks of."""
    words, own = name.split("_"), package.split("_")
    while len(words) > 1 and words[0] in own:
        words.pop(0)
    return described_action(text) or named_action("_".join(words), (), ())


def _written_function(tree: ast.Module) -> Any:
    """The function in its own source; a ``lambda`` has only the lines around it."""
    kinds = ast.FunctionDef | ast.AsyncFunctionDef
    return next((node for node in ast.walk(tree) if isinstance(node, kinds)), tree)


def review_digest(function: Callable[..., Any], trace: Trace) -> str:
    """Twelve characters over the code and the calls it reaches.

    Comments, layout and the description do not count, and every Python version
    gives the same text: the tokens are read, not the syntax tree.
    """
    try:
        source = textwrap.dedent(inspect.getsource(function))
        tree = ast.parse(source)
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (OSError, TypeError, SyntaxError, tokenize.TokenError):
        return ""
    body = _written_function(tree)
    words = isinstance(body, ast.FunctionDef | ast.AsyncFunctionDef) and (
        ast.get_docstring(body, clean=False) is not None
    )
    said = body.body[0] if words else None
    lines = range(said.lineno, (said.end_lineno or 0) + 1) if said else range(0)
    code = [
        token.string
        for token in tokens
        if token.string.strip()
        and token.type != tokenize.COMMENT
        and token.start[0] not in lines
    ]
    calls = sorted((call.verb or "", *sorted(call.addresses)) for call in trace.reached)
    return hashlib.sha256(f"{code}{calls}".encode()).hexdigest()[:12]


def _own_words(function: Any) -> list[str]:
    """The one-word texts and the parameters in the operation's own source."""
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError, SyntaxError):
        return []
    body = _written_function(tree)
    return [
        node.value
        for node in ast.walk(body)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"[\w.\-]+", node.value)
    ]


#: Calls that look a field up by its name.
_LOOKS_UP = {"get": 1, "getattr": 2, "hasattr": 2, "pop": 1, "setdefault": 1}


def _fixed_words(function: Any) -> list[str]:
    """The words that the source itself sends, without the names of fields.

    ``{"do": "restart"}`` sends an action. The name of a field is one only where the
    caller switches it on (a ``bool``) or the source fills it: ``{"refresh": refresh}``.
    """
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError, SyntaxError):
        return []
    body = _written_function(tree)
    switches, loose = _switches(body)
    pairs: list[tuple[ast.expr | None, ast.expr]] = []
    fields: set[int] = set()
    found: list[str] = []
    for node in ast.walk(body):
        if isinstance(node, ast.Dict):
            pairs += zip(node.keys, node.values, strict=True)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Subscript):
                    pairs.append((target.slice, node.value))
        elif isinstance(node, ast.Subscript):
            fields.add(id(node.slice))
        elif isinstance(node, ast.Compare):
            fields |= {id(each) for each in (node.left, *node.comparators)}
        elif isinstance(node, ast.Call):
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            fields |= {id(each) for each in node.args[: _LOOKS_UP.get(called, 0)]}
            for each in node.keywords:
                word = each.arg or ""
                if word.endswith("_params") and isinstance(each.value, ast.List):
                    # The caller fills these; ``path_params`` are parts of the address.
                    names = [
                        str(one.value)
                        for one in each.value.elts
                        if isinstance(one, ast.Constant)
                    ]
                    fields |= {id(one) for one in each.value.elts}
                    if word != "path_params":
                        found += [one for one in names if one.casefold() not in _THINGS]
                elif _names(each.value) & switches or (
                    isinstance(each.value, ast.Constant)
                    and each.value.value is True
                    and isinstance(node.func, ast.Attribute)
                    and ast.unparse(node.func.value) == "self"
                ):
                    found.append(word)
    for key, value in pairs:
        fields.add(id(key))
        filled = isinstance(value, ast.Constant) and value.value not in (None, False)
        if not isinstance(key, ast.Constant):
            continue
        switched = _names(value) & switches
        # Without a type nobody knows whether the caller only filters.
        open_ = _names(value) & loose and str(key.value).casefold() not in _THINGS
        if filled or switched or open_:
            found.append(str(key.value))
    found = [each for each in found if each not in _PAGING]
    return (
        found
        + [
            node.value
            for part in getattr(body, "body", [body])
            for node in ast.walk(part)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in fields
            and re.fullmatch(r"[\w.\-]+", node.value)
        ]
        + [each for each in _own_words(function) if each.casefold() in _GUARDED_WORDS]
    )


def _chosen_action(function: Any, name: str, words: Iterable[str]) -> str:
    """The parameter, or the field of a model, by which a caller chooses the action."""
    try:
        hints = get_type_hints(function)
    except (NameError, TypeError, AttributeError):
        hints = {}
    models = [
        kind
        for hint in hints.values()
        for kind in (hint, *get_args(hint))
        if isinstance(kind, type) and issubclass(kind, BaseModel)
    ]
    fields = [field for model in models for field in model.model_fields]
    spoken = [each.casefold() for each in _WORD.findall(name)]
    reads = _begins_to_read(spoken) or bool({"get", "list", "retrieve"} & {*spoken})
    given = {word.casefold() for word in (*words, *fields)}
    switched = set() if reads else _SWITCHED & {*inspect.signature(function).parameters}
    return next(iter(sorted((_SELECTORS & given) | switched)), "")


def _names(node: ast.AST) -> set[str]:
    return {each.id for each in ast.walk(node) if isinstance(each, ast.Name)}


def _switches(body: ast.AST) -> tuple[set[str], set[str]]:
    """The parameters that only say yes or no, and those that can say it as well."""
    if not isinstance(body, ast.FunctionDef | ast.AsyncFunctionDef):
        return set(), set()
    switches, loose = set(), set()
    for each in (*body.args.posonlyargs, *body.args.args, *body.args.kwonlyargs):
        kinds = _names(each.annotation) if each.annotation else {"Any"}
        if "bool" in kinds and not kinds & {"int", "str"}:
            switches.add(each.arg)
        elif kinds & {"Any", "bool", "str"}:
            loose.add(each.arg)
    return switches, loose


def _beside_download(
    word: str, name: str, paths: Sequence[str], values: Sequence[str]
) -> str:
    """The word that stays when a download only hands out a file."""
    if word != "download":
        return word

    def without(text: str) -> str:
        return re.sub(r"downloads?", "file", text, flags=re.IGNORECASE)

    # ``download_report`` reads a report.
    name = re.sub(r"^download(?=_|$|[A-Z])", "read", name)
    return named_action(without(name), [*map(without, paths)], [*map(without, values)])


def judge(
    tool: str,
    function: Callable[..., Any],
    trace: Trace,
    stated: str | None = None,
) -> Judgement:
    """Apply the rule to one operation."""
    inner = inspect.unwrap(getattr(function, "__func__", function))
    code = inner.__code__
    name = str(function.__name__)
    addresses = tuple(
        sorted({each for call in trace.reached for each in call.addresses})
    )
    verb = proposed_verb(trace)
    parameters = code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]
    paths = [_START.sub("", each) for each in addresses]
    words = _own_words(inner)
    word = named_action(name, paths, _fixed_words(inner), tool=tool)
    described = described_action(inspect.getdoc(inner) or "")
    if not _FOREIGN & {part for each in (*parameters, *words) for part in _words(each)}:
        # The answer is a file that the system holds.
        word = _beside_download(word, name, paths, _fixed_words(inner))
        described = "" if described == "download" else described
    if verb in WRITE_VERBS:
        effect, reason = CHANGES, ""
    elif word and stated is not None and stated not in WRITE_VERBS:
        effect, reason = CHANGES, f"word: {word}"
    elif verb is None:
        effect, reason = ASKS, trace.unresolved[0].code
    elif any(call.open or not call.addresses for call in trace.reached) or any(
        _open_address(each) for each in addresses
    ):
        effect, reason = ASKS, "ADDRESS_OPEN"
    elif word:
        effect, reason = CHANGES, f"word: {word}"
    elif chosen := _chosen_action(inner, name, (*parameters, *words)):
        effect, reason = ASKS, f"caller chooses: {chosen}"
    else:
        effect, reason = READS, ""
    return Judgement(
        tool,
        name,
        effect,
        verb,
        reason,
        addresses,
        code.co_filename,
        code.co_firstlineno,
        stated,
        described,
        review_digest(inner, trace),
    )


def judged_operations(
    package: str, *, sign_in: Sequence[tuple[str, str]] = ()
) -> list[Judgement]:
    """Judge every client method the connector's own server registers."""
    # Needs the mcp extra; the command line itself loads without it.
    from scion_sdk.connector import build_server
    from scion_sdk.mcp import method_tools, tool_surface
    from scion_sdk.mcp.destructive import is_declared_destructive

    seen: list[tuple[type, str, list[dict[str, Any]] | None]] = []
    register = method_tools.register_method_tools

    def noted(mcp: Any, client_cls: type, get_client: Any, **options: Any) -> list[str]:
        seen.append((client_cls, options["prefix"], options.get("manifest")))
        return register(mcp, client_cls, get_client, **options)

    with patch.object(tool_surface, "register_method_tools", noted):
        build_server(package, command_args=[])
    found = []
    # One sign-in serves every client class of the connector.
    classes = dict.fromkeys(client_cls for client_cls, _, _ in seen)
    shared = [*sign_in, *(call for each in classes for call in shared_sign_in(each))]
    for client_cls, prefix, manifest in seen:
        entries = {str(each.get("method")): each for each in manifest or []}
        names = method_tools.operation_tool_names(
            client_cls, prefix=prefix, manifest=manifest
        )
        for method, tool in names.items():
            function = getattr(client_cls, method)
            if not inspect.isroutine(function):
                continue
            stated = method_tools.resolve_verb(function, entries.get(method))
            trace = followed_verbs(function, client_cls, sign_in=shared)
            judged = judge(tool, function, trace, stated.verb)
            declared = is_declared_destructive(function)
            found.append(replace(judged, declared=declared))
    return found


def shared_sign_in(client_cls: type) -> list[tuple[str, str]]:
    """The requests a helper sends for nearly every operation and that name a sign-in."""
    methods = [
        function
        for name, function in inspect.getmembers(client_cls, inspect.isfunction)
        if not name.startswith("_")
    ]
    reached: Counter[tuple[str, str]] = Counter()
    asked = 0
    for function in methods:
        trace = followed_verbs(function, client_cls)
        asked += bool(trace.reached)
        reached.update(
            {
                (call.verb, address)
                for call in trace.reached
                if not call.direct
                for address in call.addresses
            }
        )
    least = max(_SHARED_FROM, 0.8 * asked)
    return [
        call
        for call, count in sorted(reached.items())
        if count >= least and _words(_START.sub("", call[1])) & _SIGN_IN
    ]


def unreviewed_reads(
    found: Iterable[Judgement],
    served_reads: Iterable[str],
    reviews: Mapping[str, tuple[str, str]],
) -> list[tuple[Judgement, str]]:
    """The tools served as a read that neither the rule nor a valid review calls one.

    ``reviews`` holds for a tool one word of why it reads and the digest of what was
    read. The rule is not enough where the tool's own description names an action. A
    stated GET whose call cannot be followed stays a read: nothing speaks against it. A
    stated GraphQL query does not: only its document says that it reads.
    No review makes a read of what gives away a secret (``SECRET_READ``).
    """
    reads = set(served_reads)
    named = []
    for each in found:
        if each.tool in reads and gives_a_secret(each):
            named.append((each, "SECRET_READ"))
            continue
        followed = each.effect == ASKS and each.stated != GRAPHQL_QUERY
        clear = each.effect == READS or (followed and _states_a_read(each))
        if each.tool not in reads or (clear and not each.described):
            continue
        why, digest = reviews.get(each.tool, ("", ""))
        if not why:
            named.append((each, "REVIEW_MISSING"))
        elif digest != each.digest:
            named.append((each, "REVIEW_STALE"))
    return named


#: Names of a credential that a caller can use elsewhere. A bare ``token`` is also a
#: coin or a word of a text, and a bare ``key`` a name, so those stay with the review.
_SECRET = re.compile(
    r"(?:^|[^a-z])(?:passwords?|passwd|passcodes?|passphrases?|secrets?|credentials?|otp"
    r"|recovery[^a-z]?codes?|(?:api|access|auth|bearer|refresh)[^a-z]?tokens?"
    rf"|(?:{'|'.join(KEY_KINDS)}|ssh)[^a-z]?keys?)(?![a-z])"
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def gives_a_secret(each: Judgement) -> bool:
    """Whether the name or the end of an address says that the answer is a credential.

    Such an operation changes nothing, and still whoever reads the answer can act with
    it. So it asks, whatever the method, the documentation or a review says.
    """
    ends = [
        _BRACES.sub("", a).partition("?")[0].rstrip("/").rpartition("/")[2]
        for a in each.addresses
    ]
    said = " ".join((each.method, *ends))
    return _SECRET.search(_CAMEL.sub("_", said).casefold()) is not None


def _states_a_read(each: Judgement) -> bool:
    return each.stated is not None and each.stated not in WRITE_VERBS


def contradictions(found: Iterable[Judgement]) -> list[Judgement]:
    """The operations that state a read and can send a write."""
    return [each for each in found if each.verb in WRITE_VERBS and _states_a_read(each)]


#: One place of an address, with the source of its value.
_PLACE = re.compile(r"\{([^{}]*)\}")


def _place_name(found: re.Match[str]) -> str:
    """``{quote(name)}`` as ``{name}``; other code stays and spoils the address."""
    inner = found[1]
    if re.fullmatch(r"[\w.]+", inner):
        return found[0]
    called = re.fullmatch(r"[\w.]+\((\w+)(?:,[^()]*)?\)", inner)
    return f"{{{called[1]}}}" if called else "'"


def _statement(found: Judgement) -> str:
    """The line the server reads: ``GET /path``, or the method alone."""
    for address in found.addresses:
        path = _PLACE.sub(_place_name, _START.sub("", address))
        if "'" in path:
            continue
        if path.startswith("/") and not re.search(r"\s|\\|\"", path):
            # A base address with a slash at its end gives two of them.
            return f"{found.verb} /{path.lstrip('/')}"
    return f"Method: {found.verb}"


def write_statements(repo: Path, found: Iterable[Judgement]) -> list[Judgement]:
    """Write the missing statements into the docstrings; returns what was written."""
    root = repo.resolve()
    places: dict[tuple[Path, int], list[Judgement]] = {}
    for each in found:
        sure = each.effect == READS or each.verb in WRITE_VERBS
        path = Path(each.file).resolve()
        if each.stated is None and sure and path.is_relative_to(root):
            places.setdefault((path, each.line), []).append(each)
    written = []
    for (path, line), same in sorted(places.items(), key=lambda item: -item[0][1]):
        if len({each.verb for each in same}) != 1:
            continue
        text = path.read_text(encoding="utf-8")
        changed = _with_statement(text, line, _statement(same[0]))
        if changed is not None:
            path.write_text(changed, encoding="utf-8")
            written += same
    return written


def _with_statement(text: str, line: int, statement: str) -> str | None:
    """``text`` with the statement at the end of the docstring of one function."""
    function = next(
        (
            node
            for node in ast.walk(ast.parse(text))
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and line in (node.lineno, *(d.lineno for d in node.decorator_list))
        ),
        None,
    )
    if function is None:
        return None
    lines = text.encode().splitlines(keepends=True)
    first = function.body[0]
    indent = b" " * first.col_offset
    has_text = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
    if not has_text or not isinstance(first.value.value, str):  # type: ignore[attr-defined]
        if first.lineno == function.lineno:
            return None
        lines.insert(first.lineno - 1, indent + f'"""{statement}"""\n'.encode())
        return b"".join(lines).decode()
    row, column = (first.end_lineno or first.lineno) - 1, first.end_col_offset or 0
    before, after = lines[row][:column], lines[row][column:]
    if not before.endswith(b'"""'):
        return None
    body = before[:-3].rstrip()
    joint = b"\n\n" if body else b"\n"
    lines[row] = (
        body + joint + indent + statement.encode() + b"\n" + indent + b'"""' + after
    )
    return b"".join(lines).decode()
