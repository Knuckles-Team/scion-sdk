"""Class facts for the served-tool reachability check (SCION-CONNECTOR-CONTROL-R916.10)."""

from __future__ import annotations

import ast
import enum
import inspect
import textwrap
import types
from dataclasses import dataclass
from functools import cache
from typing import Any

from pydantic import BaseModel

__all__ = [
    "OPAQUE",
    "Known",
    "binds",
    "has_attribute",
    "is_data_class",
    "is_function",
    "member",
    "placeholder",
]


@dataclass(frozen=True)
class Known:
    """The classes a receiver can hold.

    ``strict`` is true when an annotation or a constructor named them; it is
    false when the name alone says the receiver is a client of the package.
    No class at all means the value is known and outside the package.
    """

    classes: tuple[type, ...]
    strict: bool


OPAQUE = Known((), True)


def is_data_class(cls: type) -> bool:
    """A model, enum, exception or container: a value, not a client."""
    return issubclass(cls, BaseModel | enum.Enum | BaseException | dict | list) or bool(
        getattr(cls, "__required_keys__", None)
    )


@cache
def _self_attributes(cls: type) -> frozenset[str]:
    """Names a class sets on ``self`` or annotates: attributes that ``dir`` misses."""
    names: set[str] = set()
    for base in cls.__mro__:
        names.update(getattr(base, "__annotations__", {}))
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(base)))
        except (OSError, TypeError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)
                and node.value.id in {"self", "cls"}
            ):
                names.add(node.attr)
    return frozenset(names)


def has_attribute(cls: type, name: str) -> bool:
    """The class has the attribute, or answers any attribute itself."""
    if name in dir(cls) or name in _self_attributes(cls):
        return True
    package = cls.__module__.split(".")[0]
    return any(
        "__getattr__" in vars(base) or "__getattribute__" in vars(base)
        for base in cls.__mro__
        if base.__module__.split(".")[0] == package
    )


def is_function(cls: type, name: str) -> bool:
    """The attribute is a method, static method or class method."""
    found = inspect.getattr_static(cls, name, None)
    return isinstance(found, types.FunctionType | staticmethod | classmethod)


def member(cls: type, name: str) -> Any:
    """The plain function behind a method, static method or class method."""
    return inspect.unwrap(getattr(cls, name))


def binds(fn: Any, positional: int, keywords: list[str], plain: bool) -> bool:
    """The call shape fits the signature; ``plain`` adds the ``self`` argument."""
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return True
    args: list[Any] = [None] * (positional + (1 if plain else 0))
    try:
        signature.bind(*args, **dict.fromkeys(keywords))
    except TypeError:
        return False
    return True


def _literal(node: ast.expr | None) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Dict):
        return all(
            k is not None and _literal(k) and _literal(v)
            for k, v in zip(node.keys, node.values, strict=True)
        )
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        return all(_literal(e) for e in node.elts)
    return False


def _body(
    fn: Any,
) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, list[ast.stmt]] | None:
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError):
        return None
    node = tree.body[0] if tree.body else None
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return None
    docless = [
        s
        for s in node.body
        if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))
    ]
    return node, docless


def placeholder(fn: Any) -> str:
    """Why ``fn`` does no work, or an empty string when it does."""
    parts = _body(fn)
    if parts is None or len(parts[1]) != 1:
        return ""
    node, (stmt,) = parts
    if isinstance(stmt, ast.Raise) and "NotImplemented" in ast.unparse(stmt):
        return "raises NotImplementedError"
    params = [
        a.arg
        for a in node.args.args + node.args.kwonlyargs
        if a.arg not in {"self", "cls"}
    ]
    value = stmt.value if isinstance(stmt, ast.Return) else None
    filled = isinstance(value, ast.Dict | ast.List | ast.Tuple) and bool(
        value.keys if isinstance(value, ast.Dict) else value.elts
    )
    if filled and _literal(value) and params:
        return "returns a constant for any input"
    return ""
