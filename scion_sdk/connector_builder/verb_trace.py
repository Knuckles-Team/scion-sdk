"""The HTTP verbs a client method can reach, read from source, never by running it.

The trace follows the calls a method makes on its own client: the methods of the
served class through its method resolution order, private and verb helpers, and
readable functions of the connector and of ``scion_sdk``
(SCION-CONNECTOR-CONTROL-R960.6). The body of a helper decides and never its
name. A call that cannot be followed makes the answer unknown and never a read;
each one is named with its place and a reason code
(SCION-CONNECTOR-CONTROL-R960.8).
"""

from __future__ import annotations

import ast
import builtins
import enum
import functools
import inspect
import re
import sys
import textwrap
import typing
from collections import deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import cache, cached_property, lru_cache
from itertools import pairwise
from types import (
    BuiltinFunctionType,
    FunctionType,
    MappingProxyType,
    MemberDescriptorType,
    MethodType,
    ModuleType,
)
from typing import Any, cast, get_args, get_type_hints
from urllib.parse import quote, urljoin

from scion_sdk.connector_builder._verb_sources import (
    GRAPHQL_QUERY,
    GRAPHQL_SENDERS,
    HTTP_LIBRARIES,
    READ_VERBS,
    SDK_LOCAL,
    SESSION_DATA,
    VALUE_LIBRARIES,
    VERBS,
    WRAPPING_LIBRARIES,
    WRITE_VERBS,
    generated_request,
    holds_objects,
    is_harmless,
    is_pure_module,
    is_request_builder,
    is_session_class,
    replaces_the_request,
    top_package,
)

__all__ = [
    "Trace",
    "followed_tool",
    "followed_verbs",
    "proposed_verb",
]

#: A syntax tree that has arguments and a body.
_Function = ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda
#: Calls that write, move or delete a file or a local database row.
_FILE_CHANGES = frozenset(
    [
        "copy2",
        "copyfile",
        "copyfileobj",
        "copytree",
        "execute",
        "executemany",
        "executescript",
        "extractall",
        "hardlink_to",
        "makedirs",
        "mkdir",
        "mkdtemp",
        "mkstemp",
        "rename",
        "rmdir",
        "rmtree",
        "symlink_to",
        "touch",
        "unlink",
        "write_bytes",
        "write_text",
    ]
)
#: Calls deeper than this are not followed.
_MAX_DEPTH = 24
#: How often one function may be open with the exact texts of its arguments.
_MAX_NESTED = 3
#: How many cases (a function with given arguments) are read for one operation, and
#: for all operations of one class. A count and not a time, so the answer is the
#: same on every host. Beyond it the verb is unknown, and the tool asks.
_MAX_CASES = 200
_MAX_ALL_CASES = 10_000
_MAX_STATE_CASES = 2_000
#: More texts than this for one value: the text is unknown.
_MAX_TEXTS = 64
#: How often a loop body is read until its names hold still.
_MAX_ROUNDS = 4


@dataclass(frozen=True)
class Reached:
    """One request the method can send."""

    verb: str
    addresses: frozenset[str]
    #: Whether the call stands in the body of the operation itself.
    direct: bool
    #: Whether the caller of the operation chooses where the request goes.
    open: bool = False


@dataclass(frozen=True)
class Unresolved:
    """One call the trace could not follow."""

    code: str
    file: str
    line: int
    call: str


@dataclass(frozen=True)
class Trace:
    """Every request that can be reached and every call that stayed unknown."""

    reached: tuple[Reached, ...] = ()
    unresolved: tuple[Unresolved, ...] = ()


class _Kind(Enum):
    DATA = "data"
    SELF = "self"
    SUPER = "super"
    SESSION = "session"
    INSTANCE = "instance"
    FUNCTION = "function"
    CLASS = "class"
    MODULE = "module"
    SEND = "send"
    BUILDER = "builder"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class _Value:
    """What an expression can hold, as far as the source tells."""

    kind: _Kind = _Kind.DATA
    #: The possible texts of a string; ``None`` when they are not known.
    texts: frozenset[str] | None = None
    #: The function, class or module; for an instance its class.
    of: Any = None
    #: The class a bound function is called on.
    owner: type | None = None
    #: The verb attribute of a session's bound method (``session.get``).
    name: str = ""
    #: What ``partial`` already gave: the positional values and the named ones.
    given: tuple[tuple[_Value, ...], tuple[tuple[str, _Value], ...]] | None = None
    #: What each place of a tuple holds, for ``profile, session = make()``.
    parts: tuple[_Value, ...] | None = None
    #: The value is this one literal text and nothing else, not even ``None``.
    literal: bool = False
    #: Every text is known to its last letter: no part is only a name in braces.
    fixed: bool = False
    #: The caller of the operation gave it, or a part of it.
    caller: bool = False


_DATA = _Value()
_UNKNOWN = _Value(_Kind.UNKNOWN)
#: A method of an object from a library the trace does not read.
_LIBRARY = _Value(_Kind.UNKNOWN, name="library")
#: An object of the SDK's sign-in or settings; calling it gives a plain value.
_LOCAL = _Value(name="local")
#: The exception that an ``except`` clause names.
_CAUGHT = _Value(name="caught")
#: A request that was built and whose verb is already in the result.
_REQUEST = _Value(name="request")
#: What the class of a request builder declares: names and records of parameters.
_DECLARED = _Value(name="declared")
#: What a system answered, and an empty table or list that nothing fills.
_ANSWER = _Value(name="answer")
_EMPTY = _Value(name="empty")
#: The address of the next page in the answer of a request. A caller cannot write it: the
#: blank makes it no name of the source.
NEXT_PAGE = "{next page}"
_NEXT = _Value(texts=frozenset({NEXT_PAGE}))
#: Ends the name of a part that the caller fills, inside its braces. It never leaves
#: the trace: a request is noted without it.
_CALLERS = "\x00"
#: The part of an address that says where the request goes: all before the first slash.
_PLACE_OF_REQUEST = re.compile(
    r"^(?:[a-z][a-z0-9+.\-]*://|\{[^{}]*\}://)?((?:\{[^{}]*\}|[^/?#{}])*)",
    re.IGNORECASE,
)
_READS_ANSWER = frozenset({"get", "items", "json", "pop", "values"})
_STRIPS = frozenset({"get", "lstrip", "rstrip", "strip"})
#: Methods of a text, and methods of a table or a list: neither can send a request. The
#: worst that ``get`` does is a GET.
_TEXT_ONLY = frozenset(
    [
        "casefold",
        "decode",
        "encode",
        "endswith",
        "isdigit",
        "lower",
        "lstrip",
        "removeprefix",
        "removesuffix",
        "rstrip",
        "split",
        "splitlines",
        "startswith",
        "strip",
        "title",
        "upper",
    ]
)
_TABLE_ONLY = frozenset(
    ["append", "extend", "get", "items", "keys", "setdefault", "sort", "values"]
)
_ENTERS = frozenset({"__enter__", "__aenter__"})
_FROM_CALLER = _Value(caller=True)
#: Values that say what they are, whoever takes part in them.
_FORMS = (
    _LOCAL,
    _CAUGHT,
    _REQUEST,
    _DECLARED,
    _ANSWER,
    _EMPTY,
    _NEXT,
    _Value(name="wrapped"),
)
#: Headers or settings by which a session sends another HTTP method.
_OVERRIDE = _Value(_Kind.UNKNOWN, name="override")
_OVERRIDES = re.compile(
    r"_method|x[-_](?:http[-_])?method(?:[-_]override)?", re.IGNORECASE
)
#: The address in the statement; the real one is a setting of the client.
_GRAPHQL_ADDRESS = frozenset({"/graphql"})
#: Methods of a session that send no request of their own.
_SENDS_NOTHING = frozenset(
    {"__aexit__", "__exit__", "aclose", "close", "get_adapter", "mount"}
)
#: Functions that give back what they are given.
_PASSES = frozenset(
    {
        "cast",
        "closing",
        "copy",
        "deepcopy",
        "dict",
        "enumerate",
        "filter",
        "gather",
        "iter",
        "list",
        "map",
        "next",
        "nullcontext",
        "partial",
        "reversed",
        "set",
        "sorted",
        "tuple",
        "wait_for",
        "zip",
    }
)
#: Helpers that call the function they are given, with the rest of the arguments.
_RUNNERS = {
    "call_soon": 0,
    "create_task": 0,
    "run_blocking": 0,
    "run_in_executor": 1,
    "submit": 0,
    "to_thread": 0,
}
#: Calls whose answer is a plain value, whatever they are given.
_PLAIN = frozenset(
    {
        "bool",
        "callable",
        "dumps",
        "float",
        "format",
        "hasattr",
        "id",
        "int",
        "isinstance",
        "issubclass",
        "len",
        "print",
        "repr",
        "str",
    }
)
#: Methods that keep what they are given in the object they are called on.
_KEEPS = frozenset(
    {"add", "append", "appendleft", "extend", "insert", "setdefault", "update"}
)
#: The special methods a builtin calls on the object it is given.
_CALLED_BY = {
    "abs": ("__abs__",),
    "all": ("__iter__", "__next__"),
    "any": ("__iter__", "__next__"),
    "bool": ("__bool__", "__len__"),
    "dict": ("__iter__", "keys", "__getitem__"),
    "enumerate": ("__iter__", "__next__"),
    "float": ("__float__", "__index__"),
    "hash": ("__hash__",),
    "int": ("__int__", "__index__"),
    "iter": ("__iter__",),
    "len": ("__len__",),
    "list": ("__iter__", "__next__"),
    "max": ("__iter__", "__next__"),
    "min": ("__iter__", "__next__"),
    "next": ("__next__",),
    "repr": ("__repr__",),
    "round": ("__round__",),
    "set": ("__iter__", "__next__"),
    "sorted": ("__iter__", "__next__"),
    "str": ("__str__", "__repr__"),
    "sum": ("__iter__", "__next__"),
    "tuple": ("__iter__", "__next__"),
}
#: The special methods behind each arithmetic operator, without the underscores.
_ARITHMETIC = {
    ast.Add: "add",
    ast.BitAnd: "and",
    ast.BitOr: "or",
    ast.BitXor: "xor",
    ast.Div: "truediv",
    ast.FloorDiv: "floordiv",
    ast.LShift: "lshift",
    ast.MatMult: "matmul",
    ast.Mod: "mod",
    ast.Mult: "mul",
    ast.Pow: "pow",
    ast.RShift: "rshift",
    ast.Sub: "sub",
}
_COMPARES = tuple(
    f"__{name}__" for name in ("contains", "eq", "ne", "lt", "le", "gt", "ge", "iter")
)
_ENTRIES = ("__iter__", "__aiter__", "__next__", "__anext__", "__getitem__")
_OBJECTS = (_Kind.SELF, _Kind.INSTANCE)
_CALLABLE = (_Kind.FUNCTION, _Kind.SEND, _Kind.CLASS, _Kind.MODULE)
#: Method names, beside the write verbs, that only an object that sends has.
_SENDING_NAMES = frozenset({"request", "send", "stream"})


def _left_methods(operator: ast.operator) -> tuple[str, ...]:
    name = _ARITHMETIC[type(operator)]
    return f"__{name}__", f"__i{name}__"


def _right_methods(operator: ast.operator) -> tuple[str, ...]:
    return (f"__r{_ARITHMETIC[type(operator)]}__",)


def _texts(found: Iterable[str]) -> frozenset[str] | None:
    """The texts, or ``None`` when there are too many to list."""
    kept = frozenset(found)
    return kept if len(kept) <= _MAX_TEXTS else None


def _loose(value: _Value) -> _Value:
    """The value without its text: something of this kind, but not which."""
    if value.kind is _Kind.DATA:
        if value in (_DECLARED, _ANSWER):
            return value
        return _FROM_CALLER if value.caller else _DATA
    return replace(value, texts=None, parts=None)


def _from_caller(value: _Value, given: Iterable[_Value]) -> _Value:
    """``value`` as one that the caller can choose, when one of ``given`` is."""
    if value.kind is not _Kind.DATA or value in _FORMS or value.name == "inner":
        return value
    return replace(value, caller=True) if any(v.caller for v in given) else value


