"""Prove that a hand-written tool only ingests (SCION-CONNECTOR-CONTROL-R960.13).

A tool that reads its source and pushes what it read into the knowledge graph through
:mod:`scion_sdk.ingest` changes only the connector's own records. It can run again and
overwrites nothing of another source, so it is a ``write`` and asks no question.

The proof knows a short list of harmless forms and doubts everything else: each statement,
each expression and each callee that is not on the list is a doubt with its place, and a
doubtful tool asks. The forms are:

- values that are written out, plain values that arrive over the wire, and computations on
  them by the listed functions and by the methods of plain types;
- an operation of the client that reads and whose annotation says a plain answer;
- the records of the SDK, and one submission of them under the connector's own name, that
  withdraws and reconciles nothing;
- a function of the package, which is read in the same way with what the caller hands in.

Nothing is harmless because of its name: a callee counts by the object that the running
program holds there.
"""

from __future__ import annotations

import ast
import asyncio
import builtins
import collections.abc
import datetime
import decimal
import hashlib
import inspect
import json
import logging
import re
import sys
import textwrap
import types
import typing
import urllib.parse
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ._verb_sources import actual_module
from .verb_statements import READS, Judgement

__all__ = ["IngestProof", "ingest_proofs", "prove_ingest"]

# What an expression can hold. A name keeps one of these in the whole function.
_DATA, _CHANGES, _MAPPED = "data", "a change set", "mapped records"
_INGEST, _STREAM, _CLIENT = "the ingest service", "an ingest stream", "the client"
_CONTEXT, _LOGGER, _OPEN = "the context", "a logger", "not known"

#: A name that the function binds itself, or that nobody can answer for.
_UNKNOWN: Any = object()

_SCALARS = (
    str,
    bytes,
    int,
    float,
    complex,
    bool,
    type(None),
    datetime.datetime,
    datetime.date,
    datetime.time,
    datetime.timedelta,
    datetime.timezone,
    decimal.Decimal,
    uuid.UUID,
)
_CONTAINERS = (list, dict, set, frozenset, tuple)
_ABSTRACT = (
    collections.abc.Mapping,
    collections.abc.Sequence,
    collections.abc.Collection,
)
_FIXED = (*_SCALARS, re.Pattern)
#: The methods of plain values. An argument is data too, so none runs a function.
_VALUE_METHODS = frozenset(
    name
    for kind in (*_SCALARS, *_CONTAINERS, re.Pattern, re.Match)
    for name in dir(kind)
    if not name.startswith("_")
) | {"digest", "hexdigest", "model_dump", "model_dump_json"}
_FUNCTIONS: tuple[Any, ...] = (
    *_SCALARS[:6],
    *_CONTAINERS,
    abs,
    all,
    any,
    enumerate,
    len,
    max,
    min,
    range,
    repr,
    reversed,
    round,
    sorted,
    sum,
    zip,
    datetime.date,
    datetime.datetime,
    datetime.timedelta,
    decimal.Decimal,
    hashlib.sha1,
    hashlib.sha256,
    json.dumps,
    json.loads,
    re.escape,
    re.findall,
    re.fullmatch,
    re.match,
    re.search,
    re.split,
    re.sub,
    textwrap.dedent,
    textwrap.shorten,
    urllib.parse.quote,
    urllib.parse.unquote,
    urllib.parse.urlencode,
    urllib.parse.urljoin,
    uuid.UUID,
    uuid.uuid4,
    uuid.uuid5,
)
_TOLD = frozenset({"debug", "error", "info", "log", "report_progress", "warning"})
_LOGGED = frozenset({"critical", "debug", "error", "exception", "info", "warning"})
_RECORDS = ("Document", "Entity", "EntityRef", "MediaAsset", "Relationship")
#: The parts of a change set that add records or say how far the source was read.
_ADDING = frozenset(
    {"cursor", "documents", "entities", "media", "preserve_cursor", "relationships"}
)


@dataclass
class IngestProof:
    """What the source of one tool shows."""

    #: The tool pushes records through the ingest path of the SDK.
    ingests: bool = False
    #: What nobody can answer for; empty when the tool only ingests.
    doubts: list[str] = field(default_factory=list)

    @property
    def only_ingests(self) -> bool:
        """Whether the tool is proven to change its own records and nothing else."""
        return self.ingests and not self.doubts


