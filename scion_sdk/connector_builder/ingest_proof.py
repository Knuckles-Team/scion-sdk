"""Prove that a hand-written tool only ingests (SCION-CONNECTOR-CONTROL-R960.13).

A tool that reads its source and pushes what it read into the knowledge graph through
:mod:`scion_sdk.ingest` changes only the connector's own records. It can run again and
overwrites nothing of another source, so it is a ``write`` and asks no question. This
module proves that from the source: it follows the tool through the functions of the
package and names the first thing it cannot answer for.

- The records go through the ingest path of the SDK, under the connector's own name.
- No record is withdrawn, reconciled or deleted.
- The client is asked only through operations that read.
- No request, program or file change goes past the client.

A call, an item write, a deletion or an attribute counts only on an object that the
source proves to be data (:mod:`scion_sdk.connector_builder._plain_values`); how the object
is named proves nothing. Everything else is a doubt, and a doubtful tool asks.
"""

from __future__ import annotations

import ast
import asyncio
import builtins
import datetime
import functools
import importlib
import inspect
import logging
import re
import sys
import types
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, is_dataclass
from pathlib import PurePosixPath
from typing import Any

from ._plain_values import PlainValues, plain_annotation
from ._verb_sources import SDK_LOCAL, is_harmless, is_session_class, top_package
from .verb_statements import READS, Judgement, judge
from .verb_trace import changes_a_file, followed_verbs

__all__ = ["IngestProof", "ingest_proofs", "prove_ingest"]

_INGEST = "scion_sdk.ingest"
#: Modules of the SDK that build records or describe the call; none sends anything.
_SDK_HARMLESS = (
    *SDK_LOCAL,
    "scion_sdk.connector_hooks",
    "scion_sdk.http.client",
    "scion_sdk.links",
    "scion_sdk.machine",
    "scion_sdk.mcp.action_dispatch",
    "scion_sdk.mcp.confirmation",
    "scion_sdk.mcp.context",
    "scion_sdk.mcp.call_context",
    "scion_sdk.mcp.errors",
    "scion_sdk.mcp.results",
    "scion_sdk.record_ids",
)
#: Parts of the ingest path that take rows away or run a sync of their own.
_INGEST_REFUSED = ("scion_sdk.ingest.source_sync", "scion_sdk.ingest.engine")
_REMOVING = frozenset({"RECONCILE", "Withdrawal", "withdrawals", "live_ids"})
_REMOVING_WORDS = frozenset({"reconcile", "tombstone", "withdraw"})
#: Methods that push records; they count only on an object of the ingest path.
_PUSHING = frozenset(
    {
        "batch",
        "documents",
        "entities",
        "mapped",
        "media",
        "records",
        "submit",
        "submit_blocking",
        "submit_receipt",
        "sync",
    }
)
#: Methods that build a record or answer about the own stream.
_BUILDING = frozenset(
    {
        "accepted_cursor",
        "bind",
        "document",
        "edge",
        "entity",
        "for_package",
        "mapping_reference",
        "relate",
        "scoped",
        "source_status",
    }
)
_VALUES = (
    str,
    bytes,
    list,
    dict,
    set,
    tuple,
    int,
    float,
    datetime.datetime,
    datetime.timedelta,
    re.Pattern,
    re.Match,
    logging.Logger,
    PurePosixPath,
)
#: Methods of plain values, of a pydantic model and of the call context.
_VALUE_METHODS = frozenset(
    name for kind in _VALUES for name in dir(kind) if not name.startswith("_")
) | {
    "digest",
    "exists",
    "find",
    "findall",
    "findtext",
    "glob",
    "hexdigest",
    "is_dir",
    "is_file",
    "iter",
    "iterdir",
    "itertext",
    "json",
    "model_dump",
    "model_dump_json",
    "read_bytes",
    "read_text",
    "report_progress",
    "rglob",
    "total_seconds",
}
#: They run the function that is their first argument and give its answer.
#: What a tool may do with the context of its call.
_TOLD = frozenset({"debug", "error", "info", "log", "report_progress", "warning"})


