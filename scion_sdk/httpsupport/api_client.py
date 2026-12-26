"""Class-based API client base and auth strategies (SCION-CONNECTOR-CONTROL-R014.10).

Replaces ``agent_utilities.httpsupport`` for connectors that subclass a shared
client instead of calling :func:`scion_sdk.http.build_http_client`:

* :class:`AuthHeaderInjector` (anonymous base), :class:`TokenAuth`,
  :class:`BasicAuth` and :class:`QueryApiKeyAuth` contribute headers or query
  parameters on every request. A strategy may define ``invalidate()`` to opt in
  to one transparent retry after HTTP 401.
* :class:`BaseApiClient` joins relative endpoints under ``base_url``, returns
  the envelope ``{"status_code", "data", "rate_limit"}``, captures rate-limit
  headers, backs off a bounded number of times on HTTP 429, maps error
  statuses to the SDK exception types, and redacts the strategies' secrets
  from every raised message. It accepts one auth strategy or an ordered
  sequence of them (for example a proxy's service-token pair alongside the
  application credential). TLS comes from the SDK runtime TLS profile for
  ``tls_service``; ``verify``/``cert``/``proxy``/``trust_env`` overrides are
  refused.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any

import httpx

from scion_sdk.exceptions import (
    ApiError,
    AuthError,
    ParameterError,
    UnauthorizedError,
)
from scion_sdk.http.options import _route_host_problem, connect_limited
from scion_sdk.http.paths import PathCheckedClient
from scion_sdk.httpsupport.api_client_mixins import _ResponseDecoding, _VerbMethods
from scion_sdk.httpsupport.api_client_rate import (
    RateLimitSnapshot,
    _backoff_seconds,
    _rate_limit,
)
from scion_sdk.httpsupport.auth import (
    AuthHeaderInjector,
    BasicAuth,
    QueryApiKeyAuth,
    TokenAuth,
)

__all__ = [
    "DEFAULT_ERROR_MAP",
    "DEFAULT_MAX_RETRIES_429",
    "AuthHeaderInjector",
    "BaseApiClient",
    "BasicAuth",
    "DestructiveOperationError",
    "QueryApiKeyAuth",
    "RateLimitSnapshot",
    "TokenAuth",
]

JSON_CONTENT_TYPE = "application/json"
DEFAULT_TIMEOUT_S = 30.0
DEFAULT_MAX_RETRIES_429 = 3
DEFAULT_RETRY_AFTER_CAP_S = 60.0

#: Default status -> exception mapping.
DEFAULT_ERROR_MAP: dict[int, type[Exception]] = {
    400: ParameterError,
    401: AuthError,
    403: UnauthorizedError,
    404: ParameterError,
}


class DestructiveOperationError(PermissionError):
    """A destructive operation was attempted while gated off."""


def _auth_strategies(
    auth: AuthHeaderInjector | Sequence[AuthHeaderInjector] | None,
) -> list[AuthHeaderInjector]:
    """Normalize the ``auth`` argument to an ordered, non-empty strategy list."""
    if auth is None:
        return [AuthHeaderInjector()]
    if isinstance(auth, AuthHeaderInjector):
        return [auth]
    strategies = list(auth)
    if not strategies or not all(
        isinstance(strategy, AuthHeaderInjector) for strategy in strategies
    ):
        raise ValueError(
            "auth must be an AuthHeaderInjector or a sequence of strategies"
        )
    return strategies


class BaseApiClient(_ResponseDecoding, _VerbMethods):
    """Synchronous connector API client base (see the module docstring).

    Args:
        base_url: Root URL relative endpoints join under.
        route_host: Upstream site name sent as the ``Host`` header while the
            client dials the ``base_url`` host; ``None`` keeps the base host.
        auth: An :class:`AuthHeaderInjector` strategy or an ordered sequence
            of strategies (a proxy's service-token pair and the application
            credential travel together); ``None`` is anonymous.
        headers: Extra default headers merged over :meth:`default_headers`.
        tls_service: Settings prefix of the runtime TLS profile.
        tls_profile: Optional named profile in the TLS catalog.
        tls_profile_ref: Optional secret reference holding a profile.
        timeout: Default request timeout in seconds.
        max_retries_429: Bounded automatic retries on HTTP 429.
        retry_after_cap_s: Ceiling on one 429 backoff sleep.
        error_map: Status -> exception overrides merged over the defaults.
        default_error: Exception class for unmapped error statuses.
        allow_destructive: Enables operations guarded by :meth:`guard_destructive`.
        include_response_headers: Adds ``"headers"`` to every envelope.
        transport: An httpx transport override (tests use ``httpx.MockTransport``).
    """

    def __init__(
        self,
        base_url: str,
        *,
        auth: AuthHeaderInjector | Sequence[AuthHeaderInjector] | None = None,
        route_host: str | None = None,
        headers: dict[str, str] | None = None,
        tls_service: str = "fleet-http",
        tls_profile: str | None = None,
        tls_profile_ref: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
        max_retries_429: int = DEFAULT_MAX_RETRIES_429,
        retry_after_cap_s: float = DEFAULT_RETRY_AFTER_CAP_S,
        error_map: dict[int, type[Exception]] | None = None,
        default_error: type[Exception] = ApiError,
        allow_destructive: bool = False,
        include_response_headers: bool = False,
        transport: httpx.BaseTransport | None = None,
        **httpx_kwargs: Any,
    ) -> None:
        if {"verify", "cert", "proxy", "trust_env"}.intersection(httpx_kwargs):
            raise ValueError("transport security must use a TLS profile")
        route_problem = _route_host_problem(route_host)
        if route_problem is not None:
            raise ValueError(route_problem)
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries_429 = max_retries_429
        self.retry_after_cap_s = retry_after_cap_s
        self.allow_destructive = allow_destructive
        self.include_response_headers = include_response_headers
        self.error_map = {**DEFAULT_ERROR_MAP, **(error_map or {})}
        self.default_error = default_error
        self._auth_strategies = _auth_strategies(auth)
        self._extra_headers = dict(headers or {})
        self._route_host = route_host
        self._last_rate_limit: RateLimitSnapshot | None = None
        if transport is not None:
            httpx_kwargs["transport"] = transport
        from scion_sdk.tls.resolve import resolve_tls_profile

        trust = resolve_tls_profile(
            tls_service, profile_name=tls_profile, profile_ref=tls_profile_ref
        )
        self._trust = trust
        self._client = PathCheckedClient(
            base_url=self.base_url,
            timeout=timeout,
            **trust.httpx_kwargs(),
            **httpx_kwargs,
        )

    def default_headers(self) -> dict[str, str]:
        """Headers every request starts from; override per API."""
        return {"Accept": JSON_CONTENT_TYPE}

    def guard_destructive(self, operation: str) -> None:
        """Raise unless the client was built with ``allow_destructive=True``."""
        if not self.allow_destructive:
            raise DestructiveOperationError(
                f"Destructive operation {operation!r} is disabled. "
                "Construct the client with allow_destructive=True to enable it."
            )

    def _merged_headers(
        self,
        headers: dict[str, str] | None,
        content_type: str | None,
        accept: str | None,
    ) -> dict[str, str]:
        auth_headers: dict[str, str] = {}
        for strategy in self._auth_strategies:
            auth_headers.update(strategy.headers())
        merged = {
            **self.default_headers(),
            **self._extra_headers,
            **auth_headers,
            **(headers or {}),
        }
        if content_type:
            merged["Content-Type"] = content_type
        if accept:
            merged["Accept"] = accept
        if self._route_host is not None:
            # A deployment-level site name; it names the upstream site for the
            # wire while dial, pin and SNI keep using the base_url host.
            merged["Host"] = self._route_host
        return merged

    def _merged_params(self, params: dict[str, Any] | None) -> dict[str, Any] | None:
        merged: dict[str, Any] = {
            k: v for k, v in (params or {}).items() if v is not None
        }
        for strategy in self._auth_strategies:
            merged.update(strategy.params())
        return merged or None

    def auth_secrets(self) -> list[str]:
        """Secret values of every auth strategy, for message redaction."""
        secrets: list[str] = []
        for strategy in self._auth_strategies:
            secrets.extend(strategy.secrets())
        return secrets

    def _send(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        data: Any | None = None,
        content: bytes | str | None = None,
        headers: dict[str, str] | None = None,
        content_type: str | None = None,
        accept: str | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        merged_params = self._merged_params(params)
        attempts = 0
        refreshed = False
        while True:
            response = self._client.request(
                method,
                endpoint,
                params=merged_params,
                json=json,
                data=data,
                content=content,
                headers=self._merged_headers(headers, content_type, accept),
                timeout=connect_limited(timeout)
                if timeout is not None
                else httpx.USE_CLIENT_DEFAULT,
            )
            snapshot = _rate_limit(response.headers)
            if snapshot is not None:
                self._last_rate_limit = snapshot
            if response.status_code == 429 and attempts < self.max_retries_429:
                attempts += 1
                delay = _backoff_seconds(response.headers, self.retry_after_cap_s)
                if delay > 0:
                    time.sleep(delay)
                continue
            if response.status_code == 401 and not refreshed:
                for strategy in self._auth_strategies:
                    invalidate = getattr(strategy, "invalidate", None)
                    if callable(invalidate):
                        invalidate()
                        refreshed = True
                        break
                if refreshed:
                    continue
            return response

    def request(
        self,
        method: str,
        endpoint: str,
        *,
        raise_for_status: bool = True,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Send one request and return the response envelope.

        Raises the mapped exception on HTTP >= 400 unless
        ``raise_for_status=False``.
        """
        response = self._send(method, endpoint, **kwargs)
        body = self._parse_body(response)
        if raise_for_status and response.status_code >= 400:
            raise self._map_error(response, body)
        last = self.rate_limit
        envelope: dict[str, Any] = {
            "status_code": response.status_code,
            "data": body,
            "rate_limit": last.to_dict() if last else None,
        }
        if self.include_response_headers:
            envelope["headers"] = dict(response.headers)
        return envelope

    def close(self) -> None:
        """Close the httpx client and release runtime TLS material."""
        self._client.close()
        self._trust.cleanup()

    def __enter__(self) -> BaseApiClient:
        return self

    def __exit__(self, *_exc_info: Any) -> None:
        self.close()
