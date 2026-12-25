"""ASGI Host, Origin, and trusted-ingress boundaries for MCP servers."""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from scion_sdk.mcp._http_reply import _reject
from scion_sdk.mcp.network_validation import (
    normalize_cidrs,
    normalize_host_authorities,
    normalize_host_authority,
    normalize_origin,
    normalize_origins,
)

_MAX_HEADER_VALUE_BYTES = 16_384
#: The one path without the checks of Host, peer and listener key.
_HEALTH_PATH = "/health"


def _header_values(scope: Mapping[str, Any], name: bytes) -> list[bytes]:
    target = name.lower()
    return [
        bytes(value)
        for key, value in scope.get("headers", ())
        if bytes(key).lower() == target
    ]


def _normalized_header(
    values: list[bytes], normalizer: Callable[[object], str]
) -> str | None:
    """The normalised value of a single, bounded header; ``None`` otherwise."""
    if len(values) != 1 or len(values[0]) > _MAX_HEADER_VALUE_BYTES:
        return None
    try:
        return normalizer(values[0].decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return None


def _name_of(authority: str | None) -> str | None:
    """A normalised authority without its port; an IPv6 address keeps its brackets."""
    return authority and re.sub(r":[0-9]+$", "", authority)


def _peer_admitted(networks: tuple[Any, ...], scope: Any) -> bool:
    try:
        peer = ipaddress.ip_address(str(scope.get("client")[0]))
    except (IndexError, TypeError, ValueError):
        return False
    return any(peer in network for network in networks)


def _is_health(scope: Any) -> bool:
    """A probe of ``/health``: it comes by address, and learns only that we are alive.

    :class:`~scion_sdk.mcp.bounded_server.BoundedServer` lets nothing else answer there.
    """
    return (
        scope.get("type") == "http"
        and scope.get("path") == _HEALTH_PATH
        and scope.get("method") in {"GET", "HEAD"}
    )


class _BoundaryMiddleware:
    """Admit non-HTTP scopes and requests ``admits`` accepts; reject the rest."""

    def __init__(
        self, app: Any, admits: Callable[[Any], bool], *, status: int, reason: str
    ) -> None:
        self.app = app
        self._admits = admits
        self._status = status
        self._reason = reason

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") not in {"http", "websocket"} or self._admits(scope):
            await self.app(scope, receive, send)
            return
        await _reject(scope, send, status=self._status, reason=self._reason)


class _ExactHostAuthorityMiddleware(_BoundaryMiddleware):
    def __init__(self, app: Any, allowed_hosts: Iterable[str]) -> None:
        hosts = frozenset(normalize_host_authorities(allowed_hosts))

        def admits(scope: Any) -> bool:
            host = _normalized_header(
                _header_values(scope, b"host"), normalize_host_authority
            )
            # An entry without a port names the host at each port.
            return bool({host, _name_of(host)} & hosts) or _is_health(scope)

        super().__init__(app, admits, status=400, reason="host rejected")


class _OriginPolicyMiddleware(_BoundaryMiddleware):
    def __init__(self, app: Any, allowed_origins: Iterable[str] = ()) -> None:
        origins = frozenset(normalize_origins(allowed_origins))

        def admits(scope: Any) -> bool:
            values = _header_values(scope, b"origin")
            return not values or _normalized_header(values, normalize_origin) in origins

        super().__init__(app, admits, status=403, reason="origin rejected")


class _TrustedProxyPeerMiddleware(_BoundaryMiddleware):
    def __init__(self, app: Any, trusted_cidrs: Iterable[str]) -> None:
        networks = tuple(
            ipaddress.ip_network(value) for value in normalize_cidrs(trusted_cidrs)
        )
        super().__init__(
            app,
            lambda scope: _peer_admitted(networks, scope) or _is_health(scope),
            status=403,
            reason="peer rejected",
        )