def _is_runner(found: Any) -> bool:
    """Whether a call of ``found`` runs its first argument in a thread."""
    # The command line of the builder starts without the ``mcp`` extra (R014.17).
    from scion_sdk.mcp.concurrency import run_blocking

    return found in (asyncio.to_thread, run_blocking)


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
    """Follow one tool of the connector ``name``.

    ``operations`` holds, for each operation of the client, whether it is a read: by
    the rule of the verbs, or because the connector states it and serves it as one.
    """
    from scion_sdk.connector import resolve_connector

    connector = resolve_connector(package).connector
    walk = _Walk(package, name, operations)
    # Making the client is a sign-in; what the tool asks of it is judged by name.
    walk.leave(connector.get_client, connector.api)
    signs_in = sys.modules.get(f"{package}.auth")
    walk.leave(getattr(signs_in, "get_client", None))
    for target in connector.verbose_targets:
        walk.leave(target.get("get_client"), target.get("client_cls"))
    walk.follow(function, wire=True)
    return walk.proof


def ingest_proofs(
    package: str, judged: Iterable[Judgement], asking: Collection[str] = ()
) -> dict[str, IngestProof]:
    """The proof of each hand-written tool of ``package`` that ingests.

    The tools ``asking`` are no reads, whatever they are served as until now.
    """
    from scion_sdk.connector import build_server, resolve_connector
    from scion_sdk.mcp.method_tools import OPERATION_TAG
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
        if function is None or OPERATION_TAG in (tool.tags or ()):
            continue
        proof = prove_ingest(package, name, function, operations)
        if proof.ingests:
            found[tool.name] = proof
    return found


class _Walk:
    def __init__(self, package: str, name: str, operations: Mapping[str, bool]) -> None:
        self.package = package
        self.name = name
        self.operations = operations
        self.proof = IngestProof()
        self._seen: set[tuple[int, frozenset[str]]] = set()
        self._left: set[int] = set()
        self._gives: dict[tuple[int, frozenset[str], bool], bool] = {}

    def leave(self, *known: Any) -> None:
        """Do not read these: the caller answers for them."""
        self._left |= {id(inspect.unwrap(each)) for each in known if callable(each)}

    def doubt(self, where: str, what: str) -> None:
        said = f"{where}: {what}"
        if said not in self.proof.doubts:
            self.proof.doubts.append(said)

    def follow(
        self, function: Any, data: Collection[str] = (), *, wire: bool = False
    ) -> None:
        """Read one function, once for each set of parameters that hold data."""
        spec = _declared_source(function)
        if spec is not None:
            self.proof.ingests = True
            function = spec
        inner = inspect.unwrap(getattr(function, "__func__", function))
        read = (id(inner), frozenset(data))
        if id(inner) in self._left or read in self._seen:
            return
        self._seen.add(read)
        node = _source(inner)
        if node is None:
            self.doubt(getattr(inner, "__qualname__", repr(inner)), "has no source")
            return
        _Body(self, inner, node, data, wire=wire).read()

    def gives_data(
        self, function: Any, data: Collection[str] = (), *, asked: bool = False
    ) -> bool:
        """Whether every value that ``function`` returns is data.

        ``asked`` is an operation that the rule of the verbs calls a read: the body of
        its answer is data.
        """
        inner = inspect.unwrap(getattr(function, "__func__", function))
        read = (id(inner), frozenset(data), asked)
        if read not in self._gives:
            self._gives[read] = True  # A recursion is decided by the other returns.
            node = _source(inner) if inspect.isfunction(inner) else None
            if node is None:
                self._gives[read] = False
            else:
                body = _Body(self, inner, node, data, asked=asked)
                self._gives[read] = plain_annotation(node.returns, wire=asked) or all(
                    each.value is None or body.plain.holds(each.value)
                    for each in _body_nodes(node)
                    if isinstance(each, ast.Return | ast.Yield)
                )
        return self._gives[read]

    def answers_data(self, operation: str) -> bool:
        """Whether an operation that reads gives data, not a live object."""
        own = self.methods(operation)
        return bool(own) and all(
            self.gives_data(method, asked=True) for _, method in own
        )

    def properties(self, attribute: str) -> list[Any]:
        """The getters of that name in the classes of the package."""
        return [
            value.fget if isinstance(value, property) else value.func
            for module in _modules(self.package)
            for owner in list(vars(module).values())
            if isinstance(owner, type) and top_package(owner) == self.package
            for value in (vars(owner).get(attribute),)
            if isinstance(value, property | functools.cached_property)
        ]

    def left(self, value: Any) -> bool:
        """Whether the caller answers for this class."""
        return id(value) in self._left

    def methods(self, attribute: str) -> list[tuple[type, Any]]:
        """The methods of that name in the classes of the package, with their class."""
        found: dict[Any, type] = {}
        for module in _modules(self.package):
            for value in list(vars(module).values()):
                if isinstance(value, type) and top_package(value) == self.package:
                    method = vars(value).get(attribute)
                    method = getattr(method, "__func__", method)
                    if isinstance(method, property):
                        method = method.fget
                    made = is_dataclass(value) and attribute == "__init__"
                    if inspect.isfunction(method) and not made:
                        found.setdefault(method, value)
        return [(owner, method) for method, owner in found.items()]

    def reads(self, owner: type, method: Any) -> bool:
        """Whether the rule of the verbs calls this method a read (R960.12)."""
        found = judge(method.__name__, method, followed_verbs(method, owner))
        return found.effect == READS and not found.described


