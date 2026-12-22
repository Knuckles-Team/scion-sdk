"""A governed Requests session for SDKs that require Requests.

Install ``scion-sdk[requests]`` to use this adapter. New HTTP clients should
use the SDK's httpx factories.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx
import requests

from scion_sdk.exceptions import RefusalError
from scion_sdk.http.client import _check_airgap
from scion_sdk.http.options import DEFAULT_TIMEOUT_SECONDS
from scion_sdk.http.paths import check_session_paths
from scion_sdk.http.redaction import is_sensitive_name
from scion_sdk.tls.profile import ResolvedTLSProfile

__all__ = ["create_requests_session"]


def _checked_timeout(timeout: Any) -> Any:
    """``timeout`` (or the default) when finite and positive, else ``ValueError``."""
    if timeout is None:
        timeout = DEFAULT_TIMEOUT_SECONDS
    values = timeout if isinstance(timeout, tuple) else (timeout,)
    if (isinstance(timeout, tuple) and len(timeout) != 2) or not all(
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
        for value in values
    ):
        raise ValueError("timeout must be finite and positive")
    return timeout


def _origin(url: str) -> tuple[str, str | None, int | None]:
    """Scheme, host and port of ``url``, with the default port filled in."""
    parts = urlsplit(url)
    default = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, parts.hostname, parts.port or default


class _RequestsSession(requests.Session):
    """Enforce the safety boundary even when a caller invokes send directly."""

    def rebuild_auth(
        self,
        prepared_request: requests.PreparedRequest,
        response: requests.Response,
    ) -> None:
        """Mark a redirected request that would leave the host it was sent to.

        Requests drops only ``Authorization`` there; a key header, a cookie of
        the same name or a body of a 307 would go along.
        """
        super().rebuild_auth(prepared_request, response)
        target = prepared_request.url or ""
        if _origin(target) != _origin(response.request.url or ""):
            host = urlsplit(target).hostname or "no host"
            prepared_request.__dict__["refusal"] = (response.status_code, host[:253])

    def send(
        self, request: requests.PreparedRequest, **kwargs: Any
    ) -> requests.Response:
        if not self.verify or not kwargs.get("verify", self.verify):
            raise ValueError("TLS verification cannot be disabled")
        timeout = _checked_timeout(kwargs.get("timeout"))
        kwargs["timeout"] = timeout
        proxies = kwargs.get("proxies") or self.proxies
        _check_airgap(
            httpx.Request(request.method or "GET", request.url or ""),
            "proxy" if proxies or self.trust_env else None,
        )
        if refusal := request.__dict__.get("refusal"):
            status, host = refusal
            raise RefusalError(
                "UPSTREAM_UNAVAILABLE",
                f"the upstream redirected ({status}) to another host, {host}; "
                "not followed. A write may already be done: check before you repeat it",
            )
        return super().send(request, **kwargs)


def create_requests_session(
    *,
    tls: ResolvedTLSProfile | None = None,
    headers: Mapping[str, str] | None = None,
) -> requests.Session:
    """Build a Requests session with verified TLS, timeout and air-gap checks.

    The session does not read ambient proxy configuration by default. A TLS
    profile can configure trust, client keys and an explicit proxy. In air-gap
    mode the session refuses any proxy before it sends. A redirect is followed
    only to the same scheme, host and port; another one raises ``RefusalError``.
    """
    from scion_sdk.http.client import standard_headers

    if headers and any(is_sensitive_name(name) for name in headers):
        raise ValueError("credential headers are not allowed; use authentication")
    session = _RequestsSession()
    check_session_paths(session)
    session.trust_env = False
    session.headers.update(standard_headers())
    if headers:
        session.headers.update(headers)
    if tls:
        tls.configure_requests_session(session)
    if not session.verify:
        session.close()
        raise ValueError("TLS verification cannot be disabled")
    return session
