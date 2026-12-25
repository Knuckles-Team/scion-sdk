"""Tools that return an error as an answer, found in the source.

A tool that returns ``{"error": ...}`` tells its caller that the call succeeded. The check
names each place, so that the tool raises the error, or returns the error mark
(SCION-CONNECTOR-CONTROL-R967.1). It reads the tool functions and the functions of the same
module whose answer a tool returns. A dictionary with any other key is data.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator

from scion_sdk.connector import ResolvedConnector
from scion_sdk.testing.dispatch_reach import _import_package, _tool_nodes

__all__ = ["returned_errors"]

_Function = ast.FunctionDef | ast.AsyncFunctionDef


def _returns(function: _Function) -> Iterator[ast.expr]:
    """What ``function`` returns itself, without the functions defined inside it."""
    open_nodes: list[ast.AST] = list(function.body)
    while open_nodes:
        node = open_nodes.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
            continue
        if isinstance(node, ast.Return) and node.value is not None:
            yield node.value
        open_nodes.extend(ast.iter_child_nodes(node))


def _error_only(value: ast.expr) -> bool:
    return isinstance(value, ast.Dict) and [
        key.value if isinstance(key, ast.Constant) else None for key in value.keys
    ] == ["error"]


def _called(value: ast.expr) -> str:
    call = value.value if isinstance(value, ast.Await) else value
    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
        return call.func.id
    return ""


def _in_module(path: str) -> Iterator[int]:
    with open(path, encoding="utf-8") as handle:
        body = ast.parse(handle.read()).body
    known = {
        node.name: node
        for node in body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    for tool in _tool_nodes(path):
        for value in _returns(tool):
            if _error_only(value):
                yield value.lineno
            elif helper := known.get(_called(value)):
                yield from (v.lineno for v in _returns(helper) if _error_only(v))


def returned_errors(resolved: ResolvedConnector) -> list[str]:
    """``module:line`` of each answer of a tool that holds an error and nothing else."""
    modules, _ = _import_package(resolved.package)
    return [
        f"{module.__name__}:{line}"
        for module in modules
        if getattr(module, "__file__", None)
        for line in sorted(set(_in_module(str(module.__file__))))
    ]
