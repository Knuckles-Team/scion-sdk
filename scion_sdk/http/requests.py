"""A governed Requests session for SDKs that require Requests.

Install ``scion-sdk[requests]`` to use this adapter. New HTTP clients should
use the SDK's httpx factories.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import getproxies

import httpx
import requests
from requests.utils import should_bypass_proxies

from scion_sdk.exceptions import RefusalError
from scion_sdk.http.client import _check_airgap
from scion_sdk.http.options import CONNECT_TIMEOUT_SECONDS, DEFAULT_TIMEOUT_SECONDS
from scion_sdk.http.paths import check_session_paths
from scion_sdk.http.redaction import is_sensitive_name
from scion_sdk.tls.profile import ResolvedTLSProfile
from scion_sdk.tls.unverified import note_unverified

__all__ = ["create_requests_session"]

_logger = logging.getLogger(__name__)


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

    #: The operator setting that turned certificate checks off, else empty.
    unverified_setting = ""
    #: The proxies of the environment, when the operator turned them on.
    environment: Mapping[str, str] | None = None

    def rebuild_method(
        self,
        prepared_request: requests.PreparedRequest,
        response: requests.Response,
    ) -> None:
        """Mark a redirected request that would leave the host it was sent to.

        Requests drops only ``Authorization`` there; a key header, a cookie of
        the same name or a body of a 307 would go along.
        """
        super().rebuild_method(prepared_request, response)
        target = prepared_request.url or ""
        if _origin(target) != _origin(response.request.url or ""):
            host = urlsplit(target).hostname or "no host"
            prepared_request.__dict__["refusal"] = (response.status_code, host[:253])

    def send(
        self, request: requests.PreparedRequest, **kwargs: Any
    ) -> requests.Response:
        checked = self.verify and kwargs.get("verify", self.verify)
        if not checked and not self.unverified_setting:
            raise ValueError("TLS verification cannot be disabled")
        timeout = _checked_timeout(kwargs.get("timeout"))
        if not isinstance(timeout, tuple):
            timeout = (min(timeout, CONNECT_TIMEOUT_SECONDS), timeout)
        kwargs["timeout"] = timeout
        if self.environment is not None and not self.proxies:
            kwargs["proxies"] = self._environment_proxies(request.url or "")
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

    def _environment_proxies(self, url: str) -> dict[str, str]:
        """The environment's proxies for ``url``; none for a ``NO_PROXY`` host."""
        found = dict(self.environment or {})
        exempt = found.pop("no", "")
        if exempt and should_bypass_proxies(url, no_proxy=exempt):
            return {}
        return found


def create_requests_session(
    *,
    tls: ResolvedTLSProfile | None = None,
    headers: Mapping[str, str] | None = None,
    key_headers: Mapping[str, str] | None = None,
    ca_file: str | Path | None = None,
    unverified_setting: str = "",
    environment_proxies: bool = False,
) -> requests.Session:
    """Build a Requests session with verified TLS, timeout and air-gap checks.

    A redirect is followed only to the same scheme, host and port; another one
    raises ``RefusalError``. In air-gap mode the session refuses any proxy
    before it sends.

    ``headers`` must not hold a credential; a key header goes in
    ``key_headers``. ``tls`` configures trust, client keys and an explicit
    proxy, and ``ca_file`` trusts an own authority. ``unverified_setting``
    turns certificate checks off: give the name of the operator setting that
    asked for it, which the connector status then shows. Proxy variables of the
    environment are read only with ``environment_proxies``, and ``NO_PROXY`` is
    honoured for each request. ``tls`` excludes ``ca_file`` and
    ``unverified_setting``.

    Raises:
        ValueError: a credential in ``headers``, a ``ca_file`` that is no file,
            both ``ca_file`` and ``unverified_setting``, or a profile without
            verification.
    """
    from scion_sdk.http.client import standard_headers

    if headers and any(is_sensitive_name(name) for name in headers):
        raise ValueError("credential headers go in key_headers or authentication")
    if ca_file is not None and unverified_setting:
        raise ValueError("an own authority and unverified exclude each other")
    if tls and (ca_file is not None or unverified_setting):
        raise ValueError("a TLS profile states its own trust")
    if ca_file is not None and not Path(ca_file).is_file():
        raise ValueError("ca_file is not a file")
    session = _RequestsSession()
    check_session_paths(session)
    session.trust_env = False
    session.headers.update(standard_headers())
    session.headers.update(headers or {})
    session.headers.update(key_headers or {})
    if tls:
        tls.configure_requests_session(session)
    if not session.verify:
        session.close()
        raise ValueError("TLS verification cannot be disabled")
    if ca_file is not None:
        session.verify = str(ca_file)
    if environment_proxies:
        session.environment = getproxies()
    if unverified_setting:
        session.unverified_setting = unverified_setting
        session.verify = False
        note_unverified(unverified_setting)
        _logger.warning("certificate checks are off (%s)", unverified_setting)
    return session