def prove_ingest(
    package: str,
    name: str,
    function: Callable[..., Any],
    operations: Mapping[str, bool],
) -> IngestProof:
    """Read one tool of the connector ``name``.

    ``operations`` holds, for each operation of the client, whether it is a read: by
    the rule of the verbs, or because the connector states it and serves it as one.
    """
    # Needs the mcp extra; the command line itself loads without it (R014.17).
    from scion_sdk.testing.passing_writes import graph_writes

    walk = _Walk(package, name, operations)
    spec = _declared_tool(function)
    if spec is not None:
        walk.proof.ingests = True
        walk.ingest_tool(function, spec)
        return walk.proof
    walk.proof.ingests = bool(graph_writes(function, package, walk.clients))
    walk.entry(function)
    return walk.proof


def ingest_proofs(
    package: str, judged: Iterable[Judgement], asking: Collection[str] = ()
) -> dict[str, IngestProof]:
    """The proof of each hand-written tool of ``package`` that ingests.

    The tools ``asking`` are no reads, whatever they are served as until now.
    """
    from scion_sdk.connector import build_server, resolve_connector
    from scion_sdk.mcp._own_tools import is_own_tool
    from scion_sdk.mcp.tool_surface import registered_tools

    name = resolve_connector(package).name
    _, server = build_server(package, command_args=[])
    tools = registered_tools(server)
    served = {each.name: each for each in asyncio.run(server.list_tools())}
    operations: dict[str, bool] = {}
    for each in judged:
        marks = getattr(served.get(each.tool), "annotations", None)
        reads = each.tool not in asking and (
            each.effect == READS or getattr(marks, "read_only_hint", None) is True
        )
        operations[each.method] = operations.get(each.method, True) and reads
    found = {}
    for tool in tools.values():
        function = getattr(tool, "fn", None)
        if function is None or (is_own_tool(tool) and _declared_tool(function) is None):
            continue
        proof = prove_ingest(package, name, function, operations)
        proof.ingests |= "ingest" in (tool.tags or ())
        if proof.ingests:
            found[tool.name] = proof
    return found


def _is_one_of(value: Any, known: Iterable[Any]) -> bool:
    return any(value is each for each in known)


def _closed(function: Any) -> dict[str, Any]:
    found = {}
    names = function.__code__.co_freevars
    for name, cell in zip(names, function.__closure__ or (), strict=False):
        try:
            found[name] = cell.cell_contents
        except ValueError:
            continue
    return found


def _declared_tool(function: Any) -> Any:
    """The declaration of a tool that ``ingest_registration`` built."""
    if actual_module(function) != "scion_sdk.ingest.tools":
        return None
    return _closed(function).get("spec")


def _plain_type(said: Any, *, wire: bool = False) -> bool:
    """Whether a type names plain values only.

    ``Any`` and a container that does not say what it holds can hide a live object. Over
    the ``wire`` only plain values arrive, so there they count.
    """
    from pydantic import JsonValue

    if said is None or said is JsonValue or _is_one_of(said, _SCALARS):
        return True
    if said is Any or _is_one_of(said, (*_CONTAINERS, *_ABSTRACT)):
        return wire
    if typing.is_typeddict(said):
        hints = typing.get_type_hints(said, include_extras=False)
        return all(_plain_type(each, wire=wire) for each in hints.values())
    origin, parts = typing.get_origin(said), typing.get_args(said)
    if origin is typing.Literal:
        return True
    if origin is typing.Annotated:
        return _plain_type(parts[0], wire=wire) and all(map(_inert_mark, parts[1:]))
    if origin in (typing.Union, types.UnionType) or _is_one_of(
        origin, (*_CONTAINERS, *_ABSTRACT)
    ):
        return all(each is Ellipsis or _plain_type(each, wire=wire) for each in parts)
    return False


def _inert_mark(mark: Any) -> bool:
    """A mark on a type that describes it and runs no function."""
    from pydantic.fields import FieldInfo

    if type(mark) is FieldInfo:
        return mark.default_factory is None and all(map(_inert_mark, mark.metadata))
    module = type(mark).__module__
    return isinstance(mark, str) or (
        module == "annotated_types" and type(mark).__name__ != "Predicate"
    )


