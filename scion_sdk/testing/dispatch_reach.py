"""Reachability of served tools: every call ends in something that exists.

A served tool reaches its client through helpers, dispatch tables and manager
objects. A test that mocks the client accepts any attribute, so a call to a
method no class defines passes there and fails in production
(SCION-CONNECTOR-CONTROL-R916.10). This module reads the connector package the
way the interpreter does: it imports the real classes, parses each tool and
each first-party function it reaches, gives each receiver the classes it can
hold, and checks each call against them:

- the attribute exists on a class (or on a module of the package);
- the positional count and keyword names bind to a signature;
- the method is not a placeholder: it does not only raise
  ``NotImplementedError`` or return a constant container for any input.

A receiver gets the classes its annotation names. An unannotated one that comes
from the connector's ``get_client`` gets the client classes of the declaration.
Any other receiver is checked only when its name ends in ``client``,
``manager`` or ``api``; it may then be any first-party class, so the call fails
only when no class of the package defines the method or accepts the arguments.
A receiver the code leaves unnamed is counted and left unchecked, never guessed.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import importlib.util
import inspect
import pkgutil
import re
import sys
import textwrap
import types
from dataclasses import dataclass, field
from typing import Any

from scion_sdk.connector import ResolvedConnector, resolve_connector
from scion_sdk.testing._dispatch_types import (
    OPAQUE,
    Known,
    binds,
    has_attribute,
    is_data_class,
    is_function,
    member,
    placeholder,
)

__all__ = ["DeadCall", "Reach", "dead_calls", "main"]

_CLIENT_NAME = re.compile(r"(^|_)(client|manager|api)s?$")
_DEPTH = 8
_LITERALS = (
    ast.Constant,
    ast.JoinedStr,
    ast.List,
    ast.Dict,
    ast.Tuple,
    ast.Set,
    ast.ListComp,
    ast.DictComp,
    ast.SetComp,
    ast.GeneratorExp,
    ast.BinOp,
    ast.Compare,
    ast.BoolOp,
    ast.Lambda,
)


@dataclass(frozen=True)
class DeadCall:
    """One call of a served tool that cannot run."""

    tool: str
    where: str
    line: int
    call: str
    reason: str

    def __str__(self) -> str:
        return f"{self.tool}: {self.where}:{self.line} {self.call}: {self.reason}"


@dataclass
class Reach:
    """The findings for one connector and what the check covered."""

    findings: list[DeadCall]
    tools: int
    checked: int
    unchecked: int
    unchecked_sites: list[str]
    skipped: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _Unloaded:
    """A module of the package that did not import."""

    name: str
    path: str | None
    reason: str


def _import_package(
    package: str,
) -> tuple[list[types.ModuleType], list[_Unloaded]]:
    """Import every module of the package; name each one that does not import."""
    root = importlib.import_module(package)
    modules = [root]
    unloaded: list[_Unloaded] = []

    def failed(name: str) -> None:
        exc = sys.exc_info()[1]
        spec = None
        with contextlib.suppress(ImportError, ValueError):
            spec = importlib.util.find_spec(name)
        path = spec.origin if spec is not None else None
        unloaded.append(_Unloaded(name, path, f"{type(exc).__name__}: {exc}"))

    for info in pkgutil.walk_packages(root.__path__, f"{package}.", onerror=failed):
        if ".tests" in info.name or info.name.endswith(".__main__"):
            continue
        try:
            modules.append(importlib.import_module(info.name))
        except Exception:
            failed(info.name)
    return modules, unloaded


def _is_tool_decorator(node: ast.expr) -> bool:
    target = node.func if isinstance(node, ast.Call) else node
    name = (
        target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
    )
    return str(name) == "tool"


def _tool_nodes(path: str) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """The tool functions of a source file; raises when it cannot be read or parsed."""
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    return [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(_is_tool_decorator(d) for d in n.decorator_list)
    ]


def _function_node(fn: Any) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """The syntax tree of ``fn`` with the line numbers of its file."""
    try:
        lines, start = inspect.getsourcelines(fn)
        tree = ast.parse(textwrap.dedent("".join(lines)))
    except (OSError, TypeError, SyntaxError):
        return None
    ast.increment_lineno(tree, start - 1)
    node = tree.body[0] if tree.body else None
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return node
    return None


def _local_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store | ast.Del):
            names.add(n.id)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
        elif isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(n.name)
        elif isinstance(n, ast.alias):
            names.add((n.asname or n.name).split(".")[0])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names.add(n.name)
    return names


def _local_imports(node: ast.AST) -> dict[str, Any]:
    """Objects bound by an import inside the function."""
    found: dict[str, Any] = {}
    for n in ast.walk(node):
        try:
            if isinstance(n, ast.ImportFrom) and n.module and not n.level:
                module = importlib.import_module(n.module)
                for alias in n.names:
                    found[alias.asname or alias.name] = getattr(
                        module, alias.name, None
                    )
            elif isinstance(n, ast.Import):
                for alias in n.names:
                    bound = importlib.import_module(alias.name.split(".")[0])
                    found[alias.asname or alias.name.split(".")[0]] = bound
        except ImportError:
            continue
    return found


class _Scope:
    """The receiver types of one function, from annotations and assignments."""

    def __init__(
        self,
        walker: _Walker,
        module: types.ModuleType,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        owner: type | None,
    ) -> None:
        self.walker = walker
        self.module = module
        self.owner = owner
        self.env: dict[str, Known | None] = {}
        self.locals = _local_names(node)
        self.imports = _local_imports(node)
        self._params(node)
        self._assignments(node)

    def _params(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        args = node.args
        defaults: dict[str, ast.expr] = {
            a.arg: d
            for a, d in zip(reversed(args.args), reversed(args.defaults), strict=False)
        }
        defaults.update(
            {
                a.arg: d
                for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True)
                if d is not None
            }
        )
        for index, arg in enumerate(args.posonlyargs + args.args + args.kwonlyargs):
            self.env[arg.arg] = self._param_type(arg, defaults.get(arg.arg), index == 0)

    def _param_type(
        self, arg: ast.arg, default: ast.expr | None, first: bool
    ) -> Known | None:
        if first and self.owner is not None and arg.arg in {"self", "cls"}:
            return Known((self.owner,), True)
        if arg.annotation is not None:
            found = self.walker.annotation(arg.annotation, self.module)
            if found is not None:
                return found
        if (
            isinstance(default, ast.Call)
            and getattr(default.func, "id", "") == "Depends"
        ):
            factory = default.args[0] if default.args else None
            return self._call_target_type(factory) if factory is not None else None
        return None if arg.annotation is not None else self.walker.by_name(arg.arg)

    def _assignments(self, node: ast.AST) -> None:
        assigns = [
            n for n in ast.walk(node) if isinstance(n, ast.Assign | ast.AnnAssign)
        ]
        for assign in sorted(assigns, key=lambda a: a.lineno):
            if assign.value is None:
                continue
            targets = (
                assign.targets if isinstance(assign, ast.Assign) else [assign.target]
            )
            known = self.type_of(assign.value)
            for target in targets:
                if isinstance(target, ast.Name):
                    self.env[target.id] = known or self.walker.by_name(target.id)

    def resolve(self, node: ast.expr) -> Any:
        """The runtime object a name or dotted name denotes."""
        if isinstance(node, ast.Name):
            if node.id in self.imports:
                return self.imports[node.id]
            return (
                None if node.id in self.locals else getattr(self.module, node.id, None)
            )
        if isinstance(node, ast.Attribute):
            base = self.resolve(node.value)
            return (
                getattr(base, node.attr, None)
                if isinstance(base, types.ModuleType)
                else None
            )
        return None

    def type_of(self, node: ast.expr) -> Known | None:
        if isinstance(node, ast.Await):
            return self.type_of(node.value)
        if isinstance(node, _LITERALS):
            return OPAQUE
        if isinstance(node, ast.Name):
            if node.id in self.env:
                return self.env[node.id]
            return self.walker.instance_type(self.resolve(node))
        if isinstance(node, ast.Attribute):
            return self.walker.attribute_type(self.type_of(node.value), node.attr)
        if isinstance(node, ast.Call):
            return self._call_type(node)
        return None

    def _call_type(self, node: ast.Call) -> Known | None:
        func = node.func
        if (
            getattr(func, "id", getattr(func, "attr", "")) == "cast"
            and len(node.args) == 2
        ):
            return self.walker.annotation(node.args[0], self.module)
        if isinstance(func, ast.Attribute):
            owner = self.type_of(func.value)
            if owner is not None and owner.classes:
                return self.walker.method_returns(owner, func.attr)
            if owner is OPAQUE:
                return OPAQUE
        return self._call_target_type(func)

    def _call_target_type(self, func: ast.expr) -> Known | None:
        target = self.resolve(func)
        if inspect.isclass(target):
            return self.walker.class_instance(target)
        if inspect.isfunction(target):
            return self.walker.function_returns(target)
        return OPAQUE if target is not None else None


class _Walker:
    """The call graph from the tools and the checks on every call."""

    def __init__(self, resolved: ResolvedConnector, modules: list[types.ModuleType]):
        self.package = resolved.package
        self.first_party: list[type] = []
        for module in modules:
            for value in vars(module).values():
                if (
                    inspect.isclass(value)
                    and self.owns(value)
                    and not is_data_class(value)
                    and value not in self.first_party
                ):
                    self.first_party.append(value)
        connector = resolved.connector
        self.get_client = connector.get_client
        clients = [c for c in [connector.api] if c is not None]
        clients += [
            t["client_cls"] for t in connector.verbose_targets if "client_cls" in t
        ]
        self.clients = tuple(clients)
        self.pool = tuple(dict.fromkeys([*clients, *self.first_party]))
        self.findings: list[DeadCall] = []
        self.checked = 0
        self.unchecked = 0
        self.unchecked_sites: list[str] = []
        self._seen: set[tuple[str, str, int, type | None]] = set()
        self._tool = ""
        self._attribute_busy: set[tuple[type, str]] = set()

    def owns(self, obj: Any) -> bool:
        return str(getattr(obj, "__module__", "")).split(".")[0] == self.package

    # -- types ------------------------------------------------------------

    def by_name(self, name: str) -> Known | None:
        return (
            Known(self.pool, False) if _CLIENT_NAME.search(name) and self.pool else None
        )

    def class_instance(self, cls: type) -> Known:
        return Known((cls,), True) if cls in self.pool else OPAQUE

    def instance_type(self, value: Any) -> Known | None:
        if value is None:
            return None
        if inspect.isclass(value) or inspect.ismodule(value) or callable(value):
            return OPAQUE
        return self.class_instance(type(value))

    def annotation(self, node: ast.expr, module: types.ModuleType) -> Known | None:
        """The classes an annotation names; opaque for a class outside the package."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                node = ast.parse(node.value, mode="eval").body
            except SyntaxError:
                return None
        if ast.unparse(node) in {"Any", "typing.Any", "object", "None"}:
            return None
        classes = list(dict.fromkeys(self._annotated(node, module)))
        return Known(tuple(classes), True) if classes else OPAQUE

    def _annotated(self, node: ast.expr, module: types.ModuleType) -> list[type]:
        """The classes an annotation names as the value itself, not as an element."""
        if isinstance(node, ast.BinOp):
            return self._annotated(node.left, module) + self._annotated(
                node.right, module
            )
        if isinstance(node, ast.Subscript):
            outer = ast.unparse(node.value).split(".")[-1]
            inner = node.slice
            if outer in {"Optional", "Union"}:
                items = inner.elts if isinstance(inner, ast.Tuple) else [inner]
                return [c for item in items for c in self._annotated(item, module)]
            if outer == "Annotated" and isinstance(inner, ast.Tuple):
                return self._annotated(inner.elts[0], module)
            return self._annotated(node.value, module)
        if isinstance(node, ast.Name | ast.Attribute):
            cls = self._named_class(node, module)
            return [cls] if cls is not None else []
        return []

    def _named_class(
        self, node: ast.Name | ast.Attribute, module: types.ModuleType
    ) -> type | None:
        name = node.id if isinstance(node, ast.Name) else node.attr
        value = getattr(module, name, None)
        if isinstance(node, ast.Attribute):
            value = getattr(
                getattr(module, getattr(node.value, "id", ""), None), name, None
            )
        if inspect.isclass(value):
            return value if value in self.pool else None
        found = [c for c in self.pool if c.__name__ == name]
        return found[0] if len(found) == 1 and value is None else None

    def function_returns(self, fn: Any) -> Known | None:
        node = _function_node(fn)
        if node is None:
            return OPAQUE
        module = importlib.import_module(fn.__module__)
        if node.returns is not None:
            return self.annotation(node.returns, module)
        if fn is self.get_client or fn.__name__ == "get_client":
            return Known(self.clients or self.pool, False)
        if not self.owns(fn):
            return OPAQUE
        scope = _Scope(self, module, node, None)
        returns = [
            r.value for r in ast.walk(node) if isinstance(r, ast.Return) and r.value
        ]
        kinds = [scope.type_of(value) for value in returns]
        if kinds and all(kind is not None for kind in kinds):
            classes = tuple(
                dict.fromkeys(c for kind in kinds if kind for c in kind.classes)
            )
            return Known(classes, True) if classes else OPAQUE
        return None

    def method_returns(self, owner: Known, name: str) -> Known | None:
        for cls in owner.classes:
            if is_function(cls, name):
                known = self.function_returns(member(cls, name))
                if known is not None:
                    return known
        return None

    def attribute_type(self, owner: Known | None, name: str) -> Known | None:
        """The classes an attribute holds, from annotations, properties or ``self.x =``."""
        if owner is OPAQUE:
            return OPAQUE
        if owner is None:
            return None
        found: list[type] = []
        for cls in owner.classes:
            found += self._declared_attribute(cls, name)
        classes = tuple(dict.fromkeys(found))
        return Known(classes, True) if classes else None

    def _declared_attribute(self, cls: type, name: str) -> list[type]:
        key = (cls, name)
        if key in self._attribute_busy:
            return []
        self._attribute_busy.add(key)
        try:
            found = self._annotated_attribute(cls, name)
            found += self._property_attribute(cls, name)
            found += self._assigned_attribute(cls, name)
        finally:
            self._attribute_busy.discard(key)
        return found

    def _annotated_attribute(self, cls: type, name: str) -> list[type]:
        for base in cls.__mro__:
            hint = vars(base).get("__annotations__", {}).get(name)
            if isinstance(hint, str):
                module = importlib.import_module(base.__module__)
                known = self.annotation(ast.Constant(hint), module)
                return list(known.classes) if known else []
            if inspect.isclass(hint):
                return [hint] if hint in self.pool else []
        return []

    def _property_attribute(self, cls: type, name: str) -> list[type]:
        prop = inspect.getattr_static(cls, name, None)
        if not isinstance(prop, property) or prop.fget is None:
            return []
        known = self.function_returns(prop.fget)
        return list(known.classes) if known else []

    def _assigned_attribute(self, cls: type, name: str) -> list[type]:
        found: list[type] = []
        for base in cls.__mro__:
            if not self.owns(base):
                continue
            module = importlib.import_module(base.__module__)
            for method in vars(base).values():
                node = (
                    _function_node(inspect.unwrap(method))
                    if inspect.isfunction(method)
                    else None
                )
                if node is None:
                    continue
                for assign in ast.walk(node):
                    if _sets_attribute(assign, name) and isinstance(
                        assign, ast.Assign | ast.AnnAssign | ast.AugAssign
                    ):
                        if assign.value is None:
                            continue
                        scope = _Scope(self, module, node, base)
                        known = scope.type_of(assign.value)
                        found += list(known.classes) if known else []
        return found

    # -- the walk ---------------------------------------------------------

    def run(
        self,
        tools: list[tuple[types.ModuleType, ast.FunctionDef | ast.AsyncFunctionDef]],
    ) -> None:
        for module, node in tools:
            self._tool = node.name
            self.visit(module, node, None, _DEPTH)

    def visit(
        self,
        module: types.ModuleType,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        owner: type | None,
        depth: int,
    ) -> None:
        key = (module.__name__, node.name, node.lineno, owner)
        if key in self._seen or depth <= 0:
            return
        self._seen.add(key)
        scope = _Scope(self, module, node, owner)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                self._call(scope, sub, depth)
            elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                self._follow(scope, sub, depth)

    def _follow(self, scope: _Scope, name: ast.Name, depth: int) -> None:
        if name.id in scope.locals:
            return
        for fn in self._functions(getattr(scope.module, name.id, None), 2):
            self._visit_function(fn, None, depth - 1)

    def _functions(self, value: Any, levels: int) -> list[Any]:
        if inspect.isfunction(value) and self.owns(value):
            return [value]
        if levels and isinstance(value, dict | list | tuple | set):
            items = value.values() if isinstance(value, dict) else value
            return [f for item in items for f in self._functions(item, levels - 1)]
        return []

    def _visit_function(self, fn: Any, owner: type | None, depth: int) -> None:
        node = _function_node(fn)
        if node is not None and self.owns(fn):
            self.visit(importlib.import_module(fn.__module__), node, owner, depth)

    def _report(self, scope: _Scope, call: ast.Call, text: str, reason: str) -> None:
        self.findings.append(
            DeadCall(self._tool, scope.module.__name__, call.lineno, text, reason)
        )

    @staticmethod
    def _shape(call: ast.Call) -> tuple[int, list[str]] | None:
        if any(isinstance(a, ast.Starred) for a in call.args):
            return None
        if any(k.arg is None for k in call.keywords):
            return None
        return len(call.args), [k.arg for k in call.keywords if k.arg]

    def _call(self, scope: _Scope, call: ast.Call, depth: int) -> None:
        func = call.func
        if isinstance(func, ast.Attribute):
            self._method_call(scope, call, func, depth)
            return
        target = scope.resolve(func)
        shape = self._shape(call)
        text = ast.unparse(func)
        if inspect.isfunction(target) and self.owns(target) and shape:
            self.checked += 1
            if not binds(target, shape[0], shape[1], False):
                self._report(scope, call, text, "arguments match no signature")
        elif inspect.isclass(target) and target in self.pool and shape:
            self.checked += 1
            init = target.__init__
            if inspect.isfunction(init) and not binds(init, shape[0], shape[1], True):
                self._report(scope, call, text, "arguments match no __init__ signature")

    def _method_call(
        self, scope: _Scope, call: ast.Call, func: ast.Attribute, depth: int
    ) -> None:
        text = ast.unparse(func)
        base = scope.resolve(func.value)
        if isinstance(base, types.ModuleType):
            self._module_call(scope, call, base, func.attr, text)
            return
        owner = scope.type_of(func.value)
        if owner is None or not owner.classes:
            self.unchecked += 1
            self.unchecked_sites.append(text)
            return
        self.checked += 1
        have = [c for c in owner.classes if has_attribute(c, func.attr)]
        if not have:
            names = ", ".join(c.__name__ for c in owner.classes[:3])
            self._report(scope, call, text, f"no class defines it ({names})")
            return
        functions = [c for c in have if is_function(c, func.attr)]
        shape = self._shape(call)
        if shape and functions:
            functions = [
                c
                for c in functions
                if binds(getattr(c, func.attr), *shape, plain=_plain(c, func.attr))
            ]
            if not functions:
                self._report(scope, call, text, "no class accepts these arguments")
                return
        reasons = [placeholder(member(c, func.attr)) for c in functions]
        if functions and all(reasons) and not self._implemented(functions, func.attr):
            self._report(scope, call, text, reasons[0])
        if owner.strict:
            for cls in functions:
                self._visit_function(member(cls, func.attr), cls, depth - 1)

    def _implemented(self, classes: list[type], name: str) -> bool:
        """A subclass of a typed class gives the method a real body."""
        return any(
            issubclass(sub, cls)
            and sub is not cls
            and is_function(sub, name)
            and not placeholder(member(sub, name))
            for sub in self.first_party
            for cls in classes
        )

    def _module_call(
        self,
        scope: _Scope,
        call: ast.Call,
        base: types.ModuleType,
        name: str,
        text: str,
    ) -> None:
        if base.__name__.split(".")[0] != self.package:
            return
        self.checked += 1
        if not hasattr(base, name):
            self._report(scope, call, text, f"module {base.__name__} has no such name")


