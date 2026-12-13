"""Outbound Kerberos SPNEGO Negotiate authentication from a keytab or cache.

A connector authenticates to a Kerberos-protected system with SPNEGO
``Negotiate``: the client answers the server's ``401`` challenge with a
Negotiate token, steps the server token through one security context and,
with mutual authentication on, verifies the server token before the response
is trusted. The credential source is a keytab or a credential cache. A
keytab arrives as a secret reference and never as a value in configuration,
logs or errors; base64 keytab content becomes a bounded temporary keytab the
helper removes after credential acquisition.

Requires the ``kerberos`` extra: ``pip install scion-sdk[kerberos]``. The
GSSAPI import is lazy, so a base install imports and runs; building the auth
refuses with a named error when the runtime is missing.
"""

from __future__ import annotations

import base64
import os
import re
import tempfile
from collections.abc import Generator
from typing import Protocol, cast

import httpx

from scion_sdk.credentials.resolution import resolve_secret_reference
from scion_sdk.credentials.resolver import CredentialResolver
from scion_sdk.exceptions import AuthError

__all__ = [
    "KERBEROS_CONFIG_INCOMPLETE",
    "KERBEROS_TICKET_FAILED",
    "KERBEROS_UNAVAILABLE",
    "KerberosAuth",
    "KerberosConfigurationError",
    "KerberosContext",
    "KerberosGSS",
    "KerberosTicketError",
    "KerberosUnavailableError",
    "kerberos_auth",
]

#: Every refusal code the Kerberos helper emits.
KERBEROS_CONFIG_INCOMPLETE = "KERBEROS_CONFIG_INCOMPLETE"
KERBEROS_TICKET_FAILED = "KERBEROS_TICKET_FAILED"
KERBEROS_UNAVAILABLE = "KERBEROS_UNAVAILABLE"

#: The SPNEGO mechanism OID (RFC 4178).
_SPNEGO_OID = "1.3.6.1.5.5.2"

#: Bound on negotiation steps, so a server that never completes cannot loop.
_MAX_STEPS = 8

_NEGOTIATE_RE = re.compile(r"Negotiate[ \t]*([A-Za-z0-9+/=]*)", re.IGNORECASE)


class KerberosConfigurationError(AuthError):
    """The helper is missing a principal, a service name or one credential source."""

    code = KERBEROS_CONFIG_INCOMPLETE


class KerberosTicketError(AuthError):
    """The keytab or cache produced no ticket, or the Negotiate exchange failed."""

    code = KERBEROS_TICKET_FAILED


class KerberosUnavailableError(AuthError):
    """The GSSAPI runtime is not installed; install the ``kerberos`` extra."""

    code = KERBEROS_UNAVAILABLE


class KerberosContext(Protocol):
    """One GSSAPI security context mid-Negotiate exchange."""

    @property
    def complete(self) -> bool:
        """True once the exchange finished and the peer proved its identity."""
        ...

    def step(self, token: bytes | None) -> bytes | None:
        """Feed the peer token and return the next token, or ``None``."""
        ...


class KerberosGSS(Protocol):
    """The GSSAPI surface the helper drives; a test substitutes a fake."""

    def negotiate_context(
        self,
        *,
        principal: str,
        keytab: str,
        cache: str,
        service: str,
        host: str,
        mutual: bool,
    ) -> KerberosContext:
        """Acquire credentials and open the initiate context for ``service@host``."""
        ...


def _challenge(response: httpx.Response) -> bytes | None:
    """The Negotiate token of ``response``, ``None`` without a challenge.

    A bare ``Negotiate`` challenge (no token yet) yields ``b""``. Malformed
    base64 refuses the exchange.
    """
    match = _NEGOTIATE_RE.search(response.headers.get("www-authenticate", ""))
    if match is None:
        return None
    try:
        return base64.b64decode(match.group(1), validate=True)
    except ValueError as exc:
        raise KerberosTicketError(
            "the server challenge carries a malformed Negotiate token"
        ) from exc


def _keytab_source(
    reference: str, resolver: CredentialResolver | None
) -> tuple[str, bool]:
    """Resolve the keytab reference to a path, plus whether it is temporary.

    A resolved value naming an existing file is used as is. Any other value
    is strict base64 keytab content, materialized as a 0600 temporary file
    the caller removes after credential acquisition.

    Raises:
        KerberosConfigurationError: the reference is neither a file nor base64.
    """
    value = resolve_secret_reference(reference, resolver)
    if os.path.isfile(value):
        return value, False
    try:
        content = base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise KerberosConfigurationError(
            "the keytab reference is neither an existing file nor base64 keytab content"
        ) from exc
    if not content:
        raise KerberosConfigurationError("the keytab reference holds no keytab content")
    handle, path = tempfile.mkstemp(prefix="scion-kerberos-", suffix=".keytab")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
    except BaseException:
        os.unlink(path)
        raise
    return path, True


