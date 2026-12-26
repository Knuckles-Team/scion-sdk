"""Build governed ``httpx`` clients for a connector's vendor API.

Every client built here:

* has a finite timeout (30 seconds unless configured);
* verifies certificates and hostnames through a
  :class:`~scion_sdk.tls.profile.ResolvedTLSProfile`, or the platform
  trust store with TLS 1.2 or later when no profile is given;
* refuses plaintext HTTP to anything but loopback unless ``allow_plaintext`` is
  set, and logs a warning when it is;
* never reads proxies from the ambient environment (the TLS profile decides);
* does not follow redirects;
* refuses a request path with a dot segment (:mod:`scion_sdk.http.paths`);
* isolates cookies for API-key authenticated clients;
* retries under its :class:`~scion_sdk.http.retry.RetryPolicy` and logs
  each attempt to the ``scion_sdk.http`` logger with secrets redacted;
* with ``pin_egress``, resolves each request once, refuses non-public
  destinations (except ``allowed_private_hosts``) and dials only that address;
* with ``route_host``, sends that site name as the ``Host`` header while
  dialing, pinning and verifying the ``base_url`` host;
* rejects credential-bearing default headers: credentials go through ``auth``;
* enforces ``AIRGAP_MODE`` before either transport sends a request.

The options are :class:`~scion_sdk.http.options.HttpClientOptions`.
"""

from __future__ import annotations

import ipaddress
import logging
import ssl
from typing import Any, Literal, Protocol, overload, runtime_checkable
from urllib.parse import urlsplit

import httpx

from scion_sdk.config import setting
from scion_sdk.http.egress import (
    AsyncDnsPinnedEgressTransport,
    DnsPinnedEgressTransport,
    EgressOptions,
)
from scion_sdk.http.egress_resolution import _check_pinned_base_host
from scion_sdk.http.options import HttpClientOptions, connect_limited
from scion_sdk.http.paths import AsyncPathCheckedClient, PathCheckedClient
from scion_sdk.http.payments import AsyncPaymentTransport, PaymentTransport
from scion_sdk.http.redaction import redact_origin
from scion_sdk.http.responses import aensure_success, ensure_success
from scion_sdk.http.transport import AsyncGovernedTransport, GovernedTransport
from scion_sdk.version import __version__

__all__ = [
    "HTTP_LOGGER_NAME",
    "AirgapViolation",
    "build_http_client",
    "default_ssl_context",
    "standard_headers",
]

#: The logger every governed client writes request records to.
HTTP_LOGGER_NAME = "scion_sdk.http"

_logger = logging.getLogger(HTTP_LOGGER_NAME)


@runtime_checkable
class _SessionGuardedAuth(Protocol):
    """An auth whose session only a governed client may carry (cookie-session login).

    The governed client marks each request it sends and checks every hop's
    origin through these two methods, so the auth refuses unguarded clients.
    """

    def guard_request(self, request: httpx.Request) -> None:
        """Mark ``request`` as sent by a governed client."""
        ...

    def check_origin(self, request: httpx.Request) -> None:
        """Refuse ``request`` when its origin differs from the session's."""
        ...


def _session_auth(auth: httpx.Auth | None) -> _SessionGuardedAuth | None:
    """``auth`` when it holds a session that only a governed client may carry."""
    candidate: object = auth
    return candidate if isinstance(candidate, _SessionGuardedAuth) else None


class _SessionClient(PathCheckedClient):
    def __init__(self, session_auth: _SessionGuardedAuth, **kwargs: Any) -> None:
        self._session_auth = session_auth
        super().__init__(**kwargs)

    def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        self._session_auth.guard_request(request)
        try:
            return super().send(request, **kwargs)
        finally:
            request.extensions.pop("scion_session_guard", None)


class _AsyncSessionClient(AsyncPathCheckedClient):
    def __init__(self, session_auth: _SessionGuardedAuth, **kwargs: Any) -> None:
        self._session_auth = session_auth
        super().__init__(**kwargs)

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        self._session_auth.guard_request(request)
        try:
            return await super().send(request, **kwargs)
        finally:
            request.extensions.pop("scion_session_guard", None)


def _refuse(response: httpx.Response) -> None:
    """Raise the typed refusal for a final status of 400 or above, closing the response."""
    try:
        ensure_success(response)
    except BaseException:
        response.close()
        raise


async def _arefuse(response: httpx.Response) -> None:
    """The asynchronous form of :func:`_refuse`."""
    try:
        await aensure_success(response)
    except BaseException:
        await response.aclose()
        raise


class _RaisingClient(PathCheckedClient):
    def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        response = super().send(request, **kwargs)
        _refuse(response)
        return response


class _RaisingSessionClient(_SessionClient):
    def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        response = super().send(request, **kwargs)
        _refuse(response)
        return response


class _AsyncRaisingClient(AsyncPathCheckedClient):
    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        response = await super().send(request, **kwargs)
        await _arefuse(response)
        return response


class _AsyncRaisingSessionClient(_AsyncSessionClient):
    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        response = await super().send(request, **kwargs)
        await _arefuse(response)
        return response


class _SessionTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, auth: _SessionGuardedAuth) -> None:
        self._inner = inner
        self._auth = auth

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request.extensions.pop("scion_session_guard", None)
        self._auth.check_origin(request)
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


