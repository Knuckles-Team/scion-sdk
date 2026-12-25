"""The MCP transport: sessions over streamable HTTP, stdio, or in process.

The reference :class:`~scion_sdk.ports.transport.Transport`. Every
session collects the server's change notifications and can open a
``subscriptions/listen`` stream (see
:class:`~scion_sdk.ports.change_source.ChangeSource`).
"""

# ruff: noqa: E402
from __future__ import annotations

from scion_sdk.extras import require_mcp_extra

require_mcp_extra("scion_sdk.transports.mcp")

import functools
import os
import ssl
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import anyio
import httpx2
from fastmcp import Client
from fastmcp.client.transports import (
    SSETransport,
    StreamableHttpTransport,
    infer_transport,
)

from scion_sdk.httpsupport.rate_limit import RateLimiter
from scion_sdk.ports.session import McpSession, TransportEndpoint
from scion_sdk.transports.mcp_changes import ChangeFeed
from scion_sdk.transports.mcp_session import McpClientSession

__all__ = ["HttpClientFactory", "McpTransport", "client_target"]

#: Builds the HTTP client of one session. The MCP library calls it by keyword with
#: ``headers``, ``timeout`` and ``auth``, and may add more.
HttpClientFactory = Callable[..., httpx2.AsyncClient]


def _changed(path: str) -> tuple[str, int]:
    try:
        return path, os.stat(path).st_mtime_ns
    except OSError:
        return path, 0


def _trusted() -> tuple[tuple[str, int], ...]:
    """Where the trusted authorities lie, and when they changed last."""
    paths = ssl.get_default_verify_paths()
    return (
        _changed(os.environ.get("SSL_CERT_FILE") or paths.openssl_cafile),
        _changed(os.environ.get("SSL_CERT_DIR") or paths.openssl_capath),
    )


@functools.lru_cache(maxsize=1)
def _context(_store: tuple[tuple[str, int], ...]) -> ssl.SSLContext:
    return httpx2.create_ssl_context()


def _http_client(
    headers: dict[str, str] | None = None,
    timeout: httpx2.Timeout | None = None,
    auth: httpx2.Auth | None = None,
    follow_redirects: bool = False,
) -> httpx2.AsyncClient:
    """The HTTP client of one session, like the default one of the MCP library.

    Reading the trusted authorities costs more than a request, so all sessions of a
    process share them until their file changes. ``follow_redirects`` is taken and not
    applied: the MCP library follows a redirect itself, and only within one origin. A read
    has no limit here, because the session bounds each request.
    """
    del follow_redirects
    return httpx2.AsyncClient(
        headers=headers,
        timeout=timeout or httpx2.Timeout(30.0, read=None),
        auth=auth,
        verify=_context(_trusted()),
    )


def _http_target(url: str, http_client: HttpClientFactory | None) -> Any:
    transport = infer_transport(url)
    if http_client is not None:
        return _with_client(transport, http_client)
    if isinstance(transport, StreamableHttpTransport):
        transport.httpx_client_factory = _http_client
    return transport


def _with_client(transport: Any, http_client: HttpClientFactory) -> Any:
    """The transport over the caller's client, never silently over another one."""
    if not isinstance(transport, (StreamableHttpTransport, SSETransport)):
        kind = type(transport).__name__
        raise TypeError(f"{kind} takes no HTTP client of the caller")
    transport.httpx_client_factory = http_client
    return transport


def client_target(
    endpoint: TransportEndpoint, *, http_client: HttpClientFactory | None = None
) -> Any:
    """The FastMCP client target for an endpoint.

    ``http_client`` builds the HTTP client of a URL endpoint in place of the default one.
    """
    if endpoint.in_process is not None:
        return endpoint.in_process
    if endpoint.url:
        return _http_target(endpoint.url, http_client)
    server = {
        "command": endpoint.command,
        "args": list(endpoint.args),
        "env": dict(endpoint.env),
    }
    return {"mcpServers": {"connector": server}}


class McpTransport:
    """Opens :class:`McpClientSession` sessions to MCP servers.

    ``http_client`` builds the HTTP client of every session to a URL endpoint, for a
    caller with rules of its own about where a request may go. The other endpoints open
    no HTTP connection and do not use it.
    """

    name = "mcp"

    def __init__(self, *, http_client: HttpClientFactory | None = None) -> None:
        self._http_client = http_client

    def session(
        self, endpoint: TransportEndpoint
    ) -> AbstractAsyncContextManager[McpSession]:
        """A context manager that connects on entry and closes on exit."""
        return _open(endpoint, self._http_client)


@asynccontextmanager
async def _open(
    endpoint: TransportEndpoint, http_client: HttpClientFactory | None
) -> AsyncIterator[McpSession]:
    feed = ChangeFeed()
    client = _client(endpoint, feed, http_client)
    limiter = (
        RateLimiter(endpoint.mcp_min_interval_seconds)
        if endpoint.mcp_min_interval_seconds > 0
        else None
    )
    async with client, _single_failures(), anyio.create_task_group() as tasks:
        yield McpClientSession(client, feed=feed, tasks=tasks, request_limiter=limiter)
        tasks.cancel_scope.cancel()


def _auth(endpoint: TransportEndpoint) -> Any:
    """Per-request auth, else the static bearer token, else none."""
    return endpoint.auth or endpoint.bearer_token or None


def _client(
    endpoint: TransportEndpoint,
    feed: ChangeFeed,
    http_client: HttpClientFactory | None,
) -> Client[Any]:
    return Client(
        client_target(endpoint, http_client=http_client),
        timeout=endpoint.timeout_seconds,
        auth=_auth(endpoint),
        message_handler=feed.on_message,
    )


def _sole_failure(group: BaseExceptionGroup[BaseException]) -> BaseException:
    return group.exceptions[0] if len(group.exceptions) == 1 else group


@asynccontextmanager
async def _single_failures() -> AsyncIterator[None]:
    # The session's task group wraps whatever the caller's block raised; a
    # single failure is re-raised as itself, so callers see the exception
    # they caused rather than a group.
    try:
        yield
    except ExceptionGroup as group:
        raise _sole_failure(group) from None