def _join(values: Iterable[_Value]) -> _Value:
    """One value for several possible ones; what can send wins over data."""
    held = list(values)
    return _from_caller(_joined([replace(v, caller=False) for v in held]), held)


def _joined(values: Iterable[_Value]) -> _Value:
    known = list(dict.fromkeys(values))
    if not known:
        return _DATA
    if len(known) == 1:
        return known[0]
    known = [replace(value, parts=None) for value in known]
    strong = [value for value in known if value.kind is not _Kind.DATA]
    if not strong:
        if _DECLARED in known:
            return _DECLARED
        # An empty text names nothing, as ``None`` does.
        filled = [
            value
            for value in known
            if value not in (_NONE, _EMPTY) and value.texts != frozenset({""})
        ]
        if filled and (_ANSWER in known or _NEXT in known):
            known = filled
        if all(value == known[0] for value in known):
            return known[0]
        texts = [value.texts for value in known]
        if any(text is None for text in texts):
            return _DATA
        return _Value(
            texts=_texts(each for text in texts for each in text or ()),
            fixed=all(value.fixed for value in known),
        )
    if all(_is_error(value) for value in strong):
        return _Value(_Kind.CLASS, of=Exception)
    first = strong[0]
    return first if all(value == first for value in strong) else _UNKNOWN


def _names_an_override(texts: Iterable[Any] | None) -> bool:
    """Whether a header of this name makes the system run another HTTP method."""
    return any(isinstance(t, str) and _OVERRIDES.fullmatch(t) for t in texts or ())


def _is_error(value: _Value) -> bool:
    """Whether the value is an exception class, as in a table of error codes."""
    return value.kind is _Kind.CLASS and issubclass(value.of, BaseException)


def _widened(value: _Value) -> _Value:
    """The value without its texts, unless each of them is an HTTP method.

    A function that calls itself with a longer text each time (``path + "/x"``)
    would otherwise be a new case at every level, and never come to an end.
    """
    if all(text.upper() in VERBS for text in value.texts or ()):
        return value
    return replace(value, texts=None)


def _is_graphql_sender(function: Any) -> bool:
    """Whether the function is the one of the SDK that sends a GraphQL document."""
    return (
        getattr(function, "__module__", "") == "scion_sdk.transports.graphql"
        and getattr(function, "__qualname__", "") in GRAPHQL_SENDERS
    )


def _operations_read(document: str) -> bool:
    """Whether the text of a GraphQL document names one operation, a query."""
    from scion_sdk.graphql_call import graphql_operation

    judged = graphql_operation(document)
    return judged is not None and judged.reads


class _TraceLimitError(Exception):
    """The operation needs more cases than the trace may read."""


@dataclass
class _Result:
    reached: list[Reached] = field(default_factory=list)
    unresolved: list[Unresolved] = field(default_factory=list)
    returns: _Value = _DATA

    def once(self) -> None:
        """Name each request and each unknown call once, however many ways lead there."""
        self.reached = list(dict.fromkeys(self.reached))
        self.unresolved = list(dict.fromkeys(self.unresolved))


@cache
def _definition(function: Any) -> tuple[_Function, int] | None:
    """The syntax tree of ``function`` and the line its text starts on."""
    try:
        # The code object: of a wrapper Python would show the wrapped function.
        lines, start = inspect.getsourcelines(getattr(function, "__code__", function))
        tree = ast.parse(textwrap.dedent("".join(lines)))
    except (OSError, TypeError, SyntaxError, IndentationError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            return node, start
    return None


def _names_given(node: ast.expr, given: Collection[str]) -> bool:
    """Whether the keys of this mapping can come from one of ``given``."""
    if isinstance(node, ast.Name):
        return node.id in given
    if isinstance(node, ast.Dict):
        return any(
            _names_given(value if key is None else key, given)
            for key, value in zip(node.keys, node.values, strict=True)
        )
    if isinstance(node, ast.BinOp):
        parts: list[ast.expr] = [node.left, node.right]
    elif isinstance(node, ast.BoolOp):
        parts = node.values
    elif isinstance(node, ast.IfExp):
        parts = [node.body, node.orelse]
    elif isinstance(node, ast.Call):
        spread = [each.value for each in node.keywords if each.arg is None]
        parts = [*node.args, *spread]
    else:
        return False
    return any(_names_given(each, given) for each in parts)


def _open_requests(function: Any) -> list[tuple[int, str]]:
    """Calls that hand on headers or options which the caller of the operation names.

    A header can name another HTTP method, and an open keyword argument can be such
    headers or the method itself, so the stated verb does not hold for every call.
    """
    found = _definition(function)
    if found is None:
        return []
    node, start = found
    arguments = node.args
    named = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
    given = {each.arg for each in named}
    options = {arguments.kwarg.arg} if arguments.kwarg else set()
    for _ in range(_MAX_ROUNDS):
        for each in ast.walk(node):
            if isinstance(each, ast.Assign):
                kept = [t.id for t in each.targets if isinstance(t, ast.Name)]
                if _names_given(each.value, given):
                    given.update(kept)
                if _names_given(each.value, options):
                    options.update(kept)
    open_calls = []
    for each in ast.walk(node):
        if not isinstance(each, ast.Call) or not isinstance(each.func, ast.Attribute):
            continue
        for keyword in each.keywords:
            spread = keyword.arg is None and _names_given(keyword.value, options)
            headers = keyword.arg == "headers" and _names_given(
                keyword.value, given | options
            )
            if spread or headers:
                shown = f"{ast.unparse(each.func)}({ast.unparse(keyword)})"
                open_calls.append((start + each.lineno - 1, shown[:80]))
    return open_calls


def _base(node: ast.expr) -> ast.expr:
    """The object an item is taken from: ``self.pool`` in ``self.pool["a"]``."""
    while isinstance(node, ast.Subscript):
        node = node.value
    return node


@cache
def _stores(body: ast.AST) -> frozenset[str]:
    """The attribute names the body assigns, fills by an item or by ``append``."""
    found: set[str] = set()
    for node in ast.walk(body):
        held: ast.expr | None = None
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            held = node
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            held = _base(node)
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _KEEPS
        ):
            held = _base(node.func.value)
        if isinstance(held, ast.Attribute):
            found.add(held.attr)
    return frozenset(found)


def _overridden(owner: type, name: str) -> bool:
    """Whether a loaded subclass has its own ``name``: the object may be one."""
    open_classes: list[type] = list(type.__subclasses__(owner))
    seen: set[type] = set()
    while open_classes:
        klass = open_classes.pop()
        if klass in seen:
            continue
        seen.add(klass)
        if name in vars(klass):
            return True
        open_classes += type.__subclasses__(klass)
    return False


def _layers(function: Any) -> list[Any]:
    """The function and each one it wraps, the outermost first."""
    found = [function]
    while (inner := getattr(found[-1], "__wrapped__", None)) is not None:
        if any(inner is each for each in found):
            break
        found.append(inner)
    return found


def _file(function: Any) -> str:
    return str(getattr(getattr(function, "__code__", None), "co_filename", "") or "")


