"""Which GraphQL operation the running call may send (SCION-CONNECTOR-CONTROL-R960.18).

A GraphQL document is judged by its parsed form and never by a search in its text. The
serving gate judges the call, and the GraphQL client asks here before it sends: what goes
out is the operation that was judged. The module stands outside the MCP package because
the client must ask it, also in an installation without MCP.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, NamedTuple

from scion_sdk.exceptions import RefusalError

__all__ = [
    "GraphQLOperation",
    "graphql_operation",
    "graphql_scope",
    "require_judged_operation",
]

#: A longer document is not judged, so it asks.
_MAX_TOKENS = 20_000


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


#: The judged operation, ``True`` for any query, ``False`` when no rule holds.
_allowed: ContextVar[GraphQLOperation | bool] = ContextVar(
    "scion_graphql_allowed", default=False
)


@contextmanager
def graphql_scope(*, reads: bool, judged: object = None) -> Iterator[None]:
    """Within the block, only what the gate judged may be sent.

    ``judged`` is what the gate judged the call by. When it is an operation, exactly
    this one may go out; otherwise a call that ``reads`` may send queries only.
    """
    allowed = judged if isinstance(judged, GraphQLOperation) else reads
    token = _allowed.set(allowed)
    try:
        yield
    finally:
        _allowed.reset(token)


def require_judged_operation(document: str, operation_name: str | None) -> None:
    """Refuse a document that the running call was not judged by.

    Every client that sends GraphQL calls this directly before it sends. Outside a
    served call it refuses nothing.

    Raises:
        RefusalError: ``graphql_not_judged`` or ``graphql_not_a_read``.
    """
    allowed = _allowed.get()
    if allowed is False:
        return
    sent = graphql_operation(document, operation_name)
    if isinstance(allowed, GraphQLOperation):
        if sent != allowed:
            raise RefusalError(
                "graphql_not_judged",
                "the GraphQL operation is not the one this call was judged by",
            )
    elif sent is None or not sent.reads:
        raise RefusalError(
            "graphql_not_a_read",
            "a call that reads sends only a GraphQL document with one known query",
        )