class _AsyncSessionTransport(httpx.AsyncBaseTransport):
    def __init__(
        self, inner: httpx.AsyncBaseTransport, auth: _SessionGuardedAuth
    ) -> None:
        self._inner = inner
        self._auth = auth

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.extensions.pop("scion_session_guard", None)
        self._auth.check_origin(request)
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def default_ssl_context() -> ssl.SSLContext:
    """The platform trust store, hostname verification and TLS 1.2 or later."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def isolates_cookies(auth: httpx.Auth | None) -> bool:
    """Whether ``auth`` is an API-key identity whose client must not keep cookies."""
    return bool(getattr(auth, "isolates_cookies", False))


def _transport_kwargs(options: HttpClientOptions) -> dict[str, Any]:
    tls = options.tls
    kwargs: dict[str, Any] = {
        "verify": tls.ssl_context if tls else default_ssl_context(),
        "proxy": tls.proxy_url if tls else None,
    }
    if options.limits is not None:
        kwargs["limits"] = options.limits
    return kwargs


def standard_headers() -> dict[str, str]:
    """Return the SDK's standard request headers."""
    return {"User-Agent": f"scion-sdk/{__version__}"}


def _client_kwargs(options: HttpClientOptions) -> dict[str, Any]:
    if urlsplit(options.base_url).scheme == "http":
        _logger.warning(
            "plaintext HTTP client for %s: requests and credentials are not encrypted",
            redact_origin(options.base_url),
        )
    headers = httpx.Headers(standard_headers())
    headers.update(options.headers)
    if options.route_host is not None:
        # The site name for the wire; dial, pin, SNI and the egress guard all
        # keep using the base_url host.
        headers["Host"] = options.route_host
    return {
        "base_url": options.base_url,
        "timeout": connect_limited(options.timeout),
        "auth": options.auth,
        "headers": headers,
        "trust_env": False,
        "follow_redirects": False,
    }


def _check_base_host(options: HttpClientOptions) -> None:
    if options.pin_egress:
        _check_pinned_base_host(
            urlsplit(options.base_url).hostname or "",
            EgressOptions(
                allowed_private_hosts=options.allowed_private_hosts,
                allow_loopback=options.allow_loopback,
            ),
        )


class AirgapViolation(RuntimeError):
    """A request or proxy is outside the air-gap network boundary."""


_LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


def _airgap_local(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return any(address in network for network in _LOCAL_NETWORKS)


def _check_airgap(request: httpx.Request, proxy: str | None) -> None:
    mode = str(setting("AIRGAP_MODE", "") or "").strip().lower()
    if mode in {"", "0", "false", "no", "off", "n", "f"}:
        return
    if mode not in {"1", "true", "yes", "on", "y", "t"}:
        raise AirgapViolation("air-gap mode configuration is invalid")
    if proxy is not None or not _airgap_local(request.url.host):
        raise AirgapViolation("air-gap mode refused a non-local destination or proxy")


class _AirgapTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, proxy: str | None) -> None:
        self._inner = inner
        self._proxy = proxy

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        _check_airgap(request, self._proxy)
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


class _AsyncAirgapTransport(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport, proxy: str | None) -> None:
        self._inner = inner
        self._proxy = proxy

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        _check_airgap(request, self._proxy)
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


@overload
def build_http_client(
    options: HttpClientOptions,
    *,
    async_: Literal[False] = False,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client: ...


@overload
def build_http_client(
    options: HttpClientOptions,
    *,
    async_: Literal[True],
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient: ...


def build_http_client(
    options: HttpClientOptions,
    *,
    async_: bool = False,
    transport: httpx.BaseTransport | httpx.AsyncBaseTransport | None = None,
) -> httpx.Client | httpx.AsyncClient:
    """A governed client, synchronous or (``async_=True``) asynchronous.

    ``transport`` replaces the network transport (tests); it is still wrapped
    by the retrying, logging transport, and the TLS profile does not apply to it.
    """
    _check_base_host(options)
    if async_:
        base: Any = httpx.AsyncHTTPTransport
        governed_type: Any = AsyncGovernedTransport
        pinned_type: Any = AsyncDnsPinnedEgressTransport
        airgap_type: Any = _AsyncAirgapTransport
        session_transport_type: Any = _AsyncSessionTransport
        session_client_type: Any = _AsyncSessionClient
        client_type: Any = (
            _AsyncRaisingClient if options.raise_on_status else AsyncPathCheckedClient
        )
        if options.raise_on_status:
            session_client_type = _AsyncRaisingSessionClient
    else:
        base = httpx.HTTPTransport
        governed_type = GovernedTransport
        pinned_type = DnsPinnedEgressTransport
        airgap_type = _AirgapTransport
        session_transport_type = _SessionTransport
        session_client_type = _SessionClient
        client_type = _RaisingClient if options.raise_on_status else PathCheckedClient
        if options.raise_on_status:
            session_client_type = _RaisingSessionClient
    inner = transport or base(**_transport_kwargs(options))
    governed = governed_type(
        inner,
        policy=options.retry,
        logger=_logger,
        isolate_cookies=isolates_cookies(options.auth),
    )
    if options.pin_egress:
        governed = pinned_type(
            governed,
            allowed_private_hosts=options.allowed_private_hosts,
            allow_loopback=options.allow_loopback,
            verify_peer=options.verify_pinned_peer,
            route_host=options.route_host,
        )
    proxy = options.tls.proxy_url if options.tls else None
    final_transport = airgap_type(governed, proxy)
    if options.payment is not None:
        payment_type = AsyncPaymentTransport if async_ else PaymentTransport
        final_transport = payment_type(final_transport, options.payment)
    session_auth = _session_auth(options.auth)
    if session_auth is not None:
        final_transport = session_transport_type(final_transport, session_auth)
        session_client: httpx.Client | httpx.AsyncClient = session_client_type(
            session_auth, transport=final_transport, **_client_kwargs(options)
        )
        return session_client
    client: httpx.Client | httpx.AsyncClient = client_type(
        transport=final_transport, **_client_kwargs(options)
    )
    return client
