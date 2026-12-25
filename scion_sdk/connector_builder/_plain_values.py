"""Which expressions of a function are plain data, by what its source shows.

The proof of an ingest tool (:mod:`scion_sdk.connector_builder.ingest_proof`) accepts a
call, an item write or an attribute only on data. Nothing is data because of its name: a
value counts when it is written out, when a computation without effects gives it, when an
operation that reads returned it, when its annotation says a plain type, or when every
caller hands data in. An object of any other origin may be a service.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable

__all__ = ["PlainValues", "plain_annotation"]

_PLAIN_TYPE = re.compile(
    r"\b(str|bytes|int|float|bool|complex|None|Any|object|Literal|Optional|Union|Annotated"
    r"|Dict|List|Set|Tuple|dict|list|set|frozenset|tuple|Mapping|MutableMapping|Sequence"
    r"|MutableSequence|Collection|Iterable|Iterator|typing|collections|abc|datetime|date"
    r"|timedelta|Decimal|UUID|Path|PurePath|PurePosixPath|JsonValue|TypedDict)\b"
)
_CONTAINER = re.compile(
    r"\b(str|bytes|int|float|bool|dict|list|set|frozenset|tuple|Dict|List|Set|Tuple"
    r"|Mapping|MutableMapping|Sequence|Collection|Iterable|Iterator|datetime|date"
    r"|timedelta|Decimal|UUID|Path|PurePath|PurePosixPath|JsonValue)\b"
)
_WRITTEN_OUT = (
    ast.Constant,
    ast.JoinedStr,
    ast.FormattedValue,
    ast.Compare,
    ast.Lambda,
)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def plain_annotation(annotation: ast.expr | None, *, wire: bool = False) -> bool:
    """Whether an annotation names plain types only, and at least one real one.

    ``Any`` can hide a service, so it counts only for what arrives over the ``wire``.
    """
    if annotation is None:
        return False
    if not wire and re.search(r"\b(Any|object)\b", ast.unparse(annotation)):
        return False
    said = re.sub(r"(['\"]).*?\1", "", ast.unparse(annotation).split("Field(")[0])
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        said = annotation.value
    return bool(_CONTAINER.search(said)) and not re.search(
        r"[A-Za-z_]\w*", _PLAIN_TYPE.sub("", said)
    )


class PlainValues:
    """The data of one function.

    ``computes`` says of a call whether it gives data; ``known`` whether a name that the
    function does not bind holds data.
    """

    def __init__(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        given: Iterable[str],
        computes: Callable[[ast.Call, PlainValues], bool],
        known: Callable[[str], bool],
        wire: bool = False,
    ) -> None:
        self._computes = computes
        self._wire = wire
        self._known = known
        self._bound: dict[str, list[ast.expr | None]] = {}
        self._given = set(given)
        self._busy: set[str] = set()
        self._collect(node)

    def _bind(self, target: ast.AST, value: ast.expr | None) -> None:
        """``target`` gets ``value``; ``None`` is a value that nobody can answer for."""
        if isinstance(target, ast.Name):
            self._bound.setdefault(target.id, []).append(value)
        elif isinstance(target, ast.Tuple | ast.List):
            for each in target.elts:
                self._bind(each, value)
        elif isinstance(target, ast.Starred):
            self._bind(target.value, value)

    def _collect(self, node: ast.AST) -> None:
        for each in ast.walk(node):
            if isinstance(each, _FUNCTIONS):
                self._parameters(each.args)
            if isinstance(each, ast.Assign):
                for target in each.targets:
                    self._bind(target, each.value)
            elif isinstance(each, ast.AnnAssign | ast.NamedExpr | ast.AugAssign):
                self._bind(each.target, each.value)
            elif isinstance(each, ast.For | ast.AsyncFor | ast.comprehension):
                self._bind(each.target, each.iter)
            elif isinstance(each, ast.withitem) and each.optional_vars is not None:
                self._bind(each.optional_vars, None)
            elif isinstance(each, ast.ExceptHandler) and each.name:
                self._given.add(each.name)

    def _parameters(self, args: ast.arguments) -> None:
        for each in (*args.posonlyargs, *args.args, *args.kwonlyargs):
            if each.arg in self._given or plain_annotation(
                each.annotation, wire=self._wire
            ):
                self._given.add(each.arg)
            else:
                self._bind(ast.Name(each.arg), None)
        for rest in (args.vararg, args.kwarg):
            if rest is not None and not plain_annotation(
                rest.annotation, wire=self._wire
            ):
                self._bind(ast.Name(rest.arg), None)
            elif rest is not None:
                self._given.add(rest.arg)

    def name(self, name: str) -> bool:
        """Whether every value that this name can hold is data."""
        if name in self._busy:
            return True  # ``x = x.strip()``: the other values decide.
        if name not in self._bound:
            return name in self._given or self._known(name)
        self._busy.add(name)
        try:
            return all(
                value is not None and self.holds(value) for value in self._bound[name]
            )
        finally:
            self._busy.discard(name)

    def holds(self, node: ast.expr) -> bool:
        """Whether ``node`` is data."""
        if isinstance(node, _WRITTEN_OUT):
            return True
        if isinstance(node, ast.Name):
            return self.name(node.id)
        if isinstance(node, ast.Call):
            return self._computes(node, self)
        if isinstance(
            node,
            ast.Await | ast.Starred | ast.Subscript | ast.Attribute | ast.NamedExpr,
        ):
            return self.holds(node.value)
        if isinstance(node, ast.Dict):
            return all(map(self.holds, node.values))
        parts: list[ast.expr] = []
        if isinstance(node, ast.List | ast.Tuple | ast.Set):
            parts = node.elts
        elif isinstance(node, ast.BoolOp):
            parts = node.values
        elif isinstance(node, ast.BinOp):
            parts = [node.left, node.right]
        elif isinstance(node, ast.UnaryOp):
            parts = [node.operand]
        elif isinstance(node, ast.IfExp):
            parts = [node.body, node.orelse]
        elif isinstance(node, ast.ListComp | ast.SetComp | ast.GeneratorExp):
            parts = [node.elt]
        elif isinstance(node, ast.DictComp):
            parts = [node.key, node.value]
        else:
            return False
        return all(map(self.holds, parts))
