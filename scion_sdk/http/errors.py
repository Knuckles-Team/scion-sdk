"""Exceptions that carry an RFC 9457 problem.

Every error the governed client raises is a :class:`HttpProblemError`, which is
an :class:`~scion_sdk.exceptions.ApiError`; 401 and 403 are also
:class:`~scion_sdk.exceptions.UnauthorizedError`, so connector
``except`` clauses written against the SDK exceptions keep their meaning.
"""

from __future__ import annotations

import httpx

from scion_sdk.exceptions import ApiError, UnauthorizedError
from scion_sdk.http.problems import ProblemDetails
from scion_sdk.http.redaction import redact_origin
from scion_sdk.http.retry import (
    is_tls_verification_failure,
    parse_retry_after,
)

__all__ = [
    "REASON_CONFLICT",
    "REASON_INVALID_ARGUMENT",
    "REASON_RATE_LIMITED",
    "REASON_TIMEOUT",
    "REASON_UNAUTHORIZED",
    "REASON_UPSTREAM_UNAVAILABLE",
    "HttpConflictError",
    "HttpInvalidArgumentError",
    "HttpProblemError",
    "HttpRateLimitedError",
    "HttpStatusError",
    "HttpUnauthorizedError",
    "ResponseTooLargeError",
    "RetriesExhaustedError",
    "TlsVerificationError",
    "UpstreamTimeoutError",
    "UpstreamUnavailableError",
    "error_for_response",
    "error_for_transport_failure",
]


#: The stable refusal codes an upstream failure is served under.
REASON_RATE_LIMITED = "RATE_LIMITED"
REASON_INVALID_ARGUMENT = "INVALID_ARGUMENT"
REASON_UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
REASON_TIMEOUT = "TIMEOUT"
REASON_UNAUTHORIZED = "UNAUTHORIZED"
REASON_CONFLICT = "CONFLICT"


class HttpProblemError(ApiError):
    """An upstream call failed; ``problem`` describes how.

    ``reason`` and ``code`` make it a typed refusal: the MCP error handling serves
    it as ``"<reason>: <message>"`` with ``{"reason": <reason>}``, so the caller
    sees a stable code instead of an internal error (SCION-CONNECTOR-CONTROL-R025.9).
    """

    #: JSON-RPC server error code the refusal is served under.
    code: int = -32000
    _reason: str = REASON_UPSTREAM_UNAVAILABLE

    @property
    def reason(self) -> str:
        """The stable refusal code."""
        return self._reason

    def __init__(self, problem: ProblemDetails) -> None:
        super().__init__(problem.title or problem.type)
        self.problem = problem


class HttpUnauthorizedError(HttpProblemError, UnauthorizedError):
    """The upstream rejected the credentials (401) or the access (403)."""

    _reason = REASON_UNAUTHORIZED


class HttpInvalidArgumentError(HttpProblemError):
    """The upstream refused the request as malformed or unprocessable (400, 422)."""

    _reason = REASON_INVALID_ARGUMENT


class HttpConflictError(HttpProblemError):
    """The request conflicts with the current state (409, 412); do not repeat it as it is."""

    _reason = REASON_CONFLICT


class HttpStatusError(HttpProblemError):
    """Any other error status; the message names it (``... (HTTP 503)``)."""

    def __init__(self, problem: ProblemDetails) -> None:
        super().__init__(problem)
        self.args = (f"{problem.title or problem.type} (HTTP {problem.status})",)


class HttpRateLimitedError(HttpProblemError):
    """The upstream answered 429; ``retry_after`` is in seconds when known."""

    _reason = REASON_RATE_LIMITED

    @property
    def retry_after(self) -> float | None:
        """Seconds the upstream asked the caller to wait."""
        value = self.problem.extensions.get("retry_after")
        return float(value) if isinstance(value, int | float) else None


class UpstreamTimeoutError(HttpProblemError):
    """The upstream did not answer within the timeout."""

    _reason = REASON_TIMEOUT


class UpstreamUnavailableError(HttpProblemError):
    """No connection to the upstream could be established."""


class TlsVerificationError(HttpProblemError):
    """The upstream's certificate did not verify against the TLS profile."""


class RetriesExhaustedError(HttpProblemError):
    """Every attempt the retry policy allowed failed.

    ``reason`` is ``TIMEOUT`` when the failures were timeouts.
    """

    @property
    def reason(self) -> str:
        """``TIMEOUT`` for timeouts, otherwise ``UPSTREAM_UNAVAILABLE``."""
        cause = self.problem.extensions.get("cause")
        timed_out = isinstance(cause, str) and cause.endswith("Timeout")
        return REASON_TIMEOUT if timed_out else REASON_UPSTREAM_UNAVAILABLE


class ResponseTooLargeError(HttpProblemError):
    """A response body exceeded its size bound."""


def error_for_response(
    response: httpx.Response, body: bytes
) -> HttpProblemError | None:
    """The error an HTTP response represents, or ``None`` below status 400."""
    status = response.status_code
    if status < 400:
        return None
    # Upstream problem fields may echo request credentials or private data.
    # Public errors carry only SDK-derived status details.
    problem = ProblemDetails.for_status(status)
    if status in (401, 403):
        return HttpUnauthorizedError(problem)
    if status in (400, 422):
        return HttpInvalidArgumentError(problem)
    if status in (409, 412):
        return HttpConflictError(problem)
    if status != 429:
        return HttpStatusError(problem)
    retry_after = parse_retry_after(response.headers.get("retry-after"))
    if retry_after is not None:
        extensions = {**problem.extensions, "retry_after": retry_after}
        problem = problem.model_copy(update={"extensions": extensions})
    return HttpRateLimitedError(problem)


def error_for_transport_failure(
    error: httpx.TransportError, request: httpx.Request, *, attempts: int
) -> HttpProblemError:
    """The error a transport failure represents after ``attempts`` attempts."""
    target = f"{request.method} {redact_origin(request.url)}"
    cause = type(error).__name__
    if is_tls_verification_failure(error):
        return TlsVerificationError(
            ProblemDetails.sdk(
                "tls-verification-failed",
                "Certificate verification failed",
                detail=target,
            )
        )
    if attempts > 1:
        return RetriesExhaustedError(
            ProblemDetails.sdk(
                "retries-exhausted",
                "Retries exhausted",
                detail=target,
                attempts=attempts,
                cause=cause,
            )
        )
    if isinstance(error, httpx.TimeoutException):
        return UpstreamTimeoutError(
            ProblemDetails.sdk(
                "timeout", "Upstream timed out", detail=target, cause=cause
            )
        )
    if isinstance(error, httpx.ConnectError):
        return UpstreamUnavailableError(
            ProblemDetails.sdk(
                "unavailable", "Upstream unavailable", detail=target, cause=cause
            )
        )
    return HttpProblemError(
        ProblemDetails.sdk(
            "transport-failed", "Upstream transport failed", detail=target, cause=cause
        )
    )
