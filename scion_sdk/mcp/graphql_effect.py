"""One rule for each tool that takes a GraphQL document (SCION-CONNECTOR-CONTROL-R960.18).

GraphQL sends a query and a mutation by the same HTTP method, so the document decides and
not the method. A query runs as a read. Every other document asks, and so does one whose
operation is not certain.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any

from scion_sdk.graphql_call import graphql_operation
from scion_sdk.mcp.dispatch_effect import CallClass, DispatchEffect, effect_by_call

__all__ = ["graphql_effect"]

#: Arguments that make a server take a stored document in place of the given text.
_REFERENCES = frozenset(
    {
        "docid",
        "documentid",
        "extensions",
        "hash",
        "id",
        "operationid",
        "persistedquery",
        "persistedqueryid",
        "queryhash",
        "queryid",
        "sha256hash",
    }
)


def graphql_effect(
    *, document: str = "query", operation_name: str = "operation_name"
) -> Callable[[Any], Any]:
    """Declare that the GraphQL document in the arguments decides what a call does.

    ``document`` and ``operation_name`` name the parameters that hold the text and the
    name of its operation. The tool must be declared destructive and must declare its
    consequences, as with :func:`~scion_sdk.mcp.dispatch_effect.effect_by_call`. The
    call then sends only the judged operation: the SDK client refuses every other one.

    Raises:
        ValueError: the tool or the client method has no parameter ``document``.
    """

    def classify(arguments: Mapping[str, Any]) -> CallClass | None:
        for name, value in arguments.items():
            if name.replace("_", "").casefold() in _REFERENCES and value:
                return None
        judged = graphql_operation(
            arguments.get(document), arguments.get(operation_name) or None
        )
        if judged is None:
            return None
        effect = DispatchEffect.READ if judged.reads else DispatchEffect.DESTRUCTIVE
        return CallClass(effect, state=judged)

    def declare(target: Any) -> Any:
        if document not in inspect.signature(target).parameters:
            raise ValueError(f"graphql_effect: {document!r} is no parameter")
        return effect_by_call(classify)(target)

    return declare