def _fixed(value: Any) -> bool:
    """A plain value that nobody can change in place."""
    if type(value) in (tuple, frozenset):
        return all(map(_fixed, value))
    return type(value) in _FIXED


def _definition(function: Any) -> tuple[Any, ast.Module | None]:
    """The definition of ``function`` in its file, and the whole file."""
    try:
        with open(function.__code__.co_filename, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (AttributeError, OSError, SyntaxError):
        return None, None
    first = function.__code__.co_firstlineno
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            lines = [node.lineno, *(each.lineno for each in node.decorator_list)]
            if node.name == function.__code__.co_name and min(lines) == first:
                return node, tree
    return None, tree


class _Walk:
    """One tool: its doubts, and the functions of the package that it reaches."""

    def __init__(self, package: str, name: str, operations: Mapping[str, bool]) -> None:
        from scion_sdk.connector import resolve_connector

        connector = resolve_connector(package).connector
        targets = connector.verbose_targets
        self.package, self.name, self.operations = package, name, operations
        self.proof = IngestProof()
        # Making the client is a sign-in; what the tool asks of it is judged by name.
        signs_in = getattr(sys.modules.get(f"{package}.auth"), "get_client", None)
        givers = [connector.get_client, signs_in]
        givers += [each.get("get_client") for each in targets]
        self.givers = [each for each in givers if callable(each)]
        held = [connector.api, *(each.get("client_cls") for each in targets)]
        self.clients = tuple(each for each in held if inspect.isclass(each))
        self._done: dict[Any, str] = {}

    def doubt(self, where: str, what: str) -> str:
        said = f"{where}: {what}"
        if said not in self.proof.doubts:
            self.proof.doubts.append(said)
        return _OPEN

    def entry(self, function: Any) -> None:
        """Read the tool itself: its arguments arrive over the wire."""
        if not isinstance(function, types.FunctionType):
            self.doubt(repr(type(function).__name__), "is no plain function")
            return
        kinds = {
            name: self._arrives(function, name, each)
            for name, each in inspect.signature(function).parameters.items()
        }
        self._returns_data(function, self.read(function, kinds))

    def _returns_data(self, function: Any, kind: str) -> None:
        if kind not in (_DATA, _OPEN):
            self.doubt(function.__name__, f"returns {kind}")

    def _arrives(self, function: Any, name: str, given: inspect.Parameter) -> str:
        from fastmcp import Context
        from fastmcp.dependencies import Depends

        from scion_sdk.ingest import KnowledgeIngest, current_ingest

        where = function.__name__
        if given.kind in (given.VAR_POSITIONAL, given.VAR_KEYWORD):
            return self.doubt(where, f"takes any argument ({name})")
        default = None if given.default is given.empty else given.default
        if type(default) is type(Depends(len)):
            maker = getattr(default, "factory", None)
            if _is_one_of(maker, self.givers):
                return _CLIENT
            if maker is current_ingest:
                return _INGEST
            return self.doubt(where, f"{name} comes from a function that is not known")
        if not _fixed(default):
            return self.doubt(where, f"{name} has a default that is no plain value")
        try:
            said = typing.get_type_hints(function, include_extras=True).get(name)
        except (NameError, TypeError, AttributeError):
            said = None
        if said is KnowledgeIngest:
            return _INGEST
        if said is Context:
            return _CONTEXT
        if said is not None and _plain_type(said, wire=True):
            return _DATA
        return self.doubt(where, f"{name} is not declared as a plain value")

    def ingest_tool(self, function: Any, spec: Any) -> None:
        """Read a tool of :class:`~scion_sdk.ingest.tools.IngestTool`."""
        from scion_sdk.ingest import paging

        held, source = _closed(function), spec.source
        if not _is_one_of(held.get("get_client"), self.givers):
            self.doubt(spec.name, "its client is not the one of the connector")
        self.stream(spec.name, held.get("stream"))
        steps = (paging.HighWaterCursor, paging.KeysetCursor, paging.OffsetCursor)
        if spec.strategy is not None and type(spec.strategy) not in steps:
            self.doubt(spec.name, "pages by a strategy that is not known")
        if not isinstance(source, types.FunctionType):
            self.doubt(spec.name, "its source is no plain function")
            return
        parameters = list(inspect.signature(source).parameters.items())
        kinds = {name: _DATA for name, _ in parameters[:2]} if spec.paged else {}
        kinds |= {name: _CLIENT for name, _ in parameters[:1]}
        for name, each in parameters:
            if name not in kinds:
                kinds[name] = self._arrives(source, name, each)
        given = self.read(source, kinds)
        if given == _DATA:
            self.mapper(spec.name, held.get("stream"), spec.kind)
        elif given != _MAPPED or spec.paged:
            self.doubt(spec.name, f"its source gives {given}")

    def stream(self, where: str, stream: Any) -> str:
        """A stream of the connector that sends what it is given."""
        from scion_sdk.ingest import SourceStream

        if type(stream) is not SourceStream:
            return self.doubt(where, "its stream is not one of the SDK")
        for binding in (stream.binding, stream.document_binding):
            if binding is not None:
                self.binding(where, binding)
        if stream.projection is not None or stream.before_submit is not None:
            self.doubt(where, "its stream runs a function of its own")
        return _STREAM

    def binding(self, where: str, binding: Any) -> None:
        from scion_sdk.ingest import IngestBinding

        if type(binding) is not IngestBinding:
            self.doubt(where, "submits under a binding that is not known")
        elif binding.connector != self.name:
            self.doubt(where, "writes under another connector's name")

    def mapper(self, where: str, stream: Any, kind: Any) -> None:
        """The functions that turn the records of ``kind`` into entities."""
        from scion_sdk.ingest import RecordMap

        found = getattr(stream, "mappers", {}).get(kind)
        if found is None:
            self.doubt(where, f"has no mapper {kind!r}")
            return
        for each in found if isinstance(found, list | tuple) else (found,):
            if type(each) is RecordMap:
                continue
            if self.follow(where, each, [_DATA], {}) not in (_MAPPED, _OPEN):
                self.doubt(where, f"its mapper {kind!r} gives no mapped records")

    def follow(
        self, where: str, function: Any, args: list[str], named: dict[str, str]
    ) -> str:
        """What a function of the package gives for arguments of these kinds."""
        home = str(getattr(function, "__module__", "") or "")
        if (
            not isinstance(function, types.FunctionType)
            or home.partition(".")[0] != self.package
        ):
            name = getattr(function, "__qualname__", type(function).__name__)
            return self.doubt(where, f"uses {home}.{name}")
        signature = inspect.signature(function, follow_wrapped=False)
        rest = (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
        if any(each.kind in rest for each in signature.parameters.values()):
            return self.doubt(where, f"calls {function.__name__}, which takes anything")
        try:
            kinds = dict(signature.bind(*args, **named).arguments)
        except TypeError:
            return self.doubt(where, f"calls {function.__name__} in a way it refuses")
        for name, each in signature.parameters.items():
            if name not in kinds:
                plain = _fixed(each.default)
                kinds[name] = _DATA if plain else self.doubt(where, f"default {name}")
        return self.read(function, kinds)

    def read(self, function: types.FunctionType, kinds: dict[str, str]) -> str:
        """Read a function once for each set of kinds, and give what it returns."""
        key = (function, tuple(sorted(kinds.items())))
        if key not in self._done:
            self._done[key] = _OPEN
            node, tree = _definition(function)
            if node is None or tree is None:
                self._done[key] = self.doubt(function.__qualname__, "has no source")
            else:
                self._done[key] = _Body(self, function, tree, kinds).read(node)
        elif self._done[key] == _OPEN:
            self.doubt(function.__qualname__, "calls itself, or has a doubt")
        return self._done[key]


class _Body:
    """The statements and expressions of one function."""

    def __init__(
        self,
        walk: _Walk,
        function: types.FunctionType,
        tree: ast.Module,
        kinds: dict[str, str],
    ) -> None:
        self.walk = walk
        self.where = function.__name__
        self.outside = {**function.__globals__, **_closed(function)}
        #: Names that some function of the file binds anew while the program runs.
        self.moving = {
            name
            for each in ast.walk(tree)
            if isinstance(each, ast.Global | ast.Nonlocal)
            for name in each.names
        }
        self.held = dict(kinds)
        self.local = set(function.__code__.co_varnames) | set(
            function.__code__.co_cellvars
        )
        self.returned: set[str] = set()

    def read(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        said = ast.get_docstring(node, clean=False) is not None
        self._block(node.body[1:] if said else node.body)
        if len(self.returned) > 1:
            return self._doubt(node, "returns one of several things")
        return next(iter(self.returned), _DATA)

    def _doubt(self, node: ast.AST, what: str) -> str:
        return self.walk.doubt(f"{self.where}:{getattr(node, 'lineno', 0)}", what)

    # -- statements -------------------------------------------------------------

    def _block(self, body: Iterable[ast.stmt]) -> None:
        for each in body:
            self._statement(each)

    def _statement(self, node: ast.stmt) -> None:
        if isinstance(node, ast.Pass | ast.Continue | ast.Break):
            return
        if isinstance(node, ast.Expr):
            self._kind(node.value)
        elif isinstance(node, ast.Return):
            self.returned.add(_DATA if node.value is None else self._kind(node.value))
        elif isinstance(node, ast.Assign):
            kind = self._kind(node.value)
            for target in node.targets:
                self._bind(target, kind)
        elif isinstance(node, ast.AnnAssign):
            if node.value is not None:
                self._bind(node.target, self._kind(node.value))
        elif isinstance(node, ast.AugAssign):
            self._data(node.value)
            if isinstance(node.target, ast.Name):
                self._data(ast.copy_location(ast.Name(node.target.id), node.target))
            self._bind(node.target, _DATA)
        elif isinstance(node, ast.If):
            self._data(node.test)
            self._block([*node.body, *node.orelse])
        elif isinstance(node, ast.For):
            self._data(node.iter)
            self._bind(node.target, _DATA)
            self._block([*node.body, *node.orelse])
        elif isinstance(node, ast.Raise):
            self._raised(node)
        elif isinstance(node, ast.Try):
            self._tried(node)
        else:
            self._doubt(node, f"has a {type(node).__name__} statement")

    def _raised(self, node: ast.Raise) -> None:
        if node.exc is not None and not self._is_error(self._object(node.exc)):
            self._data(node.exc)
        if node.cause is not None and not isinstance(
            node.cause, ast.Name | ast.Constant
        ):
            self._doubt(node, "raises from a value")

    @staticmethod
    def _is_error(value: Any) -> bool:
        """An exception that runs nothing when it is made or shown."""
        from fastmcp.exceptions import ToolError

        from scion_sdk.exceptions import RefusalError
        from scion_sdk.ingest import IngestError

        known = isinstance(value, type) and issubclass(value, BaseException)
        return known and (
            value.__module__ == "builtins"
            or _is_one_of(value, (ToolError, IngestError, RefusalError))
        )

    def _tried(self, node: ast.Try) -> None:
        self._block(node.body)
        for each in node.handlers:
            kinds = each.type.elts if isinstance(each.type, ast.Tuple) else [each.type]
            for kind in kinds:
                if kind is not None and not self._is_error(self._object(kind)):
                    self._doubt(each, f"catches {ast.unparse(kind)}")
            if each.name:
                self._bind(ast.copy_location(ast.Name(each.name), each), _OPEN)
            self._block(each.body)
        self._block([*node.orelse, *node.finalbody])

    def _bind(self, target: ast.expr, kind: str) -> None:
        if isinstance(target, ast.Name):
            if self.held.get(target.id, kind) != kind:
                self._doubt(target, f"{target.id} holds two kinds of things")
                kind = _OPEN
            self.held[target.id] = kind
        elif isinstance(target, ast.Tuple | ast.List) and kind == _DATA:
            for each in target.elts:
                self._bind(each, kind)
        elif isinstance(target, ast.Starred):
            self._bind(target.value, kind)
        elif isinstance(target, ast.Subscript) and kind == _DATA:
            self._data(target.value)
            self._data(target.slice)
        else:
            self._doubt(target, f"changes {ast.unparse(target)[:60]}")

    # -- expressions ------------------------------------------------------------

    def _data(self, node: ast.expr) -> str:
        """``node`` has to be data; anything else is a doubt."""
        kind = self._kind(node)
        if kind not in (_DATA, _OPEN):
            self._doubt(node, f"uses {kind} as a value: {ast.unparse(node)[:60]}")
        elif kind == _OPEN:
            self._doubt(node, f"{ast.unparse(node)[:60]} is not proven to be data")
        return _DATA

    def _kind(self, node: ast.expr) -> str:
        """What ``node`` gives; every part of it has to be on the list."""
        if isinstance(node, ast.Constant):
            return _DATA
        if isinstance(node, ast.Name):
            return self._name(node)
        if isinstance(node, ast.Call):
            return self._call(node)
        if isinstance(node, ast.Await):
            if isinstance(node.value, ast.Call):
                return self._call(node.value)
            return self._doubt(node, "waits for a value")
        if isinstance(node, ast.Attribute):
            return self._attribute(node)
        if isinstance(node, ast.NamedExpr):
            kind = self._kind(node.value)
            self._bind(node.target, kind)
            return kind
        if isinstance(node, ast.Compare) and self._asks_for_none(node):
            return _DATA
        if isinstance(
            node, ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp
        ):
            return self._comprehension(node)
        parts = self._parts(node)
        if parts is None:
            return self._doubt(node, f"has a {type(node).__name__}")
        for each in parts:
            self._data(each)
        return _DATA

    @staticmethod
    def _asks_for_none(node: ast.Compare) -> bool:
        """``x is None`` runs nothing, whatever ``x`` is."""
        return (
            isinstance(node.left, ast.Name)
            and len(node.ops) == 1
            and isinstance(node.ops[0], ast.Is | ast.IsNot)
            and isinstance(node.comparators[0], ast.Constant)
        )

    @staticmethod
    def _parts(node: ast.expr) -> list[ast.expr] | None:
        """The parts of a computation on data; ``None`` for a form not on the list."""
        if isinstance(node, ast.List | ast.Tuple | ast.Set):
            return node.elts
        if isinstance(node, ast.Dict):
            return [*(each for each in node.keys if each is not None), *node.values]
        if isinstance(node, ast.BoolOp):
            return node.values
        if isinstance(node, ast.BinOp):
            return [node.left, node.right]
        if isinstance(node, ast.UnaryOp):
            return [node.operand]
        if isinstance(node, ast.Compare):
            return [node.left, *node.comparators]
        if isinstance(node, ast.IfExp):
            return [node.test, node.body, node.orelse]
        if isinstance(node, ast.Subscript):
            return [node.value, node.slice]
        if isinstance(node, ast.Slice):
            return [each for each in (node.lower, node.upper, node.step) if each]
        if isinstance(node, ast.Starred):
            return [node.value]
        if isinstance(node, ast.JoinedStr):
            return node.values
        if isinstance(node, ast.FormattedValue):
            return [node.value, *([node.format_spec] if node.format_spec else [])]
        return None

    def _comprehension(
        self, node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp
    ) -> str:
        """Its names live only inside of it, so the names outside come back after it."""
        own = {
            each.id
            for step in node.generators
            for each in ast.walk(step.target)
            if isinstance(each, ast.Name)
        }
        before = {name: self.held.pop(name) for name in own if name in self.held}
        for step in node.generators:
            if step.is_async:
                self._doubt(node, "runs an asynchronous loop")
            self._data(step.iter)
            self._bind(step.target, _DATA)
            for test in step.ifs:
                self._data(test)
        if isinstance(node, ast.DictComp):
            self._data(node.key)
            self._data(node.value)
        else:
            self._data(node.elt)
        for name in own:
            self.held.pop(name, None)
        self.held |= before
        return _DATA

    def _name(self, node: ast.Name) -> str:
        if node.id in self.held:
            return self.held[node.id]
        value = self._object(node)
        if value is _UNKNOWN:
            return self._doubt(node, f"{node.id} is not known here")
        return self._outside(node, value)

    def _outside(self, node: ast.expr, value: Any) -> str:
        """A value that the program holds outside of the function."""
        from scion_sdk.ingest import KnowledgeIngest, SourceStream

        if value is not None and _fixed(value):
            return _DATA
        if type(value) is logging.Logger:
            return _LOGGER
        if type(value) is KnowledgeIngest:
            return _INGEST
        if type(value) is SourceStream:
            return self.walk.stream(self.where, value)
        return self._doubt(node, f"uses {ast.unparse(node)[:60]}")

    def _object(self, node: ast.expr) -> Any:
        """The object that a name holds outside of the function, else ``_UNKNOWN``."""
        if isinstance(node, ast.Name):
            if node.id in self.held or node.id in self.local or node.id in self.moving:
                return _UNKNOWN
            if node.id in self.outside:
                return self.outside[node.id]
            return getattr(builtins, node.id, _UNKNOWN)
        if isinstance(node, ast.Attribute) and not node.attr.startswith("_"):
            base = self._object(node.value)
            if isinstance(base, types.ModuleType):
                return getattr(base, node.attr, _UNKNOWN)
            if _is_one_of(base, (*_SCALARS, *_CONTAINERS)):
                return getattr(base, node.attr, _UNKNOWN)
        return _UNKNOWN

    def _attribute(self, node: ast.Attribute) -> str:
        value = self._object(node)
        if value is not _UNKNOWN:
            return self._outside(node, value)
        if node.attr.startswith("_"):
            return self._doubt(node, f"reads {ast.unparse(node)[:60]}")
        kind = self._kind(node.value)
        if kind == _DATA:
            return _DATA
        return self._doubt(node, f"reads {ast.unparse(node)[:60]}")

    # -- calls ------------------------------------------------------------------

    def _given(self, node: ast.Call, *, spread: bool = False) -> None:
        """Every argument has to be data."""
        for each in node.args:
            self._data(each)
        for named in node.keywords:
            self._data(named.value)
            if named.arg is None and not spread:
                self._doubt(node, "hands on arguments that it does not name")

    def _call(self, node: ast.Call) -> str:
        func = node.func
        if isinstance(func, ast.Attribute) and self._object(func) is _UNKNOWN:
            return self._method(node, func)
        value = self._object(func)
        if isinstance(func, ast.Call) and self._object(func.func) is getattr:
            return self._doubt(node, "chooses an operation at run time")
        if value is _UNKNOWN:
            return self._doubt(node, f"calls the value {ast.unparse(func)[:60]}")
        return self._function(node, value)

    def _method(self, node: ast.Call, func: ast.Attribute) -> str:
        kind, name = self._kind(func.value), func.attr
        said = f"{ast.unparse(func)[:60]}"
        if kind == _DATA and name in _VALUE_METHODS:
            self._given(node)
            return _DATA
        if kind == _CLIENT:
            return self._operation(node, name)
        if kind == _INGEST and name in ("submit", "submit_blocking"):
            return self._submit(node)
        if kind == _STREAM and not node.keywords:
            return self._streamed(node, func)
        if kind == _MAPPED and name in ("document", "edge", "entity"):
            self._given(node, spread=True)
            return _MAPPED
        if (kind, name in _TOLD) == (_CONTEXT, True) or (
            kind == _LOGGER and name in _LOGGED
        ):
            self._given(node)
            return _DATA
        return self._doubt(node, f"calls {said}")

    def _operation(self, node: ast.Call, name: str) -> str:
        """An operation of the client: it reads, and its answer is declared plain."""
        reads = self.walk.operations.get(name)
        self._given(node)
        if reads is not True:
            known = "which is no read" if reads is False else "which nobody states"
            return self._doubt(node, f"calls the operation {name}, {known}")
        answers = [
            inspect.getattr_static(each, name)
            for each in self.walk.clients
            if hasattr(each, name)
        ]
        if not answers or not all(map(self._answers_plain, answers)):
            return self._doubt(node, f"the answer of {name} is not declared as plain")
        return _DATA

    @staticmethod
    def _answers_plain(method: Any) -> bool:
        if not isinstance(method, types.FunctionType):
            return False
        try:
            hints = typing.get_type_hints(method, include_extras=True)
        except (NameError, TypeError, AttributeError):
            return False
        return "return" in hints and _plain_type(hints["return"])

    def _submit(self, node: ast.Call) -> str:
        """One submission of a change set under the connector's own binding."""
        self.walk.proof.ingests = True
        given = dict(zip(("binding", "changes"), node.args, strict=False))
        given |= {str(each.arg): each.value for each in node.keywords}
        for name in given.keys() - {"binding", "changes"}:
            self._doubt(node, f"takes records away ({name})")
        if len(node.args) > 2 or not {"binding", "changes"} <= given.keys():
            return self._doubt(node, "submits in a way that is not known")
        self.walk.binding(self.where, self._object(given["binding"]))
        if self._kind(given["changes"]) != _CHANGES:
            self._doubt(node, "submits something that is no change set made here")
        return _DATA

    def _streamed(self, node: ast.Call, func: ast.Attribute) -> str:
        self.walk.proof.ingests = True
        if func.attr == "mapped" and len(node.args) == 1:
            if self._kind(node.args[0]) == _MAPPED:
                return _DATA
        elif func.attr == "submit" and len(node.args) == 1:
            if self._kind(node.args[0]) == _CHANGES:
                return _DATA
        elif func.attr == "records" and len(node.args) == 2:
            kind = node.args[0]
            if isinstance(kind, ast.Constant):
                self._data(node.args[1])
                self.walk.mapper(self.where, self._object(func.value), kind.value)
                return _DATA
        return self._doubt(node, f"calls {ast.unparse(func)[:60]}")

    def _function(self, node: ast.Call, value: Any) -> str:
        """A call of an object that the program holds."""
        import scion_sdk.ingest as ingest
        from scion_sdk.mcp.concurrency import run_blocking

        if _is_one_of(value, (asyncio.to_thread, run_blocking)) and node.args:
            # They run their first argument in a thread and give its answer.
            inner = ast.Call(node.args[0], node.args[1:], node.keywords)
            return self._call(ast.copy_location(inner, node))
        if _is_one_of(value, self.walk.givers) and not (node.args or node.keywords):
            return _CLIENT
        if value is getattr:
            return self._doubt(node, "chooses an operation at run time")
        if value is isinstance and len(node.args) == 2:
            return self._is_plain_test(node)
        if value is ingest.current_ingest:
            return _INGEST
        if _is_one_of(value, (ingest.ingest_changes, ingest.aingest_changes)):
            return self._submit(node)
        if value is ingest.ChangeSet:
            return self._change_set(node)
        if value is ingest.Mapped and not (node.args or node.keywords):
            return _MAPPED
        records = [getattr(ingest, name) for name in _RECORDS]
        if _is_one_of(value, records):
            self._given(node, spread=True)
            return _DATA
        if _is_one_of(value, (*_FUNCTIONS, ingest.ext_id, ingest.slug)) or (
            self._is_error(value) or self._of_plain_type(node.func)
        ):
            self._given(node, spread=value is dict)
            return _DATA
        if any(isinstance(each, ast.Starred) for each in node.args) or any(
            each.arg is None for each in node.keywords
        ):
            return self._doubt(node, "hands on arguments that it does not name")
        args = [self._kind(each) for each in node.args]
        named = {str(each.arg): self._kind(each.value) for each in node.keywords}
        where = f"{self.where}:{node.lineno}"
        return self.walk.follow(where, value, args, named)

    def _of_plain_type(self, func: ast.expr) -> bool:
        """A method that is called on a plain type itself, as ``datetime.now``."""
        return isinstance(func, ast.Attribute) and _is_one_of(
            self._object(func.value), (*_SCALARS, *_CONTAINERS)
        )

    def _is_plain_test(self, node: ast.Call) -> str:
        self._data(node.args[0])
        asked = node.args[1]
        kinds = asked.elts if isinstance(asked, ast.Tuple) else [asked]
        known = (*_SCALARS, *_CONTAINERS, *_ABSTRACT)
        if all(_is_one_of(self._object(each), known) for each in kinds):
            return _DATA
        return self._doubt(node, f"asks for {ast.unparse(asked)[:60]}")

    def _change_set(self, node: ast.Call) -> str:
        """A change set that adds records and takes none away."""
        self._given(node)
        for each in node.keywords:
            if each.arg is not None and each.arg not in _ADDING:
                self._doubt(node, f"takes records away ({each.arg})")
        if len(node.args) > 4:
            self._doubt(node, "takes records away")
        return _CHANGES