class _Tracer:
    """Follows functions of one connector and remembers each answer."""

    def __init__(self, package: str, *, plain_methods: bool = False) -> None:
        self._package = package
        #: Whether a method that only a text or a table has sends nothing, also of a value
        #: that the trace does not know. The tools written by hand read many of these.
        self.plain_methods = plain_methods
        self.package = package
        #: Each class of the connector that was made, with the depth of the call.
        self.constructed: list[tuple[int, type]] = []
        self._factories: dict[Any, _Value] = {}
        self._done: dict[Any, _Result] = {}
        self._open: set[Any] = set()
        #: Open functions that the function being read calls again.
        self._cut: set[Any] = set()
        #: Answers inside a cycle, with the open functions whose part they lack.
        self._partial: dict[Any, tuple[_Result, set[Any]]] = {}
        self._attributes: dict[tuple[type, str], _Value] = {}
        #: What the methods of a class store, and the classes that are being read.
        self._states: dict[type, dict[str, list[_Value]]] = {}
        self._busy: dict[type, dict[str, list[_Value]]] = {}
        #: Classes that were asked while they were being read.
        self._early: set[type] = set()
        self._answers: dict[Any, _Result] = {}
        self._cases = 0
        self._stop = 0

    def operation(
        self, function: Any, owner: type | None, bound: Mapping[str, _Value]
    ) -> _Result:
        """The requests of one operation, or unknown when it takes too many cases."""
        if function in self._answers:
            return self._answers[function]
        done, attributes = len(self._done), len(self._attributes)
        self._stop = min(self._cases + _MAX_CASES, _MAX_ALL_CASES)
        try:
            answer = self.follow(function, owner, bound, 0)
        except Exception as error:
            # Forget what it began, so no other operation builds on half an answer.
            for held, size in ((self._done, done), (self._attributes, attributes)):
                while len(held) > size:
                    held.popitem()
            self._open, self._cut, self._partial = set(), set(), {}
            self._busy, self._early = {}, set()
            line = inspect.unwrap(function).__code__.co_firstlineno
            where = (_file(function), line, function.__qualname__)
            limit = isinstance(error, _TraceLimitError)
            code = "TRACE_LIMIT" if limit else "TRACE_FAILED"
            if code == "TRACE_FAILED":
                where = (*where[:2], f"{where[2]}: {type(error).__name__}")
            answer = _Result(unresolved=[Unresolved(code, *where)])
        for line, call in _open_requests(function):
            answer.unresolved.append(
                Unresolved("CALLER_OPTIONS", _file(function), line, call)
            )
        self._answers[function] = answer
        return answer

    def made_by(self, factory: Any) -> _Value:
        """What a call of ``factory`` without arguments gives.

        A factory that keeps its client gives back a value from a place that the trace
        does not see. When it makes one class of the connector itself, it is that one.
        """
        if factory not in self._factories:
            self._stop = min(self._cases + _MAX_CASES, _MAX_ALL_CASES)
            before = len(self.constructed)
            try:
                made = self.follow(factory, None, {}, 1).returns
            except _TraceLimitError:
                self._open, self._cut, self._partial = set(), set(), {}
                made = _UNKNOWN
            if made.kind is _Kind.UNKNOWN:
                new = self.constructed[before:]
                nearest = min((depth for depth, _ in new), default=0)
                classes = {
                    klass
                    for depth, klass in new
                    if depth == nearest and _has_methods(klass)
                }
                if len(classes) == 1:
                    made = _Value(_Kind.INSTANCE, of=classes.pop())
            self._factories[factory] = made
        return self._factories[factory]

    def readable(self, function: Any) -> bool:
        """Whether the trace may follow ``function``: the connector's or the SDK's."""
        return top_package(function) in {self._package, "scion_sdk"}

    def follow(
        self, function: Any, owner: type | None, bound: Mapping[str, _Value], depth: int
    ) -> _Result:
        """The requests of ``function`` when its parameters hold ``bound``.

        A decorator is code too: each readable layer is read beside the function.
        """
        layers = _layers(function)
        answer = self._follow_one(layers[-1], owner, bound, depth)
        read = [
            self._wrapper(layer, wrapped, owner, depth)
            for layer, wrapped in pairwise(layers)
        ]
        if not any(each.reached or each.unresolved for each in read):
            return answer
        both = _Result(list(answer.reached), list(answer.unresolved), answer.returns)
        for each in read:
            both.reached += [replace(call, direct=False) for call in each.reached]
            both.unresolved += each.unresolved
        both.once()
        return both

    def _wrapper(
        self, layer: Any, wrapped: Any, owner: type | None, depth: int
    ) -> _Result:
        """What a decorator adds to the function it wraps."""
        module = str(getattr(layer, "__globals__", {}).get("__name__") or "")
        module = module or type(layer).__module__
        root = module.partition(".")[0]
        if root in {self._package, "scion_sdk"} and isinstance(layer, FunctionType):
            if module.startswith(SDK_LOCAL):
                return _Result()
            code = layer.__code__
            names = code.co_varnames[: code.co_argcount]
            bound = {name: _UNKNOWN for name in names}
            if owner is not None and names:
                bound[names[0]] = _Value(_Kind.SELF, of=owner)
            if code.co_flags & inspect.CO_VARARGS:
                extra = code.co_varnames[code.co_argcount + code.co_kwonlyargcount]
                bound[extra] = _UNKNOWN
            return self._follow_one(layer, owner, bound, depth, wrapped=wrapped)
        if is_pure_module(module) or root in WRAPPING_LIBRARIES:
            return _Result()
        place = Unresolved("LIBRARY_METHOD", _file(wrapped), 0, f"@{module}")
        return _Result(unresolved=[place])

    def _follow_one(
        self,
        function: Any,
        owner: type | None,
        bound: Mapping[str, _Value],
        depth: int,
        wrapped: Any = None,
    ) -> _Result:
        if sum(each[:2] == (function, owner) for each in self._open) >= _MAX_NESTED:
            bound = {name: _widened(value) for name, value in bound.items()}
        key = (function, owner, frozenset(bound.items()))
        if key in self._done:
            return self._done[key]
        if key in self._open:
            self._cut.add(key)
            again = _Value(_Kind.UNKNOWN, of=inspect.unwrap(function), name="again")
            return _Result(returns=again)
        if key in self._partial:
            # The open function above has read this one already and holds its part.
            answer, lacks = self._partial[key]
            self._cut |= lacks
            return answer
        parsed = _definition(function)
        place = Unresolved("NO_SOURCE", _file(function), 0, function.__qualname__)
        if parsed is None or depth > _MAX_DEPTH:
            code = "NO_SOURCE" if parsed is None else "TRACE_LIMIT"
            return _Result(unresolved=[replace(place, code=code)], returns=_UNKNOWN)
        if _is_open(function, parsed[0]):
            line = parsed[1]
            return _Result(
                unresolved=[replace(place, code="OBJECT_UNKNOWN", line=line)],
                returns=_UNKNOWN,
            )
        self._cases += 1
        if self._cases > self._stop:
            raise _TraceLimitError
        self._open.add(key)
        outer, self._cut = self._cut, set()
        frame = _Frame(self, function, owner, dict(bound), parsed[1], depth, wrapped)
        frame.run(parsed[0])
        frame.result.once()
        self._open.discard(key)
        lacks = self._cut - {key}
        self._cut = outer | lacks
        self._close(key, frame.result, lacks)
        return frame.result

    def _close(self, key: Any, answer: _Result, lacks: set[Any]) -> None:
        """Keep the answer: for good, or while a function it lacks is still open."""
        for other, (partial, missing) in list(self._partial.items()):
            if key not in missing:
                continue
            if lacks:
                self._partial[other] = (partial, missing - {key} | lacks)
            else:
                del self._partial[other]
        if lacks:
            self._partial[key] = (answer, lacks)
        else:
            self._done[key] = answer

    def attribute(self, owner: type, name: str) -> _Value:
        """What ``self.<name>`` holds: a method, a class value or an assigned one."""
        key = (owner, name)
        if key in self._attributes:
            return self._attributes[key]
        value = self._find_attribute(owner, name)
        if not self._busy:
            self._attributes[key] = value
        return value

    def _assigned(self, owner: type, name: str) -> list[_Value]:
        """Every value a method of the class stores under ``self.<name>``."""
        return self._state(owner).get(name, [])

    def _state(self, owner: type) -> dict[str, list[_Value]]:
        """What the methods of ``owner`` store on the object, by attribute.

        One attribute is often made from another, so the methods are read until the
        values hold still, starting from "nothing yet". This has its own count of
        cases: which operation asks first changes no answer.
        """
        if owner in self._states:
            return self._states[owner]
        if owner in self._busy:
            self._early.add(owner)
            return self._busy[owner]
        methods = self._storing(owner)
        outer = (self._cases, self._stop, self._early)
        self._stop, self._early = self._cases + _MAX_STATE_CASES, set()
        # A name that is stored is known to come, even before its value is.
        found: dict[str, list[_Value]] = {
            name: [_NONE] for each in methods for name in _stores(each[1][0])
        }
        still = False
        for _ in range(_MAX_ROUNDS + 1):
            self._busy[owner] = found
            size = len(self._done)
            try:
                latest = self._stored_once(owner, methods, found)
            except _TraceLimitError:
                break
            finally:
                while len(self._done) > size:
                    self._done.popitem()
            still, found = latest == found, latest
            if still:
                break
        if not still:
            found = {name: [_UNKNOWN] for name in found}
        del self._busy[owner]
        self._early.discard(owner)
        if not self._early:
            self._states[owner] = found
        self._cases, self._stop = outer[0], outer[1]
        self._early |= outer[2]
        return found

    def _storing(self, owner: type) -> list[tuple[FunctionType, tuple[_Function, int]]]:
        """The readable methods of the class that store something on the object."""
        found = []
        for klass in owner.__mro__:
            if not self.readable_class(klass):
                continue
            for method in list(vars(klass).values()):
                if isinstance(method, FunctionType):
                    parsed = _definition(inspect.unwrap(method))
                    if parsed is not None and _stores(parsed[0]):
                        found.append((method, parsed))
        return found

    def readable_class(self, klass: type) -> bool:
        """Whether the source of the class is the connector's or the SDK's."""
        return top_package(klass) in {self._package, "scion_sdk"}

    def _stored_once(
        self,
        owner: type,
        methods: Iterable[tuple[FunctionType, tuple[_Function, int]]],
        before: Mapping[str, list[_Value]],
    ) -> dict[str, list[_Value]]:
        found: dict[str, list[_Value]] = {name: [] for name in before}
        for method, (body, start) in methods:
            self._cases += 1
            frame = _Frame(self, method, owner, _self_of(method, owner), start, 1)
            for name, values in frame.stored(body).items():
                found.setdefault(name, []).extend(values)
        # ``self.x = None`` only says that the value comes later.
        return {
            name: list(dict.fromkeys(value for value in values if value != _NONE))
            for name, values in found.items()
        }

    def answers_any_name(self, owner: type, name: str) -> bool:
        """Whether code of the class decides what ``name`` gives: ``__getattr__``."""
        for hook in ("__getattribute__", "__getattr__"):
            method = inspect.getattr_static(owner, hook, None)
            if isinstance(method, FunctionType) and self.readable(method):
                known = (
                    inspect.getattr_static(owner, name, _MISSING) is not _MISSING
                    or bool(self._assigned(owner, name))
                    or name in getattr(owner, "__annotations__", {})
                )
                if hook == "__getattribute__" or not known:
                    return True
        return False

    @staticmethod
    def getter(owner: type, name: str) -> Any:
        """The function behind a property, or ``None``."""
        static = inspect.getattr_static(owner, name, None)
        if isinstance(static, property):
            return static.fget
        return static.func if isinstance(static, cached_property) else None

    def _find_attribute(self, owner: type, name: str) -> _Value:
        static = inspect.getattr_static(owner, name, None)
        if isinstance(static, staticmethod | classmethod):
            return _Value(_Kind.FUNCTION, of=static.__func__, owner=owner, name="self")
        if isinstance(static, FunctionType):
            return _Value(_Kind.FUNCTION, of=static, owner=owner, name="self")
        fields = getattr(owner, "__dataclass_fields__", None)
        fields = fields or getattr(owner, "model_fields", None) or {}
        if name in fields:
            # The class holds only the default; each object has its own value.
            return _join([self._declared(owner, name), *self._assigned(owner, name)])
        assigned = [*self._assigned(owner, name)]
        if assigned:
            if static is not None and not isinstance(static, MemberDescriptorType):
                assigned.append(_constant(static))
            return _join(assigned)
        if static is None or isinstance(static, MemberDescriptorType):
            return self._declared(owner, name)
        return _constant(static)

    @staticmethod
    def _declared(owner: type, name: str) -> _Value:
        """What the annotation of a class field says, as in a dataclass or a model."""
        try:
            hint = get_type_hints(owner).get(name)
        except (NameError, TypeError, AttributeError):
            return _UNKNOWN
        return _UNKNOWN if hint is None else _typed(hint)


_NONE = _Value(texts=frozenset())
#: A parameter the caller left out: nothing is called on it.
_ABSENT = _Value(texts=frozenset(), name="absent")
_TEXT_METHODS = frozenset(
    {
        "casefold",
        "format",
        "lower",
        "lstrip",
        "removeprefix",
        "removesuffix",
        "replace",
        "rstrip",
        "strip",
        "upper",
    }
)
#: Functions that give a text back, or its safe spelling.
_SAME_TEXT = (str, quote)


def _constant(value: Any) -> _Value:
    """The value of an object that Python already holds."""
    if value is None:
        return _NONE
    if isinstance(value, str):
        return _Value(texts=frozenset({value}), fixed=True)
    if isinstance(value, ModuleType):
        return _Value(_Kind.MODULE, of=value)
    if isinstance(value, type):
        return _Value(_Kind.CLASS, of=value)
    if isinstance(value, functools.partial):
        return _Value(_Kind.UNKNOWN)
    if isinstance(value, MethodType):
        return _Value(
            _Kind.FUNCTION, of=value.__func__, owner=type(value.__self__), name="self"
        )
    if isinstance(value, FunctionType | BuiltinFunctionType):
        return _Value(_Kind.FUNCTION, of=value)
    if isinstance(getattr(value, "__wrapped__", None), FunctionType):
        # A remembered function (``functools.lru_cache``) is the function it wraps.
        return _Value(_Kind.FUNCTION, of=value)
    if is_session_class(type(value)):
        return _session(type(value))
    if isinstance(value, Mapping | list | tuple | set | frozenset | deque):
        if isinstance(value, Mapping) and _names_an_override(value):
            return _OVERRIDE
        held = list(value.values()) if isinstance(value, Mapping) else list(value)
        fixed = isinstance(value, tuple | frozenset | MappingProxyType)
        if not held and not fixed:
            # An empty table of a module or class is there to be filled later.
            return _UNKNOWN
        return _loose(_join([_constant(each) for each in held[:_MAX_CASES]]))
    if holds_objects(type(value)):
        return _UNKNOWN
    if is_harmless(type(value)):
        return _DATA
    if callable(value) and not isinstance(value, type):
        return _Value(_Kind.FUNCTION, of=value)
    return _Value(_Kind.INSTANCE, of=type(value))


def _session(klass: type) -> _Value:
    """A session; one of the connector that sends in its own way is not known."""
    own = (
        "_init_transport",
        "_request",
        "_send",
        "_send_single_request",
        "build_request",
        "get_adapter",
        "prepare_request",
        "request",
        "send",
        "stream",
        *map(str.lower, VERBS),
    )
    for each in klass.__mro__:
        if top_package(each) in {*HTTP_LIBRARIES, "scion_sdk"}:
            break
        changed = [name for name in own if name in vars(each)]
        if any(not _hands_on(each, name) for name in changed) or _overrides(each):
            return _LIBRARY
    return _Value(_Kind.SESSION)


def _overrides(klass: type) -> bool:
    """Whether the start of a session's own class can change the method of a request."""
    if any(_names_an_override(v) for v in vars(klass).values() if isinstance(v, dict)):
        return True
    parsed = _definition(vars(klass).get("__init__"))
    for node in ast.walk(parsed[0]) if parsed else ():
        if isinstance(node, ast.Constant) and _names_an_override([node.value]):
            return True
        if isinstance(node, ast.keyword) and node.arg in {"mounts", "transport"}:
            return True
        if isinstance(node, ast.Constant) and node.value == "request":
            # A hook that sees each request before it goes out.
            return True
    return False


