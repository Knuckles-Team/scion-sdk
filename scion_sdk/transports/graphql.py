"""The shared GraphQL client for connectors (SCION-CONNECTOR-CONTROL-R030.1).

One client owns the GraphQL transport for every connector with a GraphQL
backend: the endpoint, an auth header strategy (bearer, token or basic), the
TLS profile from :func:`scion_sdk.tls.resolve.resolve_tls_profile`,
a request timeout, a bounded retry on HTTP 429 and 5xx (a mutation retries
only with a caller idempotency key, SCION-CONNECTOR-CONTROL-R030.1.1), a
cursor pagination helper, and a sync and an async execute.

A failure never carries the server's error text or the request: it raises
:class:`GraphQLExecutionError`, whose message names only the exception class,
and whose :meth:`GraphQLExecutionError.payload` matches
:func:`scion_sdk.mcp.graphql.graphql_failure_payload` (class and
correlation id). The exception message is not logged.

Install the ``graphql`` extra: ``scion-sdk[graphql]``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from functools import partial
from typing import TYPE_CHECKING, Any

import anyio

from scion_sdk.exceptions import ParameterError
from scion_sdk.graphql_call import handed_over, require_judged_operation
from scion_sdk.tls.profile import ResolvedTLSProfile
from scion_sdk.tls.resolve import resolve_tls_profile
from scion_sdk.transports._graphql_client import _build_profiled_client
from scion_sdk.transports._graphql_pagination import (
    _connection_at,
    _connection_nodes,
    _next_cursor,
)
from scion_sdk.transports._graphql_support import (
    RETRYABLE_STATUS,
    ErrorClassifier,
    GraphQLAuth,
    GraphQLExecutionError,
    _retry_or_failure,
)

if TYPE_CHECKING:
    from graphql import OperationType

__all__ = [
    "RETRYABLE_STATUS",
    "GraphQLAuth",
    "GraphQLClient",
    "GraphQLExecutionError",
    "GraphQLMutationRefused",
]

_logger = logging.getLogger(__name__)


class GraphQLMutationRefused(ParameterError):
    """A read-only client was given a mutation or subscription document."""

    code = "GRAPHQL_MUTATION_REFUSED"

    def __init__(self) -> None:
        super().__init__(self.code)


def _document_operations(document: str) -> frozenset[OperationType] | None:
    """The operation kinds a document declares, or ``None`` when it does not parse."""
    from graphql import GraphQLError, OperationDefinitionNode, parse

    try:
        parsed = parse(document)
    except GraphQLError:
        return None
    return frozenset(
        definition.operation
        for definition in parsed.definitions
        if isinstance(definition, OperationDefinitionNode)
    )


def _beyond_query(operations: frozenset[OperationType]) -> bool:
    """Whether a parsed document declares an operation that is not a query."""
    from graphql import OperationType

    return any(operation is not OperationType.QUERY for operation in operations)


def _refuse_non_query(document: str) -> None:
    """Refuse a mutation or subscription document (SCION-SOURCE-INGEST-R911.1).

    The ``graphql_query`` registration resolves to this client (R911.1), and the
    served proof of one bounded read-only query is R911.2.
    """
    operations = _document_operations(document)
    if operations is not None and _beyond_query(operations):
        raise GraphQLMutationRefused
    # A document that does not parse is not proven a write; it fails in
    # ``gql`` before any request.


def _is_write_document(document: str) -> bool:
    """Whether the document may carry side effects and must not be retried blindly.

    A mutation or subscription document is a write. A document that does not
    parse is never proven query-only and takes the write path (fail closed,
    SCION-CONNECTOR-CONTROL-R030.1.1).
    """
    operations = _document_operations(document)
    return operations is None or _beyond_query(operations)


class GraphQLClient:
    """One GraphQL endpoint with auth, TLS, timeout and bounded retry.

    Args:
        endpoint: The full GraphQL URL.
        auth: The auth header strategy; no auth header when omitted.
        headers: Extra static headers (for example an ``Origin``).
        tls_profile: A resolved TLS profile; resolved from ``tls_service``
            when omitted.
        tls_service: The settings prefix for ``resolve_tls_profile``.
        timeout: Seconds per request.
        max_retries: Extra attempts after a 429/5xx response (bounded).
        backoff: Base seconds for exponential backoff between attempts.
        fetch_schema: Fetch the schema by introspection on first use and
            validate documents locally; :attr:`schema` then holds it.
        sleep: Injected for tests.
        read_only: Refuse any mutation or subscription document with
            ``GRAPHQL_MUTATION_REFUSED`` before a request is made.
        error_classifier: Optional pure function from the query-error entries
            to one closed category, for servers that send no error codes;
            only the returned category is kept.
    """

    def __init__(
        self,
        endpoint: str,
        *,
        auth: GraphQLAuth | None = None,
        headers: Mapping[str, str] | None = None,
        tls_profile: ResolvedTLSProfile | None = None,
        tls_service: str = "graphql",
        timeout: float = 30.0,
        max_retries: int = 2,
        backoff: float = 0.5,
        fetch_schema: bool = False,
        sleep: Callable[[float], None] = time.sleep,
        error_classifier: ErrorClassifier | None = None,
        read_only: bool = False,
    ) -> None:
        if not endpoint:
            raise ParameterError("GraphQL endpoint is required")
        if max_retries < 0 or max_retries > 10:
            raise ParameterError("max_retries must be between 0 and 10")
        self.endpoint = endpoint
        self.auth = auth or GraphQLAuth.none()
        self.headers: dict[str, str] = {**dict(headers or {}), **self.auth.headers()}
        self.tls_profile = tls_profile or resolve_tls_profile(tls_service)
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.fetch_schema = fetch_schema
        self._sleep = sleep
        self._classifier = error_classifier
        self.read_only = read_only
        self.last_partial_error_count = 0
        self._client: Any = None

    # -- transport -----------------------------------------------------------
    def _build_client(self) -> Any:
        return _build_profiled_client(
            self.endpoint,
            headers=self.headers,
            profile=self.tls_profile,
            timeout=self.timeout,
            fetch_schema=self.fetch_schema,
        )

    @property
    def client(self) -> Any:
        """The underlying protocol client, built on first use."""
        if self._client is None:
            self._client = self._build_client()
        return self._client

    @property
    def schema(self) -> Any:
        """The introspected schema (``fetch_schema=True``), else ``None``."""
        return getattr(self.client, "schema", None)

    # -- execute -------------------------------------------------------------
    def _attempt(
        self,
        document: str,
        variables: Mapping[str, Any] | None,
        operation_name: str | None,
        allow_partial: bool,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        from gql import gql

        query = gql(document)
        extra_args: dict[str, Any] | None = None
        if idempotency_key is not None:
            # One key for every attempt of the call: a server that honors it
            # deduplicates the retries (SCION-CONNECTOR-CONTROL-R030.1.1).
            extra_args = {
                "headers": {**self.headers, "Idempotency-Key": idempotency_key}
            }
        if not allow_partial:
            self.last_partial_error_count = 0
            result = self.client.execute(
                query,
                variable_values=dict(variables) if variables else None,
                operation_name=operation_name,
                extra_args=extra_args,
            )
            return dict(result)
        execution = self.client.execute(
            query,
            variable_values=dict(variables) if variables else None,
            operation_name=operation_name,
            get_execution_result=True,
            extra_args=extra_args,
        )
        errors = getattr(execution, "errors", None) or []
        self.last_partial_error_count = len(errors)
        if errors:
            _logger.warning(
                "GraphQL returned %d field-level error(s); using partial data",
                len(errors),
            )
        data = getattr(execution, "data", None)
        if not isinstance(data, dict):
            raise ParameterError("GraphQL returned no usable data")
        return data

    def execute(
        self,
        document: str,
        variables: Mapping[str, Any] | None = None,
        operation_name: str | None = None,
        *,
        allow_partial: bool = False,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Run one query or mutation and return its ``data``.

        ``allow_partial`` returns usable data when the server also reports
        field-level errors; the error content is never returned or logged.

        A document that declares only query operations retries HTTP 429 and
        5xx with the bounded backoff. A mutation or subscription document
        never retries unless ``idempotency_key`` names a non-empty key the
        server honors: the first failure then raises after exactly one
        attempt, and with a key every attempt carries the same key as an
        ``Idempotency-Key`` header (SCION-CONNECTOR-CONTROL-R030.1.1).

        Raises:
            GraphQLExecutionError: the request failed after bounded retries.
            RefusalError: the served call was not judged by this operation
                (SCION-CONNECTOR-CONTROL-R960.18).
        """
        require_judged_operation(document, operation_name)
        if self.read_only:
            _refuse_non_query(document)
        write = _is_write_document(document)
        key = idempotency_key if idempotency_key and idempotency_key.strip() else None
        attempt = 0
        while True:
            try:
                return self._attempt(
                    document,
                    variables,
                    operation_name,
                    allow_partial,
                    idempotency_key=key,
                )
            except Exception as exc:
                failure = _retry_or_failure(
                    exc,
                    attempt,
                    max_retries=self.max_retries,
                    backoff=self.backoff,
                    sleep=self._sleep,
                    classifier=self._classifier,
                    retries_allowed=not write or key is not None,
                )
            if failure is not None:
                raise failure
            attempt += 1

    async def execute_async(
        self,
        document: str,
        variables: Mapping[str, Any] | None = None,
        operation_name: str | None = None,
        *,
        allow_partial: bool = False,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """:meth:`execute` on a worker thread, for async tools."""

        run = partial(
            self.execute,
            document,
            variables,
            operation_name,
            allow_partial=allow_partial,
            idempotency_key=idempotency_key,
        )
        return await anyio.to_thread.run_sync(handed_over(run))

    # -- pagination ----------------------------------------------------------
    def paginate(
        self,
        document: str,
        connection_path: Sequence[str],
        variables: Mapping[str, Any] | None = None,
        *,
        cursor_variable: str = "after",
        max_pages: int = 100,
    ) -> Iterator[dict[str, Any]]:
        """Yield each node of a cursor connection across pages.

        ``connection_path`` names the keys from ``data`` to the connection
        (for example ``("project", "issues")``). The connection carries
        ``nodes`` (or ``edges[].node``) and ``pageInfo{hasNextPage endCursor}``.
        Stops after ``max_pages`` pages, so a server that never ends is bounded.
        """
        page_variables = dict(variables or {})
        for _ in range(max_pages):
            data = _connection_at(
                self.execute(document, page_variables), connection_path
            )
            if data is None:
                return
            yield from _connection_nodes(data)
            cursor = _next_cursor(data)
            if cursor is None:
                return
            page_variables[cursor_variable] = cursor

    def close(self) -> None:
        """Release the transport session and runtime-only TLS material."""
        client = self._client
        if client is not None and hasattr(client, "session"):
            try:
                client.close_sync()
            except Exception:  # best-effort release; upstream details may be secret
                _logger.debug("GraphQL client close failed")
        self.tls_profile.cleanup()
