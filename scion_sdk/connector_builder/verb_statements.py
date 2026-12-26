"""State the HTTP method of each operation that states none, by one rule (SCION-CONNECTOR-CONTROL-R960.12).

``scion-connector verbs [repo]`` builds the connector's server without a network,
follows each client method (:mod:`.verb_trace`) and judges it:

- *reads*: it sends only GET or HEAD, and neither its name, its own words nor an
  address names an action;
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
from pathlib import Path
from typing import Any
from unittest.mock import patch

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
#: Action words that also name a thing. An operation whose own name starts with a word
#: of ``_READING`` reads that thing: ``list_queue`` reads the queue.
_THINGS = frozenset(
    [
        "archive",
        "attach",
        "backup",
        "block",
        "build",
        "call",
        "change",
        "charge",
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
#: ``/runs/{id}/jobs`` reads, and a GET of ``/jobs/{id}/run`` may start the job.
_DEEDS = frozenset(
    [
        "clean",
        "cleanup",
        "commit",
        "compact",
        "deploy",
        "duplicate",
        "empty",
        "pull",
        "reset",
        "resume",
        "run",
        "save",
        "sync",
    ]
)
#: These say it at any place of a name: ``survey_poll_get`` and ``risk_sync_retrieve``.
_READS_THAT = frozenset({"get", "retrieve"})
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
#: Words of a credential or of a payload that is not only read.
_GUARDED_WORDS = frozenset(
    [
        "apikey",
        "apikeys",
        "credential",
        "credentials",
        "handoff",
        "impersonation",
        "keys",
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
    ["action", "cmd", "command", "func", "function", "op", "operation", "verb"]
)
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
    r"(?:access|api|auth|deploy|encryption|gpg|license|private|recovery|secret|security"
    r"|signing|ssh)[_\-/ ]?key(?![a-z])",
    re.IGNORECASE,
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


def _words(text: str) -> set[str]:
    return {word.casefold() for word in _WORD.findall(text)}


def named_action(name: str, paths: Iterable[str], values: Iterable[str]) -> str:
    """The first word of an action or a credential in a name, a path or a value.

    A value of the request counts only as a whole: ``restart`` is an action,
    ``restart-count`` is a field.
    """
    actions = ACTION_WORDS | _GUARDED_WORDS
    spoken = [each.casefold() for each in _WORD.findall(name)]
    if {*spoken[:1]} & _READING or {*spoken} & _READS_THAT:
        actions -= _THINGS | _DEEDS
    for text in (name, *paths):
        if _GUARDED_KEY.search(text):
            return "key"
        last = text.partition("?")[0].rstrip("/").rpartition("/")[2].casefold()
        found = sorted((_words(text) & actions) | ({last} & _DEEDS))
        if found:
            return found[0]
    for value in values:
        found = sorted({value.casefold()} & actions)
        if found:
            return found[0]
    return ""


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
    keys = {
        id(key)
        for node in ast.walk(body)
        if isinstance(node, ast.Dict)
        for key in node.keys
    } | {
        id(node.slice)
        for node in ast.walk(body)
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store)
    }
    return [
        node.value
        for node in ast.walk(body)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"[\w.\-]+", node.value)
        and not (id(node) in keys and node.value in _PAGING)
    ]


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
    paths = [_BRACES.sub("", _START.sub("", each)) for each in addresses]
    words = _own_words(inner)
    word = named_action(name, paths, words)
    if verb in WRITE_VERBS:
        effect, reason = CHANGES, ""
    elif word and stated is not None and stated not in WRITE_VERBS:
        effect, reason = CHANGES, f"word: {word}"
    elif verb is None:
        effect, reason = ASKS, trace.unresolved[0].code
    elif any(not call.addresses for call in trace.reached) or any(
        _open_address(each) for each in addresses
    ):
        effect, reason = ASKS, "ADDRESS_OPEN"
    elif word:
        effect, reason = CHANGES, f"word: {word}"
    elif chosen := sorted(_SELECTORS & {*map(str.casefold, (*parameters, *words))}):
        effect, reason = ASKS, f"caller chooses: {chosen[0]}"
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
        described_action(inspect.getdoc(inner) or ""),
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
    r"|(?:api|access|auth|deploy|encryption|license|private|recovery|secret|signing|ssh)"
    r"[^a-z]?keys?)(?![a-z])"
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