def _hands_on(klass: type, name: str) -> bool:
    """Whether a session's own ``request`` only adds options and sends the same request.

    It must take ``*args, **kwargs``, give exactly these to the method it replaces and
    never change the method or the address.
    """
    parsed = _definition(vars(klass)[name]) if name == "request" else None
    if parsed is None:
        return False
    body = parsed[0]
    rest, options = body.args.vararg, body.args.kwarg
    if not rest or not options or len(body.args.args) != 1 or body.args.kwonlyargs:
        return False
    sent = f"super().{name}(*{rest.arg}, **{options.arg})"
    asked = f"{options.arg}.get("
    for node in ast.walk(body):
        if isinstance(node, ast.Name) and node.id == rest.arg:
            if not isinstance(node.ctx, ast.Load):
                return False
        elif isinstance(node, ast.Subscript) and not isinstance(node.ctx, ast.Load):
            key = node.slice.value if isinstance(node.slice, ast.Constant) else "url"
            if key in {"method", "url"} or not isinstance(node.value, ast.Name):
                return False
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if ast.unparse(node) != sent and not ast.unparse(node).startswith(asked):
                return False
        elif (
            isinstance(node, ast.Name)
            and node.id == options.arg
            and not isinstance(node.ctx, ast.Load)
        ):
            return False
    return True


def _sends_otherwise(value: _Value) -> bool:
    """Whether this adapter or transport can send another request than it is given."""
    if value.kind is _Kind.INSTANCE:
        return not _passes_on(value.of)
    return value.kind is not _Kind.DATA


def _only_signs(value: _Value) -> bool:
    """Whether a sign-in adds itself to a request and leaves its method as it is."""
    if value.kind is not _Kind.INSTANCE:
        return value.kind is _Kind.DATA
    for each in value.of.__mro__:
        if top_package(each) in {*HTTP_LIBRARIES, "scion_sdk"} or each is object:
            return True
        for held in vars(each).values():
            parsed = _definition(held) if isinstance(held, FunctionType) else None
            for node in ast.walk(parsed[0]) if parsed else ():
                changes = isinstance(node, ast.Attribute) and (
                    node.attr in {"prepare", "prepare_method"}
                    or (node.attr == "method" and isinstance(node.ctx, ast.Store))
                )
                named = isinstance(node, ast.Constant) and _names_an_override(
                    [node.value]
                )
                if changes or named or ast.unparse(node) == "setattr":
                    return False
    return True


def _passes_on(klass: type) -> bool:
    """Whether an adapter or a transport sends the request that it was given, unchanged."""
    for each in klass.__mro__:
        if top_package(each) in {*HTTP_LIBRARIES, "scion_sdk"}:
            return each is not object
        if {"add_headers", "request_url"} & vars(each).keys():
            return False
        for name in ("send", "handle_request", "handle_async_request"):
            if name in vars(each) and not _passes_on_in(vars(each)[name], name):
                return False
    return False


def _passes_on_in(function: Any, name: str) -> bool:
    """The same of one method: it reads the request and gives it to the library."""
    parsed = _definition(function)
    if parsed is None or len(parsed[0].args.args) < 2:
        return False
    request = parsed[0].args.args[1].arg
    handed = 0
    for node in ast.walk(parsed[0]):
        if isinstance(node, ast.Attribute | ast.Subscript | ast.Name):
            root = re.split(r"[.\[]", ast.unparse(node), maxsplit=1)[0]
            if root == request and not isinstance(node.ctx, ast.Load):
                return False
        elif isinstance(node, ast.Call):
            called = ast.unparse(node.func)
            given = [*node.args, *(each.value for each in node.keywords)]
            if called == f"super().{name}":
                if not node.args or ast.unparse(node.args[0]) != request:
                    return False
                handed += 1
                given = given[1:]
            elif called.rpartition(".")[2] in _SENDS_OR_CHANGES:
                return False
            if any(isinstance(n, ast.Name) and n.id == request for n in given):
                # Another function could change it.
                return False
            reads = called.endswith(".get") or called.startswith(f"{request}.url.")
            if called.partition(".")[0] == request and not reads:
                return False
        elif (
            isinstance(node, ast.Assign | ast.AnnAssign | ast.NamedExpr)
            and isinstance(node.value, ast.Name)
            and node.value.id == request
        ):
            return False
    return handed > 0


#: Calls that send another request or change the one that a method was given.
_SENDS_OR_CHANGES = frozenset(
    {"Request", "request", "send", "setattr", "stream", "urlopen"}
    | {verb.lower() for verb in VERBS if verb != "GET"}
)
_MISSING = object()
#: Annotations that say nothing about what the value can do.
_ANYTHING = (Any, object, type, Callable, typing.Callable)


def _is_open(function: Any, body: ast.AST) -> bool:
    """Whether another class fills in the function: a protocol or an abstract method."""
    if getattr(function, "__isabstractmethod__", False):
        return True
    if not isinstance(body, ast.FunctionDef | ast.AsyncFunctionDef):
        return False
    statements = body.body
    if ast.get_docstring(body, clean=False) is not None:
        statements = statements[1:]
    if len(statements) != 1:
        return False
    only = statements[0]
    if isinstance(only, ast.Expr) and isinstance(only.value, ast.Constant):
        return only.value.value is Ellipsis
    return isinstance(only, ast.Raise) and "NotImplementedError" in ast.unparse(only)


def _typed(hint: Any) -> _Value:
    """What a resolved annotation can hold; one part that can send decides."""
    if any(hint is each for each in _ANYTHING):
        return _UNKNOWN
    parts = [part for part in get_args(hint) if part is not type(None)]
    if parts and not isinstance(hint, type):
        return _join([_typed(part) for part in parts])
    if not isinstance(hint, type):
        return _DATA if hint in (None, Ellipsis) else _UNKNOWN
    if is_session_class(hint):
        return _session(hint)
    if holds_objects(hint):
        return _UNKNOWN
    return _Value(_Kind.INSTANCE, of=hint) if _has_methods(hint) else _DATA


def _has_methods(klass: type) -> bool:
    """Whether a method of the class may send: a record of our own code may too."""
    if not is_harmless(klass):
        return True
    if top_package(klass) in {"builtins", ""} or issubclass(
        klass, BaseException | enum.Enum
    ):
        return False
    # A record without methods can still hold a client in a field.
    return top_package(klass) not in {*sys.stdlib_module_names, *VALUE_LIBRARIES}


def _returned(function: Any) -> _Value:
    """What the declared return type of a function the trace does not enter can hold."""
    if not isinstance(inspect.unwrap(function), FunctionType):
        return _DATA
    try:
        hint = get_type_hints(inspect.unwrap(function)).get("return", _MISSING)
    except (NameError, TypeError, AttributeError):
        hint = _MISSING
    if any(hint is each for each in (_MISSING, *_ANYTHING)):
        plain = top_package(function) in sys.stdlib_module_names
        return _DATA if plain else _UNKNOWN
    value = _typed(hint)
    # A container of open values holds settings; a client is named as one.
    return value if value.kind in (_Kind.SESSION, _Kind.INSTANCE) else _DATA


def _self_of(function: Any, owner: type) -> dict[str, _Value]:
    """The binding of the first parameter of a method."""
    names = list(inspect.unwrap(function).__code__.co_varnames)
    return {names[0]: _Value(_Kind.SELF, of=owner)} if names else {}


