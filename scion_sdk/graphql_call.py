"""Which GraphQL operation the running call may send (SCION-CONNECTOR-CONTROL-R960.18).

A GraphQL document is judged by its parsed form and never by a search in its text. The
serving gate judges the call, and the GraphQL client asks here before it sends: what goes
out is the operation that was judged. The module stands outside the MCP package because
the client must ask it, also in an installation without MCP.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, NamedTuple

from scion_sdk.exceptions import RefusalError

__all__ = [
    "GRAPHQL_DOCUMENTS",
    "GraphQLOperation",
    "graphql_documents",
    "graphql_operation",
    "graphql_scope",
    "handed_over",
    "require_judged_operation",
    "stated_documents",
]

#: A longer document is not judged, so it asks.
_MAX_TOKENS = 20_000
#: The same in characters: the parser reads a long text of few tokens for seconds.
_MAX_CHARACTERS = 200_000
#: The mark of :func:`graphql_documents` on a function.
GRAPHQL_DOCUMENTS = "__scion_graphql_documents__"


class GraphQLOperation(NamedTuple):
    """The one operation of a document that a server runs."""

    #: The document as the parser reads it: layout and comments do not count.
    document: str
    name: str | None
    #: ``query``, or the kind of the first operation in the document that is none.
    kind: str

    @property
    def reads(self) -> bool:
        """Whether nothing in the document can change something."""
        return self.kind == "query"


def graphql_operation(
    document: Any, operation_name: Any = None
) -> GraphQLOperation | None:
    """The operation that ``document`` runs, or ``None`` when that is not certain.

    It is not certain when there is no text, the text does not parse, it defines
    something else than operations and fragments, it holds several operations and
    ``operation_name`` names none of them, or the name fits none or more than one.
    Next to a mutation or a subscription no query counts as a read: a server that
    ignores the name would run the other one.
    """
    from graphql import (
        FragmentDefinitionNode,
        GraphQLError,
        OperationDefinitionNode,
        parse,
        print_ast,
    )

    if not isinstance(document, str) or not isinstance(operation_name, str | None):
        return None
    if len(document) > _MAX_CHARACTERS:
        return None
    try:
        parsed = parse(document, no_location=True, max_tokens=_MAX_TOKENS)
        text = print_ast(parsed)
    except (GraphQLError, RecursionError):
        return None
    operations = []
    for definition in parsed.definitions:
        if isinstance(definition, OperationDefinitionNode):
            operations.append(definition)
        elif not isinstance(definition, FragmentDefinitionNode):
            return None
    names = [each.name.value if each.name else None for each in operations]
    chosen = [name for name in names if not operation_name or name == operation_name]
    if len(chosen) != 1:
        return None
    kinds = [str(each.operation.value) for each in operations]
    other = next((kind for kind in kinds if kind != "query"), "query")
    return GraphQLOperation(text, chosen[0], other)


def graphql_documents(*documents: str) -> Callable[[Any], Any]:
    """State the documents that a tool, or a client method, sends to change something.

    A call that runs as a plain write sends these and queries, and nothing else: the
    statement of the write was made with exactly these documents in view.

    Raises:
        ValueError: a document has no text, no certain operation, or more than one.
    """
    found = []
    for document in documents:
        operation = graphql_operation(document)
        if operation is None:
            raise ValueError(
                "graphql_documents takes documents with one operation each"
            )
        found.append(operation)

    def declare(target: Any) -> Any:
        setattr(target, GRAPHQL_DOCUMENTS, frozenset(found))
        return target

    return declare


def stated_documents(target: Any) -> frozenset[GraphQLOperation]:
    """The documents that :func:`graphql_documents` states for ``target``."""
    held = getattr(target, GRAPHQL_DOCUMENTS, None)
    return held if isinstance(held, frozenset) else frozenset()


@dataclass(frozen=True)
class _Allowed:
    """What the running call may send; ``any`` after an approval of the call."""

    any: bool = False
    only: GraphQLOperation | None = None
    documents: frozenset[GraphQLOperation] = frozenset()


_allowed: ContextVar[_Allowed | None] = ContextVar(
    "scion_graphql_allowed", default=None
)


#: Set in a worker thread that work outside every served call was handed to.
_outside: ContextVar[bool] = ContextVar("scion_graphql_outside", default=False)


class _Running:
    """How many served calls this process runs now, for a thread without their context."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.calls = 0
        self.served = False

    def add(self, number: int) -> None:
        with self._lock:
            self.calls += number
            self.served = True

    def may_be_late(self) -> bool:
        """Whether code without a context can still be work of a served call.

        A thread can live longer than the call that started it.
        """
        late = threading.current_thread() is not threading.main_thread()
        return self.calls > 0 or (self.served and late and not _outside.get())


_running = _Running()


@contextmanager
def graphql_scope(
    *,
    reads: bool,
    judged: object = None,
    approved: bool = False,
    documents: frozenset[GraphQLOperation] = frozenset(),
) -> Iterator[None]:
    """Within the block, only what the gate judged may be sent.

    ``judged`` is what the gate judged the call by. When it is an operation, exactly
    this one may go out. Otherwise a call that ``reads`` sends queries, an ``approved``
    one sends what it does, and any other one sends queries and its ``documents``.
    """
    if isinstance(judged, GraphQLOperation):
        allowed = _Allowed(only=judged)
    elif reads:
        allowed = _Allowed()
    else:
        allowed = _Allowed(any=approved, documents=documents)
    token = _allowed.set(allowed)
    _running.add(1)
    try:
        yield
    finally:
        _running.add(-1)
        _allowed.reset(token)


def handed_over[T](call: Callable[[], T]) -> Callable[[], T]:
    """``call`` for a worker thread that runs it with a copy of the present context.

    Work outside a served call, as at the start or in a job of the server, stays
    outside one in its worker.
    """
    if _allowed.get() is not None or _running.may_be_late():
        return call

    def run() -> T:
        _outside.set(True)
        return call()

    return run


def require_judged_operation(document: str, operation_name: str | None) -> None:
    """Refuse a document that the running call was not judged by.

    Every client that sends GraphQL calls this directly before it sends. A thread that
    was started without the context of its call cannot say which call it serves: from the
    first served call on it sends queries only, also after that call has ended.

    Raises:
        RefusalError: ``graphql_not_judged`` or ``graphql_not_a_read``.
    """
    allowed = _allowed.get()
    if allowed is None and not _running.may_be_late():
        return
    if allowed is not None and allowed.any:
        return
    sent = graphql_operation(document, operation_name)
    if allowed is not None and allowed.only is not None:
        if sent != allowed.only:
            raise RefusalError(
                "graphql_not_judged",
                "the GraphQL operation is not the one this call was judged by",
            )
        return
    if sent is not None and sent.reads:
        return
    if allowed is None:
        raise RefusalError(
            "graphql_not_judged",
            "a thread without the context of its call sends queries only; start it with "
            "run_blocking or with a copy of the context",
        )
    if not allowed.documents:
        raise RefusalError(
            "graphql_not_a_read",
            "a call that reads sends only a GraphQL document with one known query, and a "
            "plain write states its documents with graphql_documents",
        )
    if sent not in allowed.documents:
        raise RefusalError(
            "graphql_not_judged",
            "the GraphQL document is none of those that this write states",
        )
