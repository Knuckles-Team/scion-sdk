"""Importable log redaction for fleet HTTP clients.

CONCEPT:MERISTEM-ECO.ui.fleet-http-client-library — Fleet HTTP Client Library

Promotes the secret-redaction patterns duplicated across the per-repo
``scripts/security_sanitizer.py`` copies (and okta-agent's ``redact_secrets``)
into one importable module:

* ``Authorization``-style scheme credentials (``Bearer``/``SSWS``/``Basic``/
  ``Token`` followed by token material);
* credentials embedded in DSN / URL authority components;
* well-known token shapes (GitHub/GitLab PATs, AWS access keys, ``sk-`` keys,
  Slack ``xox*`` tokens);
* ``key=value`` / ``"key": "value"`` secret assignments;
* caller-registered literal secret values.

:class:`LogRedactor` is a :class:`logging.Filter` wired as the default filter
for :class:`~scion_sdk.httpsupport.BaseApiClient` loggers, so credential
material never reaches log sinks even when callers log raw responses.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable

from scion_sdk.secret_names import joined_names, spelled_names

__all__ = ["REDACTED", "LogRedactor", "contains_secret", "redact_text"]

REDACTED = "***REDACTED***"

#: ``Bearer <jwt>`` / ``SSWS <token>`` / ``Basic <b64>`` / ``Token <token>``.
_AUTH_SCHEME_RE = re.compile(r"\b(Bearer|SSWS|Basic|Token)\s+[A-Za-z0-9._~+/=-]{6,}")

#: Notification addresses of the common notifier schemes: everything after the
#: scheme is the credential.
_NOTIFIER_RE = re.compile(
    r"\b(apprise|apprises|bark|barks|chanify|discord|flock|form|forms|gchat|gotify"
    r"|gotifys|guilded|hassio|hassios|ifttt|join|json|jsons|kodi|lametric|mailgun"
    r"|mailto|mailtos|mastodon|mastodons|matrix|matrixs|mmost|mmosts|msteams|nctalk"
    r"|ncloud|notica|notifico|ntfy|ntfys|o365|opsgenie|pagerduty|pagertree|pbul|pover"
    r"|prowl|pushdeer|pushed|pushme|pushsafer|revolt|rocket|rockets|ryver|sendgrid"
    r"|ses|signal|signals|simplepush|slack|smtp2go|sns|sparkpost|spush|strmlabs"
    r"|synology|teams|tgram|toot|toots|twilio|vapid|webex|whatsapp|wxteams|xml|xmls"
    r"|zulip)://[^\s\"'<>]+",
    re.IGNORECASE,
)

#: Web addresses of known webhook forms, where the path is the credential.
_WEBHOOK_PATH_RE = re.compile(
    r"(https?://(?:hooks\.slack\.com/services/"
    r"|(?:discord|discordapp)\.com/api/webhooks/"
    r"|[^\s\"'<>?]+/hooks/(?=[a-z0-9]{26}(?![a-z0-9]))))[^\s\"'<>?]+",
    re.IGNORECASE,
)

#: A query value whose name says that it is a credential.
_SECRET_QUERY_RE = re.compile(
    r"([?&](?:[a-z0-9]+[_-])*(?<!page_)(?<!sync_)(?:"
    rf"{spelled_names('[_-]?')}"
    r"|pass|sig|sign|signature|auth|tempauth|sas|jwt|hmac|policy|hdnea|hdnts)=)[^&#\s\"'<>]+",
    re.IGNORECASE,
)

#: DSN credentials embedded in URL authority components (postgres/amqp/redis/...);
#: the user part may be empty (``redis://:password@host``). A password may hold ``/``
#: or ``@``; digits before the first ``/`` are a port and no password.
#: The length is limited so that a long line without ``@`` is read once.
_DSN_CREDENTIALS_RE = re.compile(
    r"\b([a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:@\[]*):"
    r"(?:(?!\d{1,5}/)[^@/\s'\"<>]{0,512}/[^@\s'\"<>]{0,512}"
    r"|[^@/\s]+(?:@[^@/\s'\"<>,;]+)*)@"
)

#: A private key block, up to its end line or, when that is cut off, the end of the text.
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"(?:.*?-----END [A-Z0-9 ]*PRIVATE KEY-----|.*)",
    re.DOTALL,
)

#: Well-known token shapes that are secrets regardless of context.
_TOKEN_SHAPES_RE = re.compile(
    r"\b(?:ghp_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}"
    r"|sk-[A-Za-z0-9_\-]{20,}|xox[a-z]-[A-Za-z0-9\-]{10,})"
)

#: What follows the name in an assignment. The quotes may be escaped, as in JSON inside
#: a JSON line. A quoted value ends at its closing quote; any other, or one whose
#: closing quote is missing, at the first separator.
_ASSIGNED_VALUE = (
    r"(?:\\{0,7}['\"])?\s*[:=]\s*)"
    r"(?:(?P<quote>\\{0,7}['\"])(?!(?:Bearer|Basic|SSWS|Token)\b)"
    r"(?:(?!(?P=quote))[^\n]){6,}(?=(?P=quote))"
    r"|(?P<open>(?:\\{0,7}['\"])?)(?!(?:Bearer|Basic|SSWS|Token)\b)"
    r"(?:[^\s'\",;&\\]|\\(?!\\{0,7}['\"])){6,})"
)

#: ``tokens`` is also a number of words, and a plural with a number is no secret.
_NO_NUMBER = r"(?!(?:\\{0,7}['\"])?\s*[:=]\s*\d+\b)"

#: The same names written together, ``accessToken`` or ``dbPassword``. The case tells
#: where a word begins, so this pattern minds it.
_JOINED_NAME_ASSIGNMENT_RE = re.compile(
    r"(?P<key>\b(?![A-Za-z0-9]*(?:[Cc]ontinuation|[Pp]age|[Ff]encing|[Cc]ancellation"
    r"|[Nn]ext|[Ss]ync|[Cc]ursor)Token\b)"
    rf"[A-Za-z][A-Za-z0-9]*(?:{joined_names()}|Authorization|AuthorizationHeader"
    rf"|WebhookUrls?|SecretText|SecretId|PrivateKeyPem|Cookies"
    rf"|(?:{joined_names()})s{_NO_NUMBER})(?:_?\d+)?\b" + _ASSIGNED_VALUE
)

#: ``token=...`` / ``"api_key": "..."`` style assignments. A scheme keyword
#: as the value (``Authorization: Bearer <tok>``) is left to the scheme
#: pattern above so the redacted output keeps its readable structure.
_SECRET_ASSIGNMENT_RE = re.compile(
    # A cursor token holds no secret.
    r"(?P<key>\b(?!(?:[A-Za-z0-9]+[_-])*(?:continuation|page|fencing|cancellation"
    r"|next|sync|cursor)[_-]token)"
    # The word, also as the end of a longer name (``DB_PASSWORD``); ``pass``
    # only as the end of one, so that a test report stays readable.
    # A key is a secret by the word before it: ``primary_key`` and
    # ``access_key_id`` are none.
    rf"(?:(?:[A-Za-z0-9]+[_-])*(?:{spelled_names('[_-]?')}"
    r"|authorization(?:[_-]?header)?|webhook[_-]?urls?|cookies"
    r"|secret[_-]?(?:text|id)|private[_-]?key[_-]?pem"
    rf"|(?:{spelled_names('[_-]?')})s{_NO_NUMBER})"
    r"|(?:[A-Za-z0-9]+[_-])+pass)(?:[_-]?\d+)?\b" + _ASSIGNED_VALUE,
    re.IGNORECASE,
)


def _hide_value(match: re.Match[str]) -> str:
    """The assignment with its value hidden; a quote before the value stays."""
    quote = match.group("quote") or match.group("open") or ""
    return match.group("key") + quote + REDACTED


def redact_text(text: str, secrets: Iterable[str] | None = None) -> str:
    """Strip credential material from arbitrary text.

    Args:
        text: The text to redact.
        secrets: Optional literal secret values to replace wherever they
            appear (e.g. the client's live token), in addition to the
            pattern-based redaction.

    Returns:
        The text with every detected credential replaced by ``***REDACTED***``
        (DSN passwords keep their surrounding ``user:...@host`` structure).
    """
    for secret in secrets or ():
        if secret:
            text = text.replace(secret, REDACTED)
    text = _PRIVATE_KEY_RE.sub(REDACTED, text)
    text = _AUTH_SCHEME_RE.sub(rf"\1 {REDACTED}", text)
    text = _DSN_CREDENTIALS_RE.sub(rf"\1:{REDACTED}@", text)
    text = _TOKEN_SHAPES_RE.sub(REDACTED, text)
    text = _SECRET_ASSIGNMENT_RE.sub(_hide_value, text)
    text = _JOINED_NAME_ASSIGNMENT_RE.sub(_hide_value, text)
    text = _NOTIFIER_RE.sub(rf"\1://{REDACTED}", text)
    text = _WEBHOOK_PATH_RE.sub(rf"\1{REDACTED}", text)
    text = _SECRET_QUERY_RE.sub(rf"\1{REDACTED}", text)
    return text


def contains_secret(text: str) -> bool:
    """Return ``True`` if ``text`` contains a credential-shaped substring.

    Reuses the same detectors as :func:`redact_text` (scheme credentials, DSN-
    embedded credentials, well-known PAT/API-key token shapes, and
    ``key=value``/``"key": "value"`` secret assignments) as a pure membership
    check — for a guardrail/policy that needs to **block** on a secret rather
    than redact it (e.g. ``capabilities/content_guardrails.py``'s forbidden-
    content guardrail, which blocks an agent output that would otherwise leak
    a credential to the caller).
    """
    if not text:
        return False
    return bool(
        _PRIVATE_KEY_RE.search(text)
        or _AUTH_SCHEME_RE.search(text)
        or _DSN_CREDENTIALS_RE.search(text)
        or _TOKEN_SHAPES_RE.search(text)
        or _SECRET_ASSIGNMENT_RE.search(text)
        or _JOINED_NAME_ASSIGNMENT_RE.search(text)
    )


class LogRedactor(logging.Filter):
    """Logging filter that redacts secrets from every record it sees.

    Attach to a logger (``logger.addFilter(LogRedactor())``) to guarantee
    pattern-based redaction; register literal secrets via :meth:`add_secret`
    or a live :meth:`add_secrets_provider` callable (e.g. an auth strategy's
    ``secrets`` method) for values the patterns cannot infer.
    """

    def __init__(
        self,
        secrets: Iterable[str] = (),
        secrets_provider: Callable[[], Iterable[str]] | None = None,
    ) -> None:
        super().__init__()
        self._secrets: set[str] = {s for s in secrets if s}
        self._providers: list[Callable[[], Iterable[str]]] = []
        if secrets_provider is not None:
            self._providers.append(secrets_provider)

    def add_secret(self, secret: str) -> None:
        """Register one literal secret value for redaction."""
        if secret:
            self._secrets.add(secret)

    def add_secrets_provider(self, provider: Callable[[], Iterable[str]]) -> None:
        """Register a callable yielding the current secret values."""
        self._providers.append(provider)

    def _current_secrets(self) -> list[str]:
        secrets = list(self._secrets)
        for provider in self._providers:
            try:
                provided = [s for s in provider() if s]
            except Exception:
                provided = []
            secrets.extend(provided)
        return secrets

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = redact_text(message, self._current_secrets())
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True