class _GssApiLayer:
    """The ``kerberos`` extra's GSSAPI runtime, imported lazily."""

    def negotiate_context(
        self,
        *,
        principal: str,
        keytab: str,
        cache: str,
        service: str,
        host: str,
        mutual: bool,
    ) -> KerberosContext:
        try:
            import gssapi
        except ImportError as exc:
            raise KerberosUnavailableError(
                "Kerberos auth requires the GSSAPI runtime; install it with "
                "`pip install scion-sdk[kerberos]`"
            ) from exc
        try:
            store: dict[bytes | str, bytes | str] = (
                {"client_keytab": keytab} if keytab else {"ccache": cache}
            )
            name = (
                gssapi.Name(principal, gssapi.NameType.krb5_nt_principal_name)
                if keytab
                else None
            )
            flags: int = gssapi.RequirementFlag.out_of_sequence_detection
            if mutual:
                flags = flags | gssapi.RequirementFlag.mutual_authentication
            context = gssapi.SecurityContext(
                usage="initiate",
                flags=flags,
                name=gssapi.Name(
                    f"{service}@{host}", gssapi.NameType.hostbased_service
                ),
                creds=gssapi.Credentials(store=store, name=name),
                mech=gssapi.OID.from_int_seq(_SPNEGO_OID),
            )
        except Exception as exc:
            raise KerberosTicketError(
                "the keytab or cache could not produce a ticket for this negotiation"
            ) from exc
        return cast(KerberosContext, context)


class KerberosAuth(httpx.Auth):
    """Answers a ``Negotiate`` challenge from a keytab or credential cache."""

    def __init__(
        self,
        *,
        principal: str,
        keytab_ref: str = "",
        cache: str = "",
        service: str = "HTTP",
        host: str = "",
        mutual: bool = True,
        resolver: CredentialResolver | None = None,
        gss: KerberosGSS | None = None,
    ) -> None:
        if not principal.strip():
            raise KerberosConfigurationError("Kerberos auth needs a principal")
        if not service.strip():
            raise KerberosConfigurationError("Kerberos auth needs a service name")
        if bool(keytab_ref) == bool(cache):
            raise KerberosConfigurationError(
                "Kerberos auth needs exactly one of keytab_ref or cache"
            )
        self._principal = principal
        self._keytab_ref = keytab_ref
        self._cache = cache
        self._service = service
        self._host = host
        self._mutual = mutual
        self._resolver = resolver
        self._gss = gss if gss is not None else _GssApiLayer()

    def __repr__(self) -> str:
        return (
            f"KerberosAuth(principal={self._principal!r}, "
            f"service={self._service!r}, host={self._host!r})"
        )

    def auth_flow(
        self, request: httpx.Request
    ) -> Generator[httpx.Request, httpx.Response, None]:
        """Answer the challenge with step tokens and verify the server token."""
        response = yield request
        token = _challenge(response)
        if response.status_code != 401 or token is None:
            return
        context = self._negotiate(request.url.host)
        for _ in range(_MAX_STEPS):
            out = context.step(token or None)
            if out is None:
                break
            request.headers["Authorization"] = (
                f"Negotiate {base64.b64encode(out).decode('ascii')}"
            )
            response = yield request
            if context.complete:
                break
            token = _challenge(response)
            if token is None:
                break
        if self._mutual and not context.complete:
            raise KerberosTicketError(
                "the Negotiate exchange did not complete; "
                "the server identity is unverified"
            )

    def _negotiate(self, host: str) -> KerberosContext:
        keytab, temporary = "", False
        if self._keytab_ref:
            keytab, temporary = _keytab_source(self._keytab_ref, self._resolver)
        try:
            return self._gss.negotiate_context(
                principal=self._principal,
                keytab=keytab,
                cache=self._cache,
                service=self._service,
                host=self._host or host,
                mutual=self._mutual,
            )
        finally:
            if temporary:
                os.unlink(keytab)


def kerberos_auth(
    *,
    principal: str,
    keytab_ref: str = "",
    cache: str = "",
    service: str = "HTTP",
    host: str = "",
    mutual: bool = True,
    resolver: CredentialResolver | None = None,
    gss: KerberosGSS | None = None,
) -> KerberosAuth:
    """Kerberos SPNEGO Negotiate auth from a keytab reference or credential cache.

    Raises:
        KerberosConfigurationError: the principal, service or credential
            source is missing or both sources are named.
    """
    return KerberosAuth(
        principal=principal,
        keytab_ref=keytab_ref,
        cache=cache,
        service=service,
        host=host,
        mutual=mutual,
        resolver=resolver,
        gss=gss,
    )