def _modules(package: str) -> list[types.ModuleType]:
    return [
        module
        for name, module in list(sys.modules.items())
        if name.partition(".")[0] == package and isinstance(module, types.ModuleType)
    ]


def _declared_source(function: Any) -> Any:
    """The source function of a tool that ``ingest_registration`` built."""
    if getattr(function, "__module__", "") != "scion_sdk.ingest.tools":
        return None
    code, cells = function.__code__, function.__closure__ or ()
    held = dict(zip(code.co_freevars, cells, strict=True))
    return held["spec"].cell_contents.source if "spec" in held else None


def _source(function: Any) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """The definition of ``function`` in its file."""
    try:
        with open(function.__code__.co_filename, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (AttributeError, OSError, SyntaxError):
        return None
    first = function.__code__.co_firstlineno
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            lines = [node.lineno, *(each.lineno for each in node.decorator_list)]
            if node.name == function.__code__.co_name and min(lines) == first:
                return node
    return None


class _Body:
    """The references and calls of one function."""

    def __init__(
        self,
        walk: _Walk,
        function: Any,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        data: Collection[str] = (),
        *,
        wire: bool = False,
        asked: bool = False,
    ) -> None:
        self.walk = walk
        self.asked = asked
        self.node = node
        self.where = function.__name__
        self.scope = _names_of(function)
        self.scope |= _imports(node, function.__module__)
        self.nested = {
            each.name
            for each in ast.walk(node)
            if isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        self.local = _stored(node) - self.nested
        self.parameters = {
            each.arg for each in ast.walk(node) if isinstance(each, ast.arg)
        }
        self.contexts = {
            each.arg
            for each in ast.walk(node)
            if isinstance(each, ast.arg)
            and each.annotation is not None
            and re.search(r"\bContext\b", ast.unparse(each.annotation))
        }
        self._followed: set[int] = set()
        self.pushers = {
            each.arg
            for each in ast.walk(node)
            if isinstance(each, ast.arg)
            and each.annotation is not None
            and re.search("KnowledgeIngest|SourceStream", ast.unparse(each.annotation))
        }
        for each in ast.walk(node):
            if isinstance(each, ast.Assign) and self._of_ingest(each.value):
                self.pushers |= {
                    target.id for target in each.targets if isinstance(target, ast.Name)
                }

        self.plain = PlainValues(node, data, self._computes, self._known, wire)
        first = next(iter(node.args.posonlyargs + node.args.args), None)
        #: The object of the method itself: its class is followed, not doubted.
        self.own = first.arg if first and first.arg in ("self", "cls") else ""

    def _known(self, name: str) -> bool:
        """Whether a name from outside the function holds data."""
        return isinstance(self.scope.get(name), _VALUES)

    def _computes(self, node: ast.Call, plain: PlainValues) -> bool:
        """Whether a call gives data: by a reader, a plain type or a computation."""
        func = node.func
        found = self._resolve(func)
        if isinstance(func, ast.Attribute) and found is None:
            if plain.holds(func.value):
                return func.attr in _VALUE_METHODS
            if self.asked and func.attr == "json":
                return True
            if self._is_own(func.value):
                own = [method for _, method in self.walk.methods(func.attr)]
                return bool(own) and all(
                    self.walk.gives_data(each, asked=self.asked) for each in own
                )
            return self._answers(func)
        if _is_runner(found):
            return bool(node.args) and self._answers(node.args[0])
        handed = all(map(plain.holds, _handed(node)))
        if isinstance(found, type):
            if issubclass(found, _VALUES) or found in (
                map,
                filter,
                zip,
                enumerate,
                type,
            ):
                return handed
            return handed and _is_record(found)
        if inspect.isfunction(found) and top_package(found) == self.walk.package:
            return self.walk.gives_data(found, self._data_of(node, found))
        # A computation gives back nothing but what it got.
        return found is not None and is_harmless(found) and handed

    def _answers(self, node: ast.expr) -> bool:
        """An operation of the client that reads and gives data."""
        return (
            isinstance(node, ast.Attribute)
            and self.walk.operations.get(node.attr) is True
            and self.walk.answers_data(node.attr)
        )

    def read(self) -> None:
        called = set()
        for each in _body_nodes(self.node):
            if isinstance(each, ast.Call):
                called.add(id(each.func))
                self._call(each)
            self._change(each)
            if isinstance(each, ast.Name | ast.Attribute) and self._passed_data(each):
                continue
            if isinstance(each, ast.Attribute):
                self._value_of(each, id(each) in called)
                self._attribute(each)
            elif isinstance(each, ast.Name) and isinstance(each.ctx, ast.Load):
                self._object(self._resolve(each), each.id)
            elif isinstance(each, ast.keyword) and each.arg in _REMOVING:
                self._doubt(each.value, f"takes records away ({each.arg})")
            elif isinstance(each, ast.Constant) and each.value in _REMOVING_WORDS:
                self._doubt(each, f"takes records away ({each.value})")

    def _passed_data(self, node: ast.expr) -> bool:
        """Whether this is a function of the package whose call was followed with its data."""
        return id(node) in self._followed

    def _change(self, node: ast.AST) -> None:
        """An item or attribute that is written or deleted on an object that is no data."""
        targets: Collection[ast.AST] = ()
        if isinstance(node, ast.Assign | ast.Delete):
            targets = node.targets
        elif isinstance(node, ast.AugAssign | ast.AnnAssign | ast.For | ast.AsyncFor):
            targets = (node.target,)
        for target in targets:
            for each in ast.walk(target):
                if (
                    isinstance(each, ast.Subscript | ast.Attribute)
                    and not isinstance(each.ctx, ast.Load)
                    and not self._is_own(each.value)
                    and not self.plain.holds(each.value)
                ):
                    self._doubt(node, f"changes {ast.unparse(each)[:60]}")

    def _is_own(self, node: ast.expr) -> bool:
        return isinstance(node, ast.Name) and bool(self.own) and node.id == self.own

    def _value_of(self, node: ast.Attribute, called: bool) -> None:
        """Reading an attribute can run a property; a called one is judged as a call."""
        if (
            called
            or not isinstance(node.ctx, ast.Load)
            or self._resolve(node) is not None
            or self._of_ingest(node.value)
        ):
            return
        getters = self.walk.properties(node.attr)
        for getter in getters:
            self.walk.follow(getter)
        if (
            getters
            or self._is_own(node.value)
            or self.plain.holds(node.value)
            or self.walk.operations.get(node.attr) is True
            or self._is_model(node.value)
        ):
            return
        self._doubt(node, f"reads {ast.unparse(node)[:60]}")

    def _is_model(self, node: ast.expr) -> bool:
        """An object whose annotation is a record of the package: its fields are read."""
        if not isinstance(node, ast.Name):
            return False
        said = [
            each.annotation
            for each in ast.walk(self.node)
            if isinstance(each, ast.arg) and each.arg == node.id
        ]
        kinds = [self._resolve(each) for each in said if each is not None]
        return (
            bool(kinds)
            and len(kinds) == len(said)
            and all(isinstance(kind, type) and _is_record(kind) for kind in kinds)
        )

    def _doubt(self, node: ast.AST, what: str) -> None:
        line = getattr(node, "lineno", 0)
        self.walk.doubt(f"{self.where}:{line}", what)

    def _resolve(self, node: ast.expr) -> Any:
        """The object that a name or a dotted name holds at run time, else ``None``."""
        if isinstance(node, ast.Name):
            if node.id in self.scope:
                return self.scope[node.id]
            if node.id in self.local or node.id in self.nested:
                return None
            return getattr(builtins, node.id, None)
        if isinstance(node, ast.Attribute):
            base = self._resolve(node.value)
            if isinstance(base, types.ModuleType | type):
                return inspect.getattr_static(base, node.attr, None)
        return None

    def _object(self, value: Any, name: str) -> None:
        """A name of the program: follow it, accept it or doubt it."""
        if value is None or isinstance(value, types.ModuleType):
            return
        value = getattr(value, "__func__", value)
        if self._foreign_binding(value):
            self.walk.doubt(self.where, f"{name} writes under another connector's name")
            return
        if not isinstance(value, type) and not inspect.isroutine(value):
            return
        module = str(getattr(value, "__module__", "") or "")
        if top_package(value) == self.walk.package:
            self._own(value)
        elif module.startswith(_INGEST):
            if module.startswith(_INGEST_REFUSED):
                self.walk.doubt(self.where, f"uses {module}")
            elif name in _REMOVING:
                self.walk.doubt(self.where, f"takes records away ({name})")
            else:
                self.walk.proof.ingests |= name in ("ingest_changes", "aingest_changes")
        elif isinstance(value, type) and is_session_class(value):
            return  # Each request of it is a call of its own.
        elif not (module.startswith(_SDK_HARMLESS) or is_harmless(value)):
            typed = isinstance(value, type) and top_package(value) == "medulla"
            if not (typed and module.startswith("medulla.generated")):
                self.walk.doubt(self.where, f"uses {module}.{name}")

    def _own(self, value: Any) -> None:
        if inspect.isfunction(value):
            self.walk.follow(value)
        elif isinstance(value, type) and not self.walk.left(value):
            for special in ("__init__", "__post_init__", "__enter__", "__aenter__"):
                method = vars(value).get(special)
                made = is_dataclass(value) and special == "__init__"
                if inspect.isfunction(method) and not made:
                    self.walk.follow(method)

    def _foreign_binding(self, value: Any) -> bool:
        from scion_sdk.ingest.model import IngestBinding

        held = [value, getattr(value, "binding", None)]
        held.append(getattr(value, "document_binding", None))
        return any(
            isinstance(each, IngestBinding) and each.connector != self.walk.name
            for each in held
        )

    def _attribute(self, node: ast.Attribute) -> None:
        """An operation of the client counts also where it is only handed on."""
        name = node.attr
        if name in _REMOVING:
            self._doubt(node, f"takes records away ({name})")
        found = self._resolve(node)
        if found is not None:
            self._object(found, name)
        elif self.walk.operations.get(name) is False and self._may_be_client(node):
            self._doubt(node, f"calls the operation {name}, which is no read")

    def _may_be_client(self, node: ast.Attribute) -> bool:
        """Any object that is not proven to be data."""
        return not self.plain.holds(node.value)

    def _is_context(self, node: ast.expr) -> bool:
        """The context of the call, which only tells the caller something."""
        return isinstance(node, ast.Name) and node.id in self.contexts

    def _call(self, node: ast.Call) -> None:
        func = node.func
        self._handed_on(node)
        if changes_a_file(node) and self._changes(func):
            self._doubt(node, "changes a file")
        elif isinstance(func, ast.Name):
            self._named_call(node, func)
        elif isinstance(func, ast.Attribute):
            if self._resolve(func) is None:
                self._method_call(node, func)
        else:
            self._doubt(node, "calls a value")

    def _of_ingest(self, node: ast.expr) -> bool:
        """Whether the object comes from the ingest path of the SDK."""
        return any(
            isinstance(each, ast.Name)
            and (each.id in self.pushers or _is_ingest(self._resolve(each)))
            for each in ast.walk(node)
        )

    def _changes(self, func: ast.expr) -> bool:
        """Not ``text.replace(...)``: a method of a plain value changes no file."""
        name = getattr(func, "attr", "")
        return name not in _VALUE_METHODS or isinstance(
            self._resolve(func), types.FunctionType | types.BuiltinFunctionType
        )

    def _named_call(self, node: ast.Call, func: ast.Name) -> None:
        found = self._resolve(func)
        if inspect.isfunction(found) and top_package(found) == self.walk.package:
            # Read below with the data that this call hands on.
            self._followed.add(id(func))
            self.walk.follow(found, self._data_of(node, found))
        elif found is not None and not (inspect.isroutine(found) or callable(found)):
            self._doubt(node, f"calls the value {func.id}")
        elif not (found is None or isinstance(found, type) or inspect.isroutine(found)):
            self._doubt(node, f"calls the object {func.id}")
        if func.id == "getattr" and self._resolve(func) is getattr:
            chosen = node.args[1] if len(node.args) > 1 else node
            if isinstance(chosen, ast.Constant):
                named = str(chosen.value)
                if self.walk.operations.get(named) is False:
                    self._doubt(node, f"calls the operation {named}")
            elif not self.plain.holds(node.args[0]):
                self._doubt(node, "chooses an operation at run time")
        elif (
            func.id in self.local
            and func.id not in self.scope
            and not self.plain.name(func.id)
        ):
            self._doubt(node, f"calls the value {func.id}")

    def _data_of(self, node: ast.Call, function: Any) -> set[str]:
        """The parameters of ``function`` that this call hands data to."""
        if any(isinstance(each, ast.Starred) for each in node.args) or any(
            each.arg is None for each in node.keywords
        ):
            return set()
        try:
            signature = inspect.signature(inspect.unwrap(function))
            bound = signature.bind_partial(
                *node.args, **{str(each.arg): each.value for each in node.keywords}
            )
        except (TypeError, ValueError):
            return set()
        given = {
            name
            for name, value in bound.arguments.items()
            if isinstance(value, ast.expr) and self.plain.holds(value)
        }
        # A default is written in the source: only a plain one is data.
        return given | {
            each.name
            for each in signature.parameters.values()
            if each.name not in bound.arguments
            and (each.default is None or isinstance(each.default, _VALUES))
        }

    def _handed_on(self, node: ast.Call) -> None:
        """A method of a service that is an argument runs in the function called."""
        for each in (*node.args, *(keyword.value for keyword in node.keywords)):
            if (
                isinstance(each, ast.Attribute)
                and each.attr not in self.walk.operations
                and not self.plain.holds(each.value)
                and not self._is_own(each.value)
                and not self._is_model(each.value)
                and self._resolve(each) is None
            ):
                for owner, method in self.walk.methods(each.attr):
                    if not self.walk.reads(owner, method):
                        self.walk.follow(method)
                if not self.walk.methods(each.attr):
                    self._doubt(node, f"hands on {ast.unparse(each)[:60]}")

    def _method_call(self, node: ast.Call, func: ast.Attribute) -> None:
        name = func.attr
        if self.plain.holds(func.value) and name in _VALUE_METHODS:
            return
        if name in self.walk.operations:
            return
        if name in _PUSHING and self._of_ingest(func.value):
            self.walk.proof.ingests = True
            return
        if name in _BUILDING and self._of_ingest(func.value):
            return
        if name in _TOLD and self._is_context(func.value):
            return
        own = self.walk.methods(name)
        if own and (self._is_own(func.value) or name not in _VALUE_METHODS):
            for owner, method in own:
                if not self.walk.reads(owner, method):
                    self.walk.follow(method)
        else:
            self._doubt(node, f"calls {ast.unparse(func)[:60]}")


def _is_record(kind: type) -> bool:
    """A data class or model whose own methods have no name of a plain value."""
    if not (is_dataclass(kind) or hasattr(kind, "model_fields")):
        return False
    made = [
        each
        for each in kind.__mro__
        if top_package(each) not in ("builtins", "pydantic", "typing")
    ]
    return not any(name in _VALUE_METHODS for each in made for name in vars(each))


def _handed(node: ast.Call) -> list[ast.expr]:
    return [*node.args, *(each.value for each in node.keywords)]


def _parsed(annotation: Any) -> ast.expr | None:
    """The syntax of a return annotation, written out or as an object."""
    if annotation is None:
        return None
    said = annotation
    if not isinstance(said, str):
        said = getattr(said, "__name__", "") if isinstance(said, type) else str(said)
    try:
        parsed: ast.Expression = ast.parse(said, mode="eval")
        return parsed.body
    except SyntaxError:
        return None


def _is_ingest(value: Any) -> bool:
    kind = value if inspect.isroutine(value) or isinstance(value, type) else type(value)
    return str(getattr(kind, "__module__", "")).startswith(_INGEST)


def _names_of(function: Any) -> dict[str, Any]:
    """The globals and the closure of a function."""
    found = dict(function.__globals__)
    cells = function.__closure__ or ()
    for name, cell in zip(function.__code__.co_freevars, cells, strict=True):
        try:
            found[name] = cell.cell_contents
        except ValueError:
            continue
    for name in function.__code__.co_varnames:
        found.pop(name, None)
    return found


def _imports(node: ast.AST, module: str) -> dict[str, Any]:
    """What the function imports itself."""
    found: dict[str, Any] = {}
    package = module.rpartition(".")[0] or module
    for each in ast.walk(node):
        try:
            if isinstance(each, ast.ImportFrom):
                name = "." * each.level + (each.module or "")
                source = importlib.import_module(name, package)
                for alias in each.names:
                    found[alias.asname or alias.name] = _member(source, alias.name)
            elif isinstance(each, ast.Import):
                for alias in each.names:
                    importlib.import_module(alias.name)
                    bound = alias.name if alias.asname else alias.name.split(".")[0]
                    found[alias.asname or bound] = importlib.import_module(bound)
        except ImportError:
            continue
    return found


def _member(source: types.ModuleType, name: str) -> Any:
    if hasattr(source, name):
        return getattr(source, name)
    return importlib.import_module(f"{source.__name__}.{name}")


def _stored(node: ast.AST) -> set[str]:
    names = {
        each.id
        for each in ast.walk(node)
        if isinstance(each, ast.Name) and isinstance(each.ctx, ast.Store)
    }
    return names | {each.arg for each in ast.walk(node) if isinstance(each, ast.arg)}


def _body_nodes(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[ast.AST]:
    """Every node that runs in a call: no decorator, default or annotation."""
    waiting: list[ast.AST] = list(node.body)
    while waiting:
        each = waiting.pop(0)
        yield each
        skipped: Collection[ast.AST] = ()
        if isinstance(each, ast.AnnAssign):
            skipped = (each.annotation,)
        elif isinstance(each, ast.FunctionDef | ast.AsyncFunctionDef):
            waiting += each.body
            continue
        elif isinstance(each, ast.ExceptHandler):
            skipped = (each.type,) if each.type else ()
        waiting += [k for k in ast.iter_child_nodes(each) if k not in skipped]