def _annotated(annotation: ast.expr | None, scope: Mapping[str, Any]) -> _Value:
    """What a parameter annotation says; a class the trace knows, else data or unknown."""
    if annotation is None:
        return _UNKNOWN
    names = [node for node in ast.walk(annotation) if isinstance(node, ast.Name)]
    texts = [
        node.value
        for node in ast.walk(annotation)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    dotted = [ast.unparse(annotation), *texts, *(name.id for name in names)]
    for text in dotted:
        first = text.split(".")[0]
        resolved: Any = scope.get(first, getattr(builtins, first, None))
        for part in text.split(".")[1:]:
            resolved = getattr(resolved, part, None)
        if any(resolved is each for each in _ANYTHING):
            return _UNKNOWN
        if isinstance(resolved, type) and is_session_class(resolved):
            return _session(resolved)
        if isinstance(resolved, type) and holds_objects(resolved):
            return _UNKNOWN
        if isinstance(resolved, type) and _has_methods(resolved):
            return _Value(_Kind.INSTANCE, of=resolved)
    known = {**vars(builtins), **scope}
    if names and all(name.id in known for name in names):
        return _DATA
    return _UNKNOWN


class _Frame:
    """One function body with what its names hold."""

    def __init__(
        self,
        tracer: _Tracer,
        function: Any,
        owner: type | None,
        bound: dict[str, _Value],
        start: int,
        depth: int,
        wrapped: Any = None,
    ) -> None:
        self._tracer = tracer
        self._wrapped = wrapped
        self._function = inspect.unwrap(function) if wrapped is None else function
        self._owner = owner
        self._names = bound
        self._start = start
        self._depth = depth
        self._calls: dict[int, _Value] = {}
        #: How many inner functions are being read.
        self._inner = 0
        self._stored: dict[str, list[_Value]] = {}
        self._returned: list[_Value] = []
        self._scope: Mapping[str, Any] = getattr(self._function, "__globals__", {})
        self.result = _Result()

    # -- the body -------------------------------------------------------------

    def run(self, node: _Function) -> None:
        """Read the whole function."""
        self._parameters(node)
        if isinstance(node, ast.Lambda):
            self._returned.append(self.value(node.body))
        else:
            self._statements(node.body)
        # What the function gives back from a call of itself is one of the others.
        again = _Value(_Kind.UNKNOWN, of=self._function, name="again")
        others = [value for value in self._returned if value != again]
        self.result.returns = _join(others or self._returned)

    def stored(self, node: _Function) -> dict[str, list[_Value]]:
        """The values the body stores on ``self``, by attribute."""
        self.run(node)
        return self._stored

    def _parameters(self, node: _Function) -> None:
        arguments = node.args
        plain = [*arguments.posonlyargs, *arguments.args]
        defaults = dict(
            zip(
                [a.arg for a in reversed(plain)],
                reversed(arguments.defaults),
                strict=False,
            )
        )
        for argument, default in zip(
            arguments.kwonlyargs, arguments.kw_defaults, strict=True
        ):
            if default is not None:
                defaults[argument.arg] = default
        for argument in [*plain, *arguments.kwonlyargs]:
            if argument.arg in self._names:
                continue
            if argument.arg in defaults:
                default_value = self.value(defaults[argument.arg])
                if self._depth == 0 and default_value.kind is _Kind.DATA:
                    # The default of an operation is only what its caller left out.
                    absent = default_value == _NONE
                    default_value = _ABSENT if absent else _FROM_CALLER
                    default_value = replace(default_value, caller=True)
                self._names[argument.arg] = (
                    _ABSENT if default_value == _NONE else default_value
                )
            elif self._depth == 0:
                # A caller of the operation gives plain values.
                self._names[argument.arg] = _FROM_CALLER
            else:
                self._names[argument.arg] = _annotated(argument.annotation, self._scope)
        for extra in (arguments.vararg, arguments.kwarg):
            if extra is not None:
                self._names.setdefault(
                    extra.arg, _DATA if self._depth else _FROM_CALLER
                )

    def _statements(self, body: Sequence[ast.stmt]) -> None:
        for statement in body:
            self._statement(statement)

    def _statement(self, node: ast.stmt) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            self._nested(node)
        elif isinstance(node, ast.Assign):
            value = self.value(node.value)
            for target in node.targets:
                self._bind(target, value)
        elif isinstance(node, ast.AnnAssign):
            if node.value is not None:
                self._bind(node.target, self.value(node.value))
        elif isinstance(node, ast.AugAssign):
            self._bind(node.target, self._added(node))
        elif isinstance(node, ast.Return):
            if node.value is not None:
                self._returned.append(self.value(node.value))
        elif isinstance(node, ast.For | ast.AsyncFor):
            given = self.value(node.iter)
            entries = self._special(node, given, *_ENTRIES)
            self._repeat(node, given if entries is None else entries)
        elif isinstance(node, ast.While):
            self._repeat(node, None)
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if isinstance(target, ast.Subscript):
                    self._special(node, self.value(target.value), "__delitem__")
        elif isinstance(node, ast.With | ast.AsyncWith):
            for item in node.items:
                value = self.value(item.context_expr)
                entered = self._special(node, value, "__enter__", "__aenter__")
                self._special(node, value, "__exit__", "__aexit__")
                if item.optional_vars is not None:
                    self._bind(
                        item.optional_vars, value if entered is None else entered
                    )
            self._statements(node.body)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            self._import(node)
        elif isinstance(node, ast.ClassDef):
            self._names[node.name] = _DATA
        elif isinstance(node, ast.Assert):
            self._truth(node.test)
            if node.msg is not None:
                self.value(node.msg)
        elif isinstance(node, ast.If):
            self._truth(node.test)
            taken = self._decided(node.test)
            if taken is not False:
                self._statements(node.body)
            if taken is not True:
                self._statements(node.orelse)
        else:
            self._others(node)

    def _decided(self, test: ast.expr) -> bool | None:
        """Whether the comparison of a literal text holds, or ``None``.

        ``self._call("GET", path)`` never takes the other branch of
        ``if verb == "GET"``. Only a local name that holds one literal counts. An
        inner function can run after its names have changed, so nothing is decided
        there.
        """
        if self._inner or not isinstance(test, ast.Compare) or len(test.ops) != 1:
            return None
        base, change = test.left, str
        if (
            isinstance(base, ast.Call)
            and isinstance(base.func, ast.Attribute)
            and base.func.attr in {"lower", "upper"}
            and not base.args
        ):
            change = getattr(str, base.func.attr)
            base = base.func.value
        if not isinstance(base, ast.Name) or base.id not in self._names:
            return None
        held = self._names[base.id]
        operator, other = test.ops[0], test.comparators[0]
        if isinstance(operator, ast.In | ast.NotIn):
            entries = getattr(other, "elts", None)
        elif isinstance(operator, ast.Eq | ast.NotEq):
            entries = [other]
        else:
            return None
        if entries is None or not held.literal or not held.texts:
            return None
        if not all(isinstance(entry, ast.Constant) for entry in entries):
            return None
        (text,) = held.texts
        equal = change(text) in [entry.value for entry in entries]
        return equal is isinstance(operator, ast.In | ast.Eq)

    def _repeat(self, node: ast.For | ast.AsyncFor | ast.While, each: Any) -> None:
        """Read a loop until its names hold still: its end leads to its start."""
        for _ in range(_MAX_ROUNDS):
            before = dict(self._names)
            if isinstance(node, ast.While):
                self._truth(node.test)
            else:
                self._bind(node.target, each)
            self._statements(node.body)
            if self._names == before:
                break
            for part in ast.walk(node):
                self._calls.pop(id(part), None)
        else:
            self._unknown(node, "TRACE_LIMIT")
        self._statements(node.orelse)

    def _special(self, node: ast.AST, held: _Value, *names: str) -> _Value | None:
        """The special methods Python calls on an object, or ``None`` without one."""
        if held.kind not in _OBJECTS or not self._tracer.readable(held.of):
            return None
        found = []
        for name in names:
            method = inspect.getattr_static(held.of, name, None)
            if (
                isinstance(method, FunctionType)
                and self._tracer.readable(method)
                and _file(method) != "<string>"
            ):
                called = _Value(_Kind.FUNCTION, of=method, owner=held.of, name="self")
                found.append(self._function_call(node, called, [], {}, lost=_DATA))
        return _join(found) if found else None

    def _added(self, node: ast.AugAssign) -> _Value:
        read = ast.copy_location(
            ast.BinOp(left=_loaded(node.target), op=node.op, right=node.value), node
        )
        return self._value_BinOp(read)

    def _others(self, node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self.value(child)
            elif isinstance(child, ast.stmt):
                self._statement(child)
            else:
                if isinstance(child, ast.ExceptHandler) and child.name:
                    self._names[child.name] = _CAUGHT
                for captured in _captures(child):
                    self._names[captured] = _DATA
                self._others(child)

    def _nested(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda
    ) -> None:
        """An inner function is read where it stands; it is there to be called."""
        kept, returned = dict(self._names), self._returned
        self._returned = []
        arguments = node.args
        inner = [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        for argument in [*inner, arguments.vararg, arguments.kwarg]:
            if argument is not None:
                self._names[argument.arg] = _DATA
        if isinstance(node, ast.Lambda):
            self._returned.append(self.value(node.body))
        else:
            self._inner += 1
            self._statements(node.body)
            self._inner -= 1
        value = _join(self._returned)
        self._names, self._returned = kept, returned
        for part in ast.walk(node):
            if isinstance(part, ast.Nonlocal | ast.Global):
                for name in part.names:
                    self._names[name] = _UNKNOWN
        if not isinstance(node, ast.Lambda):
            self._names[node.name] = replace(value, name="inner")

    def _import(self, node: ast.Import | ast.ImportFrom) -> None:
        """A name imported inside the body, when its module is already loaded."""
        for alias in node.names:
            name = (alias.asname or alias.name).split(".")[0]
            if isinstance(node, ast.Import):
                loaded: Any = sys.modules.get(alias.name if alias.asname else name)
            else:
                module = node.module or ""
                if node.level:
                    package = str(self._scope.get("__package__") or "")
                    parts = package.split(".")[
                        : len(package.split(".")) - node.level + 1
                    ]
                    module = ".".join([*parts, *([module] if module else [])])
                source = sys.modules.get(module)
                loaded = getattr(source, alias.name, None) or sys.modules.get(
                    f"{module}.{alias.name}"
                )
            self._names[name] = _UNKNOWN if loaded is None else _constant(loaded)

    def _bind(self, target: ast.expr, value: _Value) -> None:
        if isinstance(target, ast.Name):
            before = self._names.get(target.id)
            self._names[target.id] = value if before is None else _join([before, value])
        elif (
            isinstance(target, ast.Tuple)
            and value.parts is not None
            and len(value.parts) == len(target.elts)
            and not any(isinstance(part, ast.Starred) for part in target.elts)
        ):
            for part, held in zip(target.elts, value.parts, strict=True):
                self._bind(part, held)
        elif isinstance(target, ast.Tuple | ast.List):
            self._special(target, value, *_ENTRIES)
            for part in target.elts:
                inner = part.value if isinstance(part, ast.Starred) else part
                self._bind(inner, _loose(value))
        elif isinstance(target, ast.Subscript):
            if _names_an_override(self.value(target.slice).texts):
                value = _OVERRIDE
            held = self.value(target.value)
            self._special(target, held, "__setitem__")
            self._keep(_base(target), value)
        elif isinstance(target, ast.Attribute):
            self._bind_attribute(target, value)
        else:
            self._others(target)

    def _bind_attribute(self, target: ast.Attribute, value: _Value) -> None:
        held = self.value(target.value)
        if held.kind is _Kind.SELF:
            self._stored.setdefault(target.attr, []).append(value)
            static = inspect.getattr_static(held.of, target.attr, None)
            setter = static.fset if isinstance(static, property) else None
            if isinstance(setter, FunctionType):
                method = _Value(_Kind.FUNCTION, of=setter, owner=held.of, name="self")
                self._function_call(target, method, [value], {})
        elif held.kind is _Kind.INSTANCE and value == _NONE:
            # Taking a value away sends nothing; a property is code.
            static = inspect.getattr_static(held.of, target.attr, None)
            if hasattr(type(static), "__set__") and not isinstance(
                static, MemberDescriptorType
            ):
                self._unknown(target, "OBJECT_UNKNOWN")
        elif (
            (held.kind is _Kind.INSTANCE and not _plain_field(held, target.attr, value))
            or held == _REQUEST
            or (held.kind is _Kind.SESSION and target.attr not in SESSION_DATA)
        ):
            self._unknown(target, "OBJECT_UNKNOWN")
            if held.kind is _Kind.SESSION:
                self._keep(_base(target.value), _UNKNOWN)
        elif target.attr == "base_url" and _starts_with_the_caller(value):
            self._unknown(target, "ADDRESS_OPEN")
        elif value.kind is not _Kind.DATA:
            self._keep(_base(target.value), value)

    @staticmethod
    def _followed_page(held: _Value, key: ast.expr | None) -> _Value | None:
        """What a key of an answer holds: the address of the next page, or more of it."""
        if held == _NEXT:
            return _NEXT
        if held != _ANSWER:
            return None
        text = key.value if isinstance(key, ast.Constant) else None
        return _NEXT if isinstance(text, str) and "next" in text.casefold() else _ANSWER

    def _keep(self, holder: ast.expr, value: _Value) -> None:
        """``holder`` now also holds ``value``."""
        if isinstance(holder, ast.Name):
            self._names[holder.id] = _join([self.value(holder), _loose(value)])
        elif isinstance(holder, ast.Attribute):
            if self.value(holder.value).kind is _Kind.SELF:
                self._stored.setdefault(holder.attr, []).append(_loose(value))
            elif value.kind is not _Kind.DATA:
                self._keep(_base(holder.value), value)

    # -- expressions ----------------------------------------------------------

    def value(self, node: ast.expr) -> _Value:
        """What ``node`` holds; every call inside it is followed once."""
        handler = getattr(self, f"_value_{type(node).__name__}", None)
        if handler is not None:
            answer: _Value = handler(node)
            return answer
        self._others(node)
        return _DATA

    def _value_Constant(self, node: ast.Constant) -> _Value:
        if node.value is None:
            return _NONE
        if not isinstance(node.value, str):
            return _DATA
        return replace(_constant(node.value), literal=True)

    def _written(self, node: ast.expr) -> frozenset[str]:
        """The texts of ``node``, or its own source in braces where it is unknown."""
        return self._spelled(node)[0]

    def _spelled(self, node: ast.expr) -> tuple[frozenset[str], bool]:
        """What :meth:`_written` gives, and whether each text is the whole truth."""
        value = self.value(node)
        # Python would call ``__str__`` here.
        self._special(node, value, "__str__", "__format__", "__repr__")
        mark = _CALLERS if value.caller else ""
        hole = "{" + ast.unparse(node)[:60] + mark + "}"
        if not value.texts:
            return frozenset({hole}), False
        # The caller can put something else in the place of the known texts.
        return value.texts | ({hole} if mark else set()), value.fixed and not mark

    def _value_JoinedStr(self, node: ast.JoinedStr) -> _Value:
        texts: frozenset[str] | None = frozenset({""})
        fixed = True
        for part in node.values:
            if isinstance(part, ast.Constant):
                found: frozenset[str] = frozenset({str(part.value)})
            elif isinstance(part, ast.FormattedValue):
                found, known = self._spelled(part.value)
                plain = part.conversion == -1 and part.format_spec is None
                fixed = fixed and known and plain
            else:
                return _UNKNOWN
            texts = texts and _texts(a + b for a in texts for b in found)
        if texts is None:
            holes = [p.value for p in node.values if isinstance(p, ast.FormattedValue)]
            return _from_caller(_DATA, [self.value(hole) for hole in holes])
        return _Value(texts=texts, fixed=fixed)

    def _value_BinOp(self, node: ast.BinOp) -> _Value:
        left, right = self.value(node.left), self.value(node.right)
        self._special(node, left, *_left_methods(node.op))
        self._special(node, right, *_right_methods(node.op))
        strong = [each for each in (left, right) if each.kind is not _Kind.DATA]
        if strong:
            return _UNKNOWN
        if not isinstance(node.op, ast.Add) or left.texts is right.texts is None:
            return _from_caller(_DATA, (left, right))
        before, whole = self._spelled(node.left)
        after, too = self._spelled(node.right)
        texts = _texts(a + b for a in before for b in after)
        if texts is None:
            return _from_caller(_DATA, (left, right))
        return _Value(texts=texts, fixed=whole and too)

    def _truth(self, node: ast.expr) -> _Value:
        """What ``node`` holds where Python asks whether it is true."""
        value = self.value(node)
        self._special(node, value, "__bool__", "__len__")
        return value

    def _items(self, node: ast.expr) -> _Value:
        """What ``node`` holds where Python reads its entries one by one."""
        value = self.value(node)
        entries = self._special(node, value, *_ENTRIES)
        return value if entries is None else entries

    def _value_UnaryOp(self, node: ast.UnaryOp) -> _Value:
        if isinstance(node.op, ast.Not):
            self._truth(node.operand)
        else:
            value = self.value(node.operand)
            self._special(node, value, "__neg__", "__pos__", "__invert__")
        return _DATA

    def _value_Yield(self, node: ast.Yield) -> _Value:
        if node.value is not None:
            self._returned.append(self.value(node.value))
        return _UNKNOWN

    def _value_YieldFrom(self, node: ast.YieldFrom) -> _Value:
        self._returned.append(self._items(node.value))
        return _UNKNOWN

    def _value_Compare(self, node: ast.Compare) -> _Value:
        for part in (node.left, *node.comparators):
            self._special(node, self.value(part), *_COMPARES)
        return _DATA

    def _value_Name(self, node: ast.Name) -> _Value:
        if node.id in self._names:
            return self._names[node.id]
        if node.id in self._closure:
            found = self._closure[node.id]
            if self._wrapped is not None and found is self._wrapped:
                # The wrapped function is read by itself.
                return _Value(name="wrapped")
            return _constant(found)
        if node.id in self._scope:
            return _constant(self._scope[node.id])
        if hasattr(builtins, node.id):
            return _constant(getattr(builtins, node.id))
        return _UNKNOWN

    @cached_property
    def _closure(self) -> dict[str, Any]:
        function = self._function
        cells = getattr(function, "__closure__", None) or ()
        found = {}
        for name, cell in zip(function.__code__.co_freevars, cells, strict=False):
            try:
                found[name] = cell.cell_contents
            except ValueError:
                continue
        return found

    def _value_Attribute(self, node: ast.Attribute) -> _Value:
        base = self.value(node.value)
        if base == _NONE:
            # Only a placeholder: the object is set somewhere the trace does not see.
            return _UNKNOWN
        if base.kind in (_Kind.SELF, _Kind.INSTANCE):
            return self._member(base, node)
        if base.kind is _Kind.SUPER:
            return self._inherited(base, node.attr)
        if base.kind is _Kind.SESSION:
            if node.attr in SESSION_DATA:
                return _DATA
            return _Value(_Kind.SEND, name=node.attr)
        if base.kind in (_Kind.MODULE, _Kind.CLASS):
            found = getattr(base.of, node.attr, None)
            if found is None:
                loaded = sys.modules.get(
                    f"{getattr(base.of, '__name__', '')}.{node.attr}"
                )
                return _UNKNOWN if loaded is None else _constant(loaded)
            root = str(getattr(base.of, "__name__", "")).partition(".")[0]
            if inspect.isbuiltin(found) and root in VALUE_LIBRARIES:
                # Compiled code does not always name its own package.
                return _LOCAL
            return _constant(found)
        if base.kind is _Kind.BUILDER:
            return _further(base, node.attr)
        if base in (_DECLARED, _ANSWER):
            return base
        return base if base.kind is _Kind.UNKNOWN else _from_caller(_DATA, [base])

    def _member(self, base: _Value, node: ast.Attribute) -> _Value:
        if is_request_builder(base.of):
            return _Value(_Kind.BUILDER, texts=frozenset({f"/{node.attr}"}))
        if not self._tracer.readable(base.of):
            if is_harmless(base.of):
                return _DATA
            sends = generated_request(base.of, node.attr)
            if sends is None:
                return _LIBRARY
            named = (*sends, node.attr)
            return _Value(_Kind.SEND, of=named, owner=base.of, name="generated")
        local = str(base.of.__module__).startswith(SDK_LOCAL)
        if (
            not local
            and base.kind is _Kind.INSTANCE
            and _overridden(base.of, node.attr)
        ):
            return _UNKNOWN
        getter = self._tracer.getter(base.of, node.attr)
        if getter is not None:
            method = _Value(_Kind.FUNCTION, of=getter, owner=base.of, name="self")
            return self._function_call(node, method, [], {})
        if self._tracer.answers_any_name(base.of, node.attr):
            return self._unknown(node, "OBJECT_UNKNOWN")
        value = self._tracer.attribute(base.of, node.attr)
        if value.kind is _Kind.FUNCTION and value.name == "self":
            return replace(value, owner=base.of)
        # An open part of the SDK's own sign-in and settings sends nothing else.
        return _LOCAL if local and value.kind is _Kind.UNKNOWN else value

    def _inherited(self, base: _Value, name: str) -> _Value:
        after = self._owner.__mro__ if self._owner else ()
        defined = str(self._function.__qualname__).rpartition(".")[0]
        names = [klass.__qualname__ for klass in after]
        start = names.index(defined) + 1 if defined in names else 1
        for klass in after[start:]:
            if name in vars(klass):
                found = vars(klass)[name]
                function = getattr(found, "__func__", found)
                if isinstance(function, FunctionType):
                    return _Value(
                        _Kind.FUNCTION, of=function, owner=self._owner, name="self"
                    )
                return _DATA if is_harmless(klass) else _UNKNOWN
        return _UNKNOWN

    def _value_Await(self, node: ast.Await) -> _Value:
        return self.value(node.value)

    def _value_Starred(self, node: ast.Starred) -> _Value:
        return self._items(node.value)

    def _value_NamedExpr(self, node: ast.NamedExpr) -> _Value:
        value = self.value(node.value)
        self._bind(node.target, value)
        return value

    def _value_IfExp(self, node: ast.IfExp) -> _Value:
        self._truth(node.test)
        return _join([self.value(node.body), self.value(node.orelse)])

    def _value_BoolOp(self, node: ast.BoolOp) -> _Value:
        found: list[_Value] = []
        for part in node.values:
            value = self._truth(part)
            if isinstance(node.op, ast.Or) and value.kind is _Kind.DATA and value.texts:
                if all(value.texts):
                    # A text is true, so what follows ``or`` is never taken.
                    return _join([*found, value])
                if part is not node.values[-1]:
                    kept = frozenset(filter(None, value.texts))
                    value = _Value(texts=kept, caller=value.caller)
            found.append(value)
        return _join(found)

    def _value_Subscript(self, node: ast.Subscript) -> _Value:
        self.value(node.slice)
        base = self.value(node.value)
        page = self._followed_page(base, node.slice)
        if page is not None:
            return page
        item = self._special(node, base, "__getitem__")
        return _loose(base) if item is None else item

    def _value_Dict(self, node: ast.Dict) -> _Value:
        if not node.keys:
            return _EMPTY
        for key, held in zip(node.keys, node.values, strict=True):
            if key is None:
                self._special(held, self.value(held), "keys", "__getitem__")
            elif _names_an_override(self.value(key).texts):
                return _OVERRIDE
        return _loose(_join([self.value(item) for item in node.values]))

    def _value_List(self, node: ast.List) -> _Value:
        return self._elements(node.elts) if node.elts else _EMPTY

    def _value_Tuple(self, node: ast.Tuple) -> _Value:
        whole = self._elements(node.elts)
        if whole == _OVERRIDE or any(
            isinstance(element, ast.Starred) for element in node.elts
        ):
            return whole
        return replace(whole, parts=tuple(self.value(each) for each in node.elts))

    def _value_Set(self, node: ast.Set) -> _Value:
        return self._elements(node.elts)

    def _elements(self, elements: Sequence[ast.expr]) -> _Value:
        if elements and _names_an_override(self.value(elements[0]).texts):
            # A header as a pair: its name, then its value.
            return _OVERRIDE
        # The texts of the elements stay, so ``for verb in ("PUT", "POST")`` is known.
        return _join([self.value(element) for element in elements])

    def _value_Lambda(self, node: ast.Lambda) -> _Value:
        self._nested(node)
        return _DATA

    def _comprehension(self, node: Any, *results: ast.expr) -> _Value:
        for part in node.generators:
            self._bind(part.target, _loose(self._items(part.iter)))
            for condition in part.ifs:
                self._truth(condition)
        return _loose(_join([self.value(r) for r in results]))

    def _value_ListComp(self, node: ast.ListComp) -> _Value:
        return self._comprehension(node, node.elt)

    def _value_SetComp(self, node: ast.SetComp) -> _Value:
        return self._comprehension(node, node.elt)

    def _value_GeneratorExp(self, node: ast.GeneratorExp) -> _Value:
        return self._comprehension(node, node.elt)

    def _value_DictComp(self, node: ast.DictComp) -> _Value:
        return self._comprehension(node, node.key, node.value)

    # -- calls ----------------------------------------------------------------

    def _value_Call(self, node: ast.Call) -> _Value:
        if id(node) not in self._calls:
            self._calls[id(node)] = _DATA
            self._calls[id(node)] = self._call(node)
        return self._calls[id(node)]

    def _call(self, node: ast.Call) -> _Value:
        if isinstance(node.func, ast.Name) and node.func.id == "super":
            return _Value(_Kind.SUPER)
        if changes_a_file(node) and not self._sends_graphql(node.func):
            # The request only reads, and the operation still changes this machine.
            self._unknown(node, "LOCAL_CHANGE")
        if isinstance(node.func, ast.Attribute):
            held, name = self.value(node.func.value), node.func.attr
            if (
                self._tracer.plain_methods
                and held.kind is _Kind.UNKNOWN
                and (name in _TEXT_ONLY or name in _TABLE_ONLY)
            ):
                for given in (*node.args, *(each.value for each in node.keywords)):
                    self.value(given)
                return _DATA if name in _TEXT_ONLY else _UNKNOWN
            if held == _ANSWER and name in _KEEPS:
                # Something else is put into the answer, perhaps from the caller.
                self._keep(_base(node.func.value), _DATA)
            elif held == _ANSWER and name in _READS_ANSWER:
                page = self._followed_page(held, node.args[0] if node.args else None)
                others = [self.value(each) for each in node.args[1:]]
                return _join([page or held, *others])
            elif held == _NEXT and name in _STRIPS:
                return _join([held, *(self.value(each) for each in node.args[1:])])
            if held.kind is _Kind.DATA and held.texts and name in _TEXT_METHODS:
                changed = self._changed_text(node, held.texts, name)
                return _from_caller(changed, [held])
            if name == "get" and _is_error(held):
                # A table of exception classes gives one of them.
                return _join([held, *(self.value(each) for each in node.args[1:])])
        callee = self.value(node.func)
        if callee.of in _SAME_TEXT and node.args:
            same = self.value(node.args[0])
            if same.kind is _Kind.DATA and same.texts:
                for other in (*node.args[1:], *(k.value for k in node.keywords)):
                    self.value(other)
                return _Value(texts=same.texts, caller=same.caller)
        if callee.of is getattr and len(node.args) in (2, 3):
            chosen = node.args[1]
            if isinstance(chosen, ast.Constant) and isinstance(chosen.value, str):
                return self._named_attribute(node, chosen.value)
            names = self.value(chosen).texts
            if names:
                # ``getattr(session, method)`` with a method from the caller's text.
                return _join(
                    [self._named_attribute(node, each) for each in sorted(names)]
                )
        positional: list[Any] = []
        lost: list[Any] = []
        for argument in node.args:
            value = self.value(argument)
            if isinstance(argument, ast.Starred) or lost:
                # Nobody knows which parameter these values reach.
                lost.append(_loose(value))
            else:
                positional.append(value)
        named = {}
        for keyword in node.keywords:
            value = self.value(keyword.value)
            if keyword.arg is None:
                lost.append(_loose(value))
            else:
                named[keyword.arg] = value
        answer = self._apply(
            node, callee, positional, named, lost=_join(lost) if lost else None
        )
        if callee.kind is _Kind.FUNCTION and self._tracer.readable(callee.of):
            # The function was read: what it gives back says whose value it is.
            return answer
        sources = [*positional, *named.values(), *lost]
        if isinstance(node.func, ast.Attribute):
            sources.append(self.value(node.func.value))
        return _from_caller(answer, sources)

    def _changed_text(self, node: ast.Call, texts: frozenset[str], name: str) -> _Value:
        """``"/a/{}".format(x)`` and ``path.strip("/")``: a text made from texts."""
        if name == "format":
            given: dict[str, ast.expr] = {
                str(place): each for place, each in enumerate(node.args)
            }
            given |= {k.arg: k.value for k in node.keywords if k.arg}
            found: frozenset[str] | None = texts
            for place, each in given.items():
                written = self._written(each)
                found = found and _texts(
                    _filled(text, place, part) for text in found for part in written
                )
            return _Value(texts=found)
        parts = [self.value(each).texts for each in node.args]
        if name == "replace" and len(node.args) == 2 and not parts[1]:
            # ``"/a/{id}".replace("{id}", str(x))``: the unknown part keeps its name.
            parts[1] = self._written(node.args[1])
        if node.keywords or any(not part or len(part) != 1 for part in parts):
            mine = any(_CALLERS in text for text in texts)
            return replace(_DATA, caller=mine)
        change = getattr(str, name)
        arguments = [next(iter(part or ())) for part in parts]
        return _Value(texts=_texts(change(text, *arguments) for text in texts))

    def _named_attribute(self, node: ast.Call, name: str) -> _Value:
        """``getattr(value, "name", default)`` is the attribute, or the default."""
        read = ast.copy_location(
            ast.Attribute(value=node.args[0], attr=name, ctx=ast.Load()), node
        )
        found = self._value_Attribute(read)
        others = [self.value(default) for default in node.args[2:]]
        # ``None`` in the class only says that the object comes later.
        held = _UNKNOWN if found == _NONE else found
        return _join([held, *(value for value in others if value != _NONE)])

    def _apply(
        self,
        node: ast.AST,
        callee: _Value,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None = None,
    ) -> _Value:
        """Call ``callee``; ``lost`` stands for values whose place is not known."""
        if callee.given is not None:
            before, later = callee.given
            positional = [*before, *positional]
            named = {**dict(later), **named}
            callee = replace(callee, given=None)
        every = [*positional, *named.values(), *([lost] if lost else [])]
        if callee.of is functools.partial and positional:
            if lost is not None or positional[0].given is not None:
                return _UNKNOWN
            rest = (tuple(positional[1:]), tuple(named.items()))
            return replace(positional[0], given=rest)
        if callee.name in {"wrapped", "local"}:
            return _DATA
        if callee.name == "inner":
            strong = [value for value in every if value.kind is not _Kind.DATA]
            if strong:
                return self._unknown(node, "OBJECT_UNKNOWN")
            return replace(callee, name="")
        if callee.kind is _Kind.BUILDER:
            return self._build(node, callee)
        if callee.of is type and every == [_CAUGHT]:
            # ``raise type(error)("...")``: some class of an exception.
            return _Value(_Kind.CLASS, of=Exception)
        if callee.of is type and len(every) == 1 and every[0].kind is _Kind.BUILDER:
            return _DECLARED
        if callee == _DECLARED or (callee.of is vars and every == [_DECLARED]):
            return _DECLARED
        if callee.kind is _Kind.SEND and callee.name == "generated":
            verb, address, name = callee.of
            if lost is not None or replaces_the_request(
                cast(type, callee.owner), name, len(positional), named
            ):
                return self._unknown(node, "CALLER_OPTIONS")
            self.result.reached.append(Reached(verb, frozenset({address}), direct=True))
            return _ANSWER
        if callee.kind is _Kind.SEND:
            return self._send(node, callee.name, positional, named, lost)
        if callee.kind is _Kind.CLASS:
            return self._construct(node, callee.of, positional, named, lost)
        if callee.kind is _Kind.FUNCTION:
            return self._function_call(node, callee, positional, named, lost)
        if callee.kind in _OBJECTS:
            answer = self._special(node, callee, "__call__")
            if answer is not None:
                return answer
        func = node.func if isinstance(node, ast.Call) else None
        if callee.kind is _Kind.DATA and isinstance(func, ast.Attribute):
            if func.attr.upper() in WRITE_VERBS or func.attr in _SENDING_NAMES:
                # Plain data has no such method, so this is an object after all.
                return self._unknown(node, "OBJECT_UNKNOWN")
            if func.attr in _KEEPS and any(v.kind is not _Kind.DATA for v in every):
                self._keep(_base(func.value), _join(every))
            return self._local(node, positional, named, lost)
        if isinstance(func, ast.Attribute) and self._looks_like_session(
            node, positional, named
        ):
            name = "request" if func.attr in _SENDING_NAMES else func.attr
            self._send(node, name, positional, named, lost)
        library = callee.name == "library"
        return self._unknown(node, "LIBRARY_METHOD" if library else "OBJECT_UNKNOWN")

    def _looks_like_session(
        self, node: ast.AST, positional: list[_Value], named: dict[str, _Value]
    ) -> bool:
        """A write on an object without a class: a verb call with an address in it.

        A read stays unknown: only the class says what its ``get`` does.
        """
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            return False
        if node.func.attr in _SENDING_NAMES:
            method = named.get("method") or (positional[0] if positional else _DATA)
            return any(text.upper() in WRITE_VERBS for text in method.texts or ())
        if node.func.attr.upper() not in WRITE_VERBS:
            return False
        base = ast.unparse(node.func.value).rpartition(".")[2].casefold()
        if not any(word in base for word in ("session", "client", "http")):
            return False
        given = [*positional, *(named[k] for k in ("url", "path") if k in named)]
        return any(
            text.startswith(("/", "http://", "https://", "{"))
            for value in given
            for text in value.texts or ()
        )

    def _construct(
        self,
        node: ast.AST,
        klass: type,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None,
    ) -> _Value:
        if is_session_class(klass):
            changed = _OVERRIDE in positional or self._sends_its_own_way(node, named)
            if _starts_with_the_caller(named.get("base_url", _DATA)):
                return self._unknown(node, "ADDRESS_OPEN")
            return _LIBRARY if changed or lost == _OVERRIDE else _session(klass)
        if top_package(klass) in HTTP_LIBRARIES and "Request" in klass.__name__:
            return self._send(node, "build_request", positional, named, lost)
        if holds_objects(klass):
            return _UNKNOWN
        if top_package(klass) == self._tracer.package:
            self._tracer.constructed.append((self._depth, klass))
        if is_harmless(klass) and not self._tracer.readable(klass):
            return self._local(node, positional, named, lost)
        # A dataclass gets its ``__init__`` from Python; only its own hook is code.
        start = inspect.getattr_static(klass, "__init__", None)
        if _file(start) == "<string>":
            start = inspect.getattr_static(klass, "__post_init__", None)
            positional, named = [], {}
        if isinstance(start, FunctionType) and self._tracer.readable(start):
            made = _Value(_Kind.FUNCTION, of=start, owner=klass, name="self")
            self._function_call(node, made, positional, named, lost)
        return _Value(_Kind.INSTANCE, of=klass)

    @staticmethod
    def _sends_its_own_way(node: ast.AST, named: Mapping[str, _Value]) -> bool:
        """Whether an argument of a new session can change the method of a request."""
        if any(value == _OVERRIDE for value in named.values()):
            return True
        if any(
            _sends_otherwise(named.get(name, _DATA))
            for name in ("app", "mounts", "transport")
        ) or not _only_signs(named.get("auth", _DATA)):
            return True
        if named.get("event_hooks", _DATA).kind is _Kind.DATA:
            return False
        given = next(
            k.value for k in getattr(node, "keywords", ()) if k.arg == "event_hooks"
        )
        # Hooks on the answer change no request.
        return not isinstance(given, ast.Dict) or any(
            not isinstance(key, ast.Constant) or key.value != "response"
            for key in given.keys
        )

    def _function_call(
        self,
        node: ast.AST,
        callee: _Value,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None = None,
    ) -> _Value:
        function = callee.of
        module = str(getattr(function, "__module__", "") or "")
        if module.split(".")[0] in HTTP_LIBRARIES:
            return self._library_request(node, function, positional, named, lost)
        if function is urljoin and len(positional) == 2:
            starts = positional[0].texts
            if starts is None and isinstance(node, ast.Call) and node.args:
                starts = self._written(node.args[0])
            return _joined_address(starts or frozenset(), positional[1])
        if module.startswith(SDK_LOCAL) or is_harmless(function):
            held = self._local(node, positional, named, lost)
            return held if held.kind is not _Kind.DATA else _returned(function)
        if module == "scion_sdk.http.client":
            return _Value(_Kind.SESSION)
        if not self._tracer.readable(function):
            return self._unknown(node, "LIBRARY_METHOD")
        if not isinstance(inspect.unwrap(function), FunctionType):
            return self._unknown(node, "NO_SOURCE")
        method = callee.name == "self"
        bound = self._bound(
            function, callee if method else None, positional, named, lost
        )
        if _is_graphql_sender(function):
            return self._graphql(node, bound.get("document", _DATA))
        answer = self._tracer.follow(function, callee.owner, bound, self._depth + 1)
        self.result.reached.extend(replace(r, direct=False) for r in answer.reached)
        self.result.unresolved.extend(answer.unresolved)
        return answer.returns

    def _sends_graphql(self, func: ast.expr) -> bool:
        """Whether ``.execute`` is the one of the SDK's GraphQL client and no database's."""
        if not isinstance(func, ast.Attribute) or func.attr != "execute":
            return False
        return _is_graphql_sender(self.value(func).of)

    def _graphql(self, node: ast.AST, document: _Value) -> _Value:
        """A GraphQL request: the document says what it does and not the method.

        Only a text that the source gives to its last letter counts. A document of
        queries is a read; every other one is the POST that it is.
        """
        if not document.fixed or not document.texts:
            return self._unknown(node, "GRAPHQL_DOCUMENT_OPEN")
        judged = [_operations_read(text) for text in document.texts]
        verb = GRAPHQL_QUERY if all(judged) else "POST"
        self.result.reached.append(Reached(verb, _GRAPHQL_ADDRESS, direct=True))
        return _DATA

    @staticmethod
    def _bound(
        function: Any,
        method: _Value | None,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None,
    ) -> dict[str, _Value]:
        """The values of the call under the names of the function's parameters.

        A value without a place can reach every parameter that got none, and what
        ``*args`` and ``**kwargs`` take in keeps its kind without its text.
        """
        code = inspect.unwrap(function).__code__
        names = list(code.co_varnames[: code.co_argcount])
        bound: dict[str, _Value] = {}
        if method is not None and names:
            static = inspect.getattr_static(method.owner, function.__name__, None)
            if not isinstance(static, staticmethod):
                bound[names.pop(0)] = _Value(_Kind.SELF, of=method.owner)
        bound.update(zip(names, positional, strict=False))
        count = code.co_argcount + code.co_kwonlyargcount
        accepted = code.co_varnames[:count]
        bound.update({key: value for key, value in named.items() if key in accepted})
        if lost is not None:
            for name in accepted:
                bound.setdefault(name, _loose(lost))
        extra = [_loose(lost)] if lost is not None else []
        if code.co_flags & inspect.CO_VARARGS:
            bound[code.co_varnames[count]] = _loose(
                _join([*positional[len(names) :], *extra])
            )
            count += 1
        if code.co_flags & inspect.CO_VARKEYWORDS:
            more = [value for key, value in named.items() if key not in accepted]
            bound[code.co_varnames[count]] = _loose(_join([*more, *extra]))
        return bound

    def _local(
        self,
        node: ast.AST,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None,
    ) -> _Value:
        """A call that sends nothing itself; a function handed to it may."""
        func = node.func if isinstance(node, ast.Call) else None
        name = func.attr if isinstance(func, ast.Attribute) else ""
        name = name or (ast.unparse(func) if func else "")
        given = [*positional, *named.values(), *([lost] if lost else [])]
        place = _RUNNERS.get(name)
        if place is not None and len(positional) > place:
            called = positional[place]
            if called.kind is _Kind.DATA and called.name != "inner":
                # ``create_task(work())``: the call itself was already read.
                return _DATA
            return self._apply(node, called, positional[place + 1 :], named, lost)
        for value in given:
            if value.kind in (_Kind.FUNCTION, _Kind.SEND):
                # Called with values from a place the trace does not see.
                others = [_loose(v) for v in given if v is not value]
                self._apply(node, value, [], {}, lost=_join(others))
            else:
                self._special(node, value, *_CALLED_BY.get(name, ()))
        if name in _PLAIN:
            return _DATA
        strong = [value for value in given if value.kind is not _Kind.DATA]
        if any(value.kind is _Kind.SESSION for value in strong):
            # A helper that configures or wraps a session gives it back.
            return _Value(_Kind.SESSION)
        if name in _PASSES:
            return _loose(_join(given))
        held = [value for value in strong if value.kind not in _CALLABLE]
        return _UNKNOWN if held else _DATA

    def _build(self, node: ast.AST, callee: _Value) -> _Value:
        """A call on a request builder: an identifier in the address, or the request."""
        addresses = callee.texts or frozenset()
        last = {address.rpartition("/")[2] for address in addresses}
        if len(last) != 1:
            return self._unknown(node, "LIBRARY_METHOD")
        name = last.pop()
        paths = frozenset(address.rpartition("/")[0] for address in addresses)
        if name.upper() in VERBS:
            self.result.reached.append(Reached(name.upper(), paths, direct=True))
            return _DATA
        if name.startswith("by_"):
            held = f"{{{name.removeprefix('by_')}}}"
            return replace(callee, texts=frozenset(f"{p}/{held}" for p in paths))
        return self._unknown(node, "LIBRARY_METHOD")

    def _library_request(
        self,
        node: ast.AST,
        function: Any,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None,
    ) -> _Value:
        name = str(getattr(function, "__name__", ""))
        if name.upper() in VERBS or name in {"request", "stream"}:
            return self._send(node, name, positional, named, lost)
        return self._unknown(node, "LIBRARY_METHOD")

    def _send(
        self,
        node: ast.AST,
        name: str,
        positional: list[_Value],
        named: dict[str, _Value],
        lost: _Value | None = None,
    ) -> _Value:
        """One request, or the bound method of a session that sends none."""
        if name.upper() in VERBS:
            verbs, rest = frozenset({name.upper()}), positional
        elif name in {"request", "stream", "build_request"}:
            method = named.get("method") or (positional[0] if positional else _DATA)
            verbs = frozenset(text.upper() for text in method.texts or ())
            rest = positional if "method" in named else positional[1:]
            if not verbs or not verbs <= set(VERBS):
                return self._unknown(node, "VERB_DYNAMIC")
        elif name == "send" and positional and positional[0] == _REQUEST:
            return _DATA
        elif name in _ENTERS:
            return _Value(_Kind.SESSION)
        elif name in _SENDS_NOTHING:
            if name == "mount" and any(map(_sends_otherwise, positional)):
                # An adapter of the connector itself sends from now on.
                func = getattr(node, "func", None)
                if isinstance(func, ast.Attribute):
                    self._keep(_base(func.value), _UNKNOWN)
                return self._unknown(node, "OBJECT_UNKNOWN")
            return _DATA
        else:
            return self._unknown(node, "LIBRARY_METHOD")
        changed = _OVERRIDE in (*positional, *named.values(), lost)
        if changed or not _only_signs(named.get("auth", _DATA)):
            return self._unknown(node, "VERB_DYNAMIC")
        address = named.get("url") or named.get("path") or (rest[0] if rest else _DATA)
        written = address.texts or frozenset()
        texts = frozenset(text.replace(_CALLERS, "") for text in written)
        chosen = _starts_with_the_caller(address)
        for verb in sorted(verbs):
            self.result.reached.append(Reached(verb, texts, direct=True, open=chosen))
        if not verbs & set(WRITE_VERBS) and any(map(_is_graphql, texts)):
            self._unknown(node, "GRAPHQL_DOCUMENT_OPEN")
        return _REQUEST if name == "build_request" else _ANSWER

    def _unknown(self, node: Any, code: str) -> _Value:
        line = self._start + node.lineno - 1
        shown = node.func if isinstance(node, ast.Call) else node
        text = ast.unparse(shown).partition("\n")[0][:80]
        self.result.unresolved.append(
            Unresolved(code, _file(self._function), line, text)
        )
        return _UNKNOWN


def _starts_with_the_caller(address: _Value) -> bool:
    """Whether the caller of the operation chooses the server of this address."""
    if address.texts is None:
        return address.caller
    return (address.caller and bool(address.texts)) or any(
        _CALLERS in _PLACE_OF_REQUEST.findall(text)[0] for text in address.texts
    )


def _is_graphql(address: str) -> bool:
    """Whether a GraphQL server stands there: the document decides, not the method."""
    path = address.partition("?")[0].rstrip("/}").casefold()
    return (
        re.search(r"(?:graphql|gql)(?:_?(?:url|uri|endpoint|address))?$", path)
        is not None
    )


def _captures(pattern: ast.AST) -> list[str]:
    """The names that one part of a ``case`` binds."""
    if isinstance(pattern, ast.MatchAs | ast.MatchStar) and pattern.name:
        return [pattern.name]
    if isinstance(pattern, ast.MatchMapping) and pattern.rest:
        return [pattern.rest]
    return []


def changes_a_file(node: ast.Call) -> bool:
    """Whether the call writes, moves or deletes something on this machine."""
    name = getattr(node.func, "attr", getattr(node.func, "id", ""))
    if name != "open":
        return name in _FILE_CHANGES
    modes = [*node.args[:2], *(k.value for k in node.keywords if k.arg == "mode")]
    if isinstance(node.func, ast.Name):
        modes = [each for each in modes if each is not node.args[0]]
    else:
        modes = [each for each in modes if not isinstance(each, ast.Name)] or modes
    for each in modes:
        if not isinstance(each, ast.Constant):
            return True
        text = str(each.value)
        if re.fullmatch(r"[rwaxbt+]+", text) and set(text) & set("wax+"):
            return True
    return False


def _plain_field(held: _Value, name: str, value: _Value) -> bool:
    """Whether data goes into a declared field and no code of the class sees it.

    A read of the field gives the kind of its annotation and never the default text, so a
    method that is kept there stays unknown.
    """
    klass = held.of
    if value.kind is not _Kind.DATA or not hasattr(klass, "model_fields"):
        return False
    setter = inspect.getattr_static(klass, "__setattr__", None)
    return (
        name in klass.model_fields
        and top_package(next(k for k in klass.__mro__ if "__setattr__" in vars(k)))
        == "pydantic"
        and setter is not None
        and not klass.model_config.get("validate_assignment")
        and not _overridden(klass, "__setattr__")
    )


def _further(base: _Value, name: str) -> _Value:
    """The next part of an address that a request builder collects."""
    texts = _texts(f"{text}/{name}" for text in base.texts or ())
    return _UNKNOWN if texts is None else replace(base, texts=texts)


def _joined_address(starts: frozenset[str], path: _Value) -> _Value:
    """The texts of ``urljoin(base, path)``; a base in braces keeps its name."""
    found: set[str] = set()
    for text in path.texts or ():
        for start in starts:
            if text == NEXT_PAGE:
                found.add(text)
            elif not start.startswith("{"):
                found.add(urljoin(start, text))
            elif re.match(r"[a-z][a-z0-9+.\-]*://", text):
                found.add(text)
            else:
                found.add(f"{start}/{text.removeprefix('/')}")
    return _Value(texts=_texts(found)) if found else _DATA


def _filled(text: str, place: str, part: str) -> str:
    """``text`` with one field of ``str.format`` filled in."""
    if f"{{{place}}}" in text:
        return text.replace(f"{{{place}}}", part)
    return text.replace("{}", part, 1) if place.isdigit() else text


def _loaded(target: ast.expr) -> ast.expr:
    """The assigned name or attribute, as something that is read."""
    read = ast.parse(ast.unparse(target), mode="eval").body
    for node in ast.walk(read):
        ast.copy_location(node, target)
    return read


@lru_cache(maxsize=8)
def _tracer(client_cls: type) -> _Tracer:
    """One tracer per served class, so a helper of many operations is read once."""
    return _Tracer(top_package(client_cls))


def followed_verbs(
    method: Callable[..., Any],
    client_cls: type,
    *,
    sign_in: Iterable[tuple[str, str]] = (),
) -> Trace:
    """The requests ``method`` of ``client_cls`` can send, without the declared sign-in.

    ``sign_in`` lists each token or session address as method and path. An entry
    covers a call only when it stands in a helper, the whole address is equal (an
    unknown part is written as in the source, ``{self._url}/session``) and the
    operation reaches another request.
    """
    declared = tuple(_entry(entry) for entry in sign_in)
    function = getattr(method, "__func__", method)
    if not isinstance(inspect.unwrap(function), FunctionType):
        return Trace(unresolved=(Unresolved("NO_SOURCE", "", 0, str(method)),))
    tracer = _tracer(client_cls)
    static = inspect.getattr_static(client_cls, function.__name__, None)
    plain = isinstance(static, staticmethod)
    bound = {} if plain else _self_of(function, client_cls)
    answer = tracer.operation(function, client_cls, bound)
    others = [call for call in answer.reached if not _signs_in(call, declared)]
    unresolved = tuple(dict.fromkeys(answer.unresolved))
    if not answer.reached and not unresolved:
        code = inspect.unwrap(function).__code__
        where = (code.co_filename, code.co_firstlineno, function.__qualname__)
        unresolved = (Unresolved("NO_REQUEST", *where),)
    return Trace(tuple(dict.fromkeys(others or answer.reached)), unresolved)


def followed_tool(
    function: Callable[..., Any],
    package: str,
    given: Mapping[str, tuple[Callable[..., Any], type | None]],
    *,
    owner: type | None = None,
    sign_in: Iterable[tuple[str, str]] = (),
) -> Trace:
    """The requests that a tool of ``package`` can send that somebody wrote by hand.

    ``given`` names each parameter that the server fills: the factory of its value, and
    the class of that value when the connector declares it. ``owner`` is the class of a
    tool that has a method in place of a function. A trace without a request and
    without an open call has read the whole tool: it sends nothing.
    """
    tracer = _package_tracer(package)
    bound = _self_of(function, owner) if owner is not None else {}
    for name, (factory, made) in given.items():
        if top_package(factory) == "fastmcp":
            # The context of the call: it writes to the caller and to no other system.
            bound[name] = _LOCAL
        elif made is not None:
            bound[name] = _Value(_Kind.INSTANCE, of=made)
        else:
            bound[name] = tracer.made_by(factory)
    answer = tracer.operation(function, owner, bound)
    declared = tuple(_entry(entry) for entry in sign_in)
    others = [call for call in answer.reached if not _signs_in(call, declared)]
    return Trace(
        tuple(dict.fromkeys(others or answer.reached)),
        tuple(dict.fromkeys(answer.unresolved)),
    )


@lru_cache(maxsize=8)
def _package_tracer(package: str) -> _Tracer:
    return _Tracer(package, plain_methods=True)


def _signs_in(call: Reached, declared: Iterable[tuple[str, str]]) -> bool:
    if call.direct or not call.addresses:
        return False
    return all((call.verb, address) in declared for address in call.addresses)


def _entry(entry: Any) -> tuple[str, str]:
    """One declared sign-in address: a verb and the whole address."""
    if isinstance(entry, tuple | list) and len(entry) == 2:
        verb, address = (str(part) for part in entry)
        if verb.upper() in VERBS and address.startswith(("/", "http", "{")):
            return verb.upper(), address
    raise ValueError(f"SIGN_IN_ADDRESS_INVALID: {entry!r} is no verb and address")


def strictest(reached: Iterable[Reached]) -> str | None:
    """The one verb that stands for several: a write before a read."""
    verbs = {call.verb for call in reached}
    for verb in ("DELETE", "POST", "PATCH", "PUT"):
        if verb in verbs:
            return verb
    return next((verb for verb in (*READ_VERBS, GRAPHQL_QUERY) if verb in verbs), None)


def proposed_verb(trace: Trace) -> str | None:
    """The verb the source gives, or ``None``: an open call never leaves a read."""
    verb = strictest(trace.reached)
    return verb if verb in WRITE_VERBS or not trace.unresolved else None
