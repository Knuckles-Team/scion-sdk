"""Typed, fail-closed network-serving contract for MCP applications."""

from __future__ import annotations

import argparse
import logging
import ssl
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from starlette.middleware import Middleware

from scion_sdk.mcp.auth.policy import AUTH_TYPES
from scion_sdk.mcp.body_boundary import _BoundedRequestBodyMiddleware
from scion_sdk.mcp.exposure import NetworkExposureError, is_loopback_host
from scion_sdk.mcp.http_boundary import (
    _ExactHostAuthorityMiddleware,
    _OriginPolicyMiddleware,
    _TrustedProxyPeerMiddleware,
)
from scion_sdk.mcp.listener_key import (
    _ListenerKeyMiddleware,
    _out_of_environment,
    take_listener_key,
)
from scion_sdk.mcp.network_inputs import (
    DEFAULT_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
    DEFAULT_KEEPALIVE_TIMEOUT_SECONDS,
    DEFAULT_LISTEN_BACKLOG,
    DEFAULT_MAX_CONNECTIONS,
    DEFAULT_MAX_REQUEST_BYTES,
    DEFAULT_REQUEST_BODY_TIMEOUT_SECONDS,
    NETWORK_TRANSPORTS,
    bounded_float,
    bounded_int,
    resolve_network_inputs,
)
from scion_sdk.mcp.network_validation import (
    normalize_cidrs,
    normalize_host_authorities,
    normalize_origins,
)

__all__ = ["NetworkServingConfig", "build_network_serving_config"]

