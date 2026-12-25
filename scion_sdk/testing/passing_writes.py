"""Tools that write to the graph beside their own job.

A tool writes to the graph only when that is what it says it does. A read that stores what
it found, or a client that does so when a setting is on, changes the graph while its caller
believes it only looked (SCION-CONNECTOR-CONTROL-R978.1). The tool returns its result, and
an :class:`~scion_sdk.ingest.tools.IngestTool` of its own stores it.

The check follows each client method and each hand-written tool through the functions of
the connector's package, up to a call of the ingest path of the SDK.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import sys
import textwrap
from collections.abc import Callable, Iterator
from typing import Any

from scion_sdk.connector import ResolvedConnector, build_server
from scion_sdk.ingest import KnowledgeIngest, SourceStream
from scion_sdk.mcp.method_tools import OPERATION_TAG
from scion_sdk.mcp.tool_surface import registered_tools
from scion_sdk.tool_labels import stated_effect

__all__ = ["INGEST_IN_PASSING", "INGEST_SAYS_READ", "graph_writes", "passing_writes"]

INGEST_IN_PASSING = "INGEST_IN_PASSING"
INGEST_SAYS_READ = "INGEST_SAYS_READ"
_STREAM = frozenset(
    {
        "batch",
        "documents",
        "entities",
        "mapped",
        "media",
        "records",
        "submit",
        "submit_receipt",
        "sync",
    }
)
_SERVICE = frozenset({"submit", "submit_blocking"})


def _gives(value: ast.expr) -> bool:
    """Whether the value can be the ingest object itself, and not its receipt."""
    if isinstance(value, ast.Call):
        return not isinstance(value.func, ast.Attribute) or value.func.attr in (
            "current_ingest",
            "for_package",
        )
    return isinstance(value, ast.BoolOp | ast.IfExp)


def _tree(function: Any) -> ast.AST | None:
    try:
        return ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError, SyntaxError):
        return None


class _Walk:
    """What one function reaches inside the package, up to the ingest path."""

    def __init__(self, package: str, clients: tuple[type, ...]) -> None:
        self.package = package
        self.clients = clients
        self._seen: set[int] = set()

    def reach(self, function: Any, owner: type | None = None) -> str:
        """The first call that writes to the graph; empty when there is none."""
        function = inspect.unwrap(function)
        if id(function) in self._seen:
            return ""
        self._seen.add(id(function))
        tree = _tree(function)
        if tree is None:
            return ""
        scope = {**getattr(function, "__globals__", {}), **self._closed(function)}
        scope |= self._imported(tree, function)
        scope |= self._typed(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for name in (node.func, *node.args):
                for target, held_by in self._targets(name, scope, owner):
                    if found := self._judge(target, held_by, name):
                        return found
        return ""

    def _judge(self, target: Any, held_by: Any, name: ast.expr) -> str:
        method = getattr(target, "__name__", "")
        if (isinstance(held_by, SourceStream) and method in _STREAM) or (
            isinstance(held_by, KnowledgeIngest) and method in _SERVICE
        ):
            return ast.unparse(name)
        if target is importlib.import_module("scion_sdk.ingest").ingest_changes:
            return ast.unparse(name)
        home = str(getattr(target, "__module__", "") or "")
        if home.partition(".")[0] != self.package or not callable(target):
            return ""
        if inspect.isclass(target):
            return ""
        return self.reach(target, held_by if inspect.isclass(held_by) else None)

    def _targets(
        self, node: ast.expr, scope: dict[str, Any], owner: type | None
    ) -> Iterator[tuple[Any, Any]]:
        """What a name can be, with the object or the class that holds it."""
        if isinstance(node, ast.Name) and node.id in scope:
            yield scope[node.id], None
        if not isinstance(node, ast.Attribute):
            return
        base = node.value
        if isinstance(base, ast.Name) and base.id == "self" and owner is not None:
            yield getattr(owner, node.attr, None), owner
            return
        if isinstance(base, ast.Name) and base.id in scope:
            holder = scope[base.id]
            held = getattr(holder, node.attr, None)
            yield held, type(holder) if self._own(holder) else holder
            return
        built = self._built(base, scope)
        if built is not None:
            yield getattr(built, node.attr, None), built
            return
        for client in self.clients:
            if inspect.isfunction(held := getattr(client, node.attr, None)):
                yield held, client

    def _own(self, holder: Any) -> bool:
        home = str(type(holder).__module__ or "")
        return home.partition(".")[0] == self.package

    def _built(self, node: ast.expr, scope: dict[str, Any]) -> Any:
        """An SDK object made in place, as in ``current_ingest().submit(...)``."""
        return self._stands_for(node) if isinstance(node, ast.Call) else None

    @staticmethod
    def _stands_for(node: ast.AST) -> Any:
        """The ingest object that a source text names: its class, or what gives it."""
        for part in ast.walk(node):
            text = getattr(part, "id", None) or getattr(part, "attr", None)
            text = str(text or getattr(part, "value", ""))
            if text in ("KnowledgeIngest", "current_ingest"):
                return object.__new__(KnowledgeIngest)
            if text in ("SourceStream", "for_package"):
                return object.__new__(SourceStream)
        return None

    def _typed(self, tree: ast.AST) -> dict[str, Any]:
        """The arguments and the local names that hold an ingest object."""
        found: dict[str, Any] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.arg) and node.annotation is not None:
                found[node.arg] = self._stands_for(node.annotation)
            elif isinstance(node, ast.Assign) and _gives(node.value):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found[target.id] = self._stands_for(node.value)
        return {name: held for name, held in found.items() if held is not None}

    def _closed(self, function: Any) -> dict[str, Any]:
        names = getattr(getattr(function, "__code__", None), "co_freevars", ())
        found = {}
        for name, cell in zip(names, function.__closure__ or (), strict=False):
            try:
                found[name] = cell.cell_contents
            except ValueError:
                continue
        return found

    def _imported(self, tree: ast.AST, function: Any) -> dict[str, Any]:
        """The names that the function imports when it runs."""
        found: dict[str, Any] = {}
        package = getattr(function, "__globals__", {}).get("__package__")
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            target = "." * node.level + (node.module or "")
            try:
                module = importlib.import_module(target, package)
            except (ImportError, ValueError, TypeError):
                continue
            for each in node.names:
                held = getattr(module, each.name, None)
                held = held or sys.modules.get(f"{module.__name__}.{each.name}")
                found[each.asname or each.name] = held
        return found


def graph_writes(
    function: Callable[..., Any],
    package: str,
    clients: tuple[type, ...] = (),
    owner: type | None = None,
) -> str:
    """The first call through which ``function`` writes to the graph, or an empty text."""
    return _Walk(package, clients).reach(function, owner)


def passing_writes(resolved: ResolvedConnector) -> list[str]:
    """``CODE name: call`` for each tool and client method that stores beside its job."""
    connector, package = resolved.connector, resolved.package
    named = [target.get("client_cls") for target in connector.verbose_targets]
    clients = tuple(c for c in (connector.api, *named) if inspect.isclass(c))
    found = set()
    for client in clients:
        for name, method in inspect.getmembers(client, inspect.isfunction):
            if name.startswith("_"):
                continue
            if call := graph_writes(method, package, clients, client):
                found.add(f"{INGEST_IN_PASSING} {client.__name__}.{name}: {call}")
    server = build_server(package, command_args=["--transport", "stdio"])[1]
    for tool in registered_tools(server).values():
        tags = set(tool.tags or ())
        if "ingest" in tags:
            if stated_effect(tool) == "read":
                found.add(f"{INGEST_SAYS_READ} {tool.name}")
            continue
        function = getattr(tool, "fn", None)
        if function is None or OPERATION_TAG in tags:
            continue
        if call := graph_writes(function, package, clients):
            found.add(f"{INGEST_IN_PASSING} {tool.name}: {call}")
    return sorted(found)