def _sets_attribute(node: ast.AST, name: str) -> bool:
    """The node is ``self.<name> = value``."""
    return isinstance(node, ast.Assign) and any(
        isinstance(t, ast.Attribute)
        and t.attr == name
        and isinstance(t.value, ast.Name)
        and t.value.id == "self"
        for t in node.targets
    )


def _plain(cls: type, name: str) -> bool:
    return isinstance(inspect.getattr_static(cls, name, None), types.FunctionType)


def _unloaded_findings(unloaded: list[_Unloaded]) -> tuple[list[DeadCall], list[str]]:
    """A module that defines tools and does not import is a finding; others are named."""
    findings: list[DeadCall] = []
    skipped: list[str] = []
    for item in unloaded:
        tools: int | None = 0
        if item.path and item.path.endswith(".py"):
            try:
                tools = len(_tool_nodes(item.path))
            except (OSError, SyntaxError):
                tools = None
        if tools is None or tools > 0:
            what = "tools it may define" if tools is None else f"{tools} tool(s)"
            reason = f"module that defines {what} does not load: {item.reason}"
            findings.append(DeadCall(item.name, item.name, 0, "import", reason))
        else:
            skipped.append(f"{item.name}: {item.reason}")
    return findings, skipped


def dead_calls(resolved: ResolvedConnector) -> Reach:
    """Every call of a served tool that cannot run, and what the check covered."""
    modules, unloaded = _import_package(resolved.package)
    findings, skipped = _unloaded_findings(unloaded)
    roots: list[tuple[types.ModuleType, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for module in modules:
        path = getattr(module, "__file__", None)
        if not path:
            continue
        try:
            roots += [(module, node) for node in _tool_nodes(path)]
        except (OSError, SyntaxError) as exc:
            reason = f"module cannot be parsed: {type(exc).__name__}: {exc}"
            findings.append(
                DeadCall(module.__name__, module.__name__, 0, "parse", reason)
            )
    walker = _Walker(resolved, modules)
    walker.run(roots)
    return Reach(
        findings + walker.findings,
        len(roots),
        walker.checked,
        walker.unchecked,
        walker.unchecked_sites,
        skipped,
    )


def main(argv: list[str] | None = None) -> int:
    """Print the dead calls of the named connector packages; exit 1 on any."""
    packages = sys.argv[1:] if argv is None else argv
    status = 0
    for package in packages:
        reach = dead_calls(resolve_connector(package))
        print(
            f"{package}: tools={reach.tools} checked={reach.checked} "
            f"unchecked={reach.unchecked} dead={len(reach.findings)} "
            f"skipped={len(reach.skipped)}"
        )
        for name in reach.skipped:
            print(f"  skipped {name}")
        for finding in reach.findings:
            print(f"  {finding}")
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