_H11_MAX_INCOMPLETE_EVENT_SIZE = 65_536
_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NetworkServingConfig:
    """Validated Starlette and Uvicorn policy for one MCP listener.

    Constructing this value validates the complete serving boundary. A server of
    ``create_mcp_server`` serves with it whoever calls ``run``
    (:class:`~scion_sdk.mcp.bounded_server.BoundedServer`). Another server gets
    :meth:`fastmcp_run_kwargs`.
    """

    transport: Literal["streamable-http", "sse"]
    host: str
    port: int
    auth_type: str
    allowed_hosts: tuple[str, ...]
    auth_explicit: bool = True
    allowed_origins: tuple[str, ...] = ()
    tls_certfile: str | None = None
    tls_keyfile: str | None = None
    tls_terminated: bool = False
    trusted_proxy_cidrs: tuple[str, ...] = ()
    max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES
    request_body_timeout_seconds: float = DEFAULT_REQUEST_BODY_TIMEOUT_SECONDS
    limit_concurrency: int = DEFAULT_MAX_CONNECTIONS
    backlog: int = DEFAULT_LISTEN_BACKLOG
    timeout_keep_alive: int = DEFAULT_KEEPALIVE_TIMEOUT_SECONDS
    timeout_graceful_shutdown: int = DEFAULT_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS
    #: The digest of the key that each request has to carry, if the host gave one.
    listener_key: bytes | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self._validate_listener()
        self._validate_tls()
        self._normalize_boundaries()
        self._validate_resource_bounds()

    def _validate_listener(self) -> None:
        if self.transport not in NETWORK_TRANSPORTS:
            raise NetworkExposureError("network serving requires a network transport")
        if not self.host.strip():
            raise NetworkExposureError("listener host is required")
        object.__setattr__(
            self,
            "port",
            bounded_int(self.port, name="listener port", minimum=0, maximum=65_535),
        )
        if self.auth_type not in AUTH_TYPES:
            raise NetworkExposureError("listener authentication mode is invalid")

    def _validate_tls(self) -> None:
        certfile, keyfile = self._validated_tls_files()
        self._validate_ingress_boundary()
        self._validate_remote_boundary(direct_tls=bool(certfile))
        object.__setattr__(self, "tls_certfile", certfile)
        object.__setattr__(self, "tls_keyfile", keyfile)

    def _validated_tls_files(self) -> tuple[str | None, str | None]:
        certfile = str(self.tls_certfile or "").strip()
        keyfile = str(self.tls_keyfile or "").strip()
        if bool(certfile) != bool(keyfile):
            raise NetworkExposureError("TLS needs both certificate and key")
        if certfile and not (Path(certfile).is_file() and Path(keyfile).is_file()):
            raise NetworkExposureError("TLS certificate or key is unavailable")
        if certfile:
            _require_usable(certfile, keyfile)
        return certfile or None, keyfile or None

    def _validate_ingress_boundary(self) -> None:
        if self.tls_terminated and not self.trusted_proxy_cidrs:
            raise NetworkExposureError(
                "a TLS-terminating ingress needs trusted proxy CIDRs"
            )

    def _validate_remote_boundary(self, *, direct_tls: bool) -> None:
        if is_loopback_host(self.host):
            return
        if self.auth_type == "none" and not self.auth_explicit:
            raise NetworkExposureError(
                "an exposed MCP listener requires authentication; "
                "pass --auth-type none to serve without it"
            )
        if self.auth_type == "none":
            # An explicit operator choice: serve, with one clear warning.
            _logger.warning(
                "MCP listener on %s:%s has auth type none: every request is the "
                "trusted local principal; only the deployment boundary protects it",
                self.host,
                self.port,
            )
            return
        if not direct_tls and not self.tls_terminated:
            raise NetworkExposureError("an exposed MCP listener requires TLS")

    def _normalize_boundaries(self) -> None:
        hosts = self.allowed_hosts
        if not hosts and is_loopback_host(self.host):
            # Port 0 lets the system choose one, so only the names are known.
            port = f":{self.port}" if self.port else ""
            hosts = (
                f"localhost{port}",
                f"127.0.0.1{port}",
                f"[::1]{port}",
                "testserver",
            )
        if not hosts:
            raise NetworkExposureError(
                "an exposed MCP listener requires exact allowed hosts"
            )
        try:
            normalized_hosts = normalize_host_authorities(hosts)
            normalized_origins = normalize_origins(self.allowed_origins)
            normalized_cidrs = (
                normalize_cidrs(self.trusted_proxy_cidrs)
                if self.trusted_proxy_cidrs
                else ()
            )
        except ValueError as exc:
            raise NetworkExposureError(str(exc)) from exc
        object.__setattr__(self, "allowed_hosts", normalized_hosts)
        object.__setattr__(self, "allowed_origins", normalized_origins)
        object.__setattr__(self, "trusted_proxy_cidrs", normalized_cidrs)

    def _validate_resource_bounds(self) -> None:
        checks = (
            ("max_request_bytes", self.max_request_bytes, 1_024, 256 * 1024 * 1024),
            ("limit_concurrency", self.limit_concurrency, 1, 10_000),
            ("backlog", self.backlog, 1, 65_535),
            ("timeout_keep_alive", self.timeout_keep_alive, 1, 300),
            (
                "timeout_graceful_shutdown",
                self.timeout_graceful_shutdown,
                1,
                300,
            ),
        )
        for name, value, minimum, maximum in checks:
            object.__setattr__(
                self,
                name,
                bounded_int(value, name=name, minimum=minimum, maximum=maximum),
            )
        object.__setattr__(
            self,
            "request_body_timeout_seconds",
            bounded_float(
                self.request_body_timeout_seconds,
                name="request_body_timeout_seconds",
                minimum=1.0,
                maximum=300.0,
            ),
        )

    def fastmcp_run_kwargs(self) -> dict[str, Any]:
        """Render the validated FastMCP ``run`` boundary."""
        middleware = [
            Middleware(_ExactHostAuthorityMiddleware, allowed_hosts=self.allowed_hosts),
            Middleware(_OriginPolicyMiddleware, allowed_origins=self.allowed_origins),
            *self._key_check(),
            Middleware(
                _BoundedRequestBodyMiddleware,
                max_bytes=self.max_request_bytes,
                read_timeout_seconds=self.request_body_timeout_seconds,
            ),
        ]
        if self.trusted_proxy_cidrs:
            middleware.insert(
                0,
                Middleware(
                    _TrustedProxyPeerMiddleware,
                    trusted_cidrs=self.trusted_proxy_cidrs,
                ),
            )
        uvicorn_config: dict[str, Any] = {
            # The socket peer remains authoritative for the ingress CIDR gate.
            "proxy_headers": False,
            "limit_concurrency": self.limit_concurrency,
            "backlog": self.backlog,
            "timeout_keep_alive": self.timeout_keep_alive,
            "timeout_graceful_shutdown": self.timeout_graceful_shutdown,
            "h11_max_incomplete_event_size": _H11_MAX_INCOMPLETE_EVENT_SIZE,
        }
        if self.tls_certfile and self.tls_keyfile:
            uvicorn_config.update(
                ssl_certfile=self.tls_certfile,
                ssl_keyfile=self.tls_keyfile,
            )
        return {
            "middleware": middleware,
            "uvicorn_config": uvicorn_config,
            # The exact Host and Origin checks above take the place of FastMCP's own,
            # which knows nothing of the allowed hosts and refuses them.
            "host_origin_protection": False,
        }

    def _key_check(self) -> list[Middleware]:
        if self.listener_key is None:
            return []
        return [Middleware(_ListenerKeyMiddleware, digest=self.listener_key)]


def _require_usable(certfile: str, keyfile: str) -> None:
    """Refuse a certificate that the listener could not serve with."""
    try:
        # A key with a passphrase would ask for it on the terminal.
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
            certfile, keyfile, password=lambda: ""
        )
    except (ssl.SSLError, OSError, ValueError) as error:
        reason = getattr(error, "reason", None) or type(error).__name__
        raise NetworkExposureError(
            f"TLS_CERTIFICATE_UNUSABLE: the certificate and the key do not work "
            f"together ({reason})"
        ) from None


def build_network_serving_config(
    args: argparse.Namespace,
) -> NetworkServingConfig | None:
    """Build the network boundary from the standard MCP argument namespace.

    ``stdio`` has no network boundary and returns ``None``. Unknown transports,
    malformed values, and incomplete security policy raise before a listener is
    created.
    """
    inputs = resolve_network_inputs(args)
    if inputs is None:
        _out_of_environment()
        return None
    return NetworkServingConfig(**inputs, listener_key=take_listener_key())
