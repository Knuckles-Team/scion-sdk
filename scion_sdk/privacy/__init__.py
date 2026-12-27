"""Privacy guard for values that cross a persistence or telemetry boundary.

Replaces ``agent_utilities.security.persistence_privacy``. Deterministic and
dependency-free: it removes known identifier formats (SSN, card, e-mail, token,
phone, IP and MAC addresses, IBAN, machine paths), secret-bearing fields,
location fields and personal-name fields before a value enters the knowledge
graph, logs or an external trace sink. Structural identifiers (``id``,
``source``, ``target`` ...) keep their value so keys and edges never collapse.

Runtime deny terms are the local account and host names plus the optional list
behind ``PERSISTENCE_PRIVACY_DENY_TERMS_REF`` (a secret reference); the terms
never appear in reports. ``persistence_reference`` keys its digest with the
secret behind ``PERSISTENCE_IDENTITY_HMAC_KEY_REF`` when set.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any

from scion_sdk.httpsupport.redaction import redact_text
from scion_sdk.plain_places import PlainPlaces
from scion_sdk.privacy._urls import _public_hostname, _split_http_url
from scion_sdk.privacy_reference import persistence_reference
from scion_sdk.privacy_rules import (
    HIDDEN_SECRET,
    PATTERNS,
    STRUCTURAL_ID_FIELDS,
    field_name,
    field_redaction,
    holds_secret,
    infrastructure_value_field,
    is_secret_field,
    masked_secrets,
    runtime_deny_terms,
    usable_terms,
)
from scion_sdk.secret_names import is_secret_list

__all__ = [
    "PersistencePrivacyGuard",
    "PrivacyReport",
    "persistence_reference",
    "public_http_url",
    "sanitize_for_persistence",
    "sanitize_tool_response",
]


#: Patterns for addresses; an infrastructure URL keeps its host address.
_ADDRESS_PATTERNS = frozenset({"ipv4"})
#: A command-line option that stands alone, so its value is the next entry.
_OPTION = re.compile(r"--?([A-Za-z][\w-]*)")
#: The same in one text. A value of letters only is a word of a sentence or a
#: placeholder, as in "use --token to sign in".
_OPTION_IN_TEXT = re.compile(
    r"((?<!\S)--?([A-Za-z][\w-]*)[ \t]+)(?![-<$\[{*])(?![A-Za-z]+(?:\s|$))\S+"
)
#: ``-u name:secret`` of a command line, as ``curl`` takes it.
_USER_IN_TEXT = re.compile(r"((?<!\S)(?:-u|--user)[ \t=]*['\"]?[^\s:'\"]+:)[^\s'\"]+")


@dataclass(frozen=True)
class PrivacyReport:
    """Non-sensitive summary of one sanitization pass."""

    redactions: int
    detected_types: tuple[str, ...]

    @property
    def changed(self) -> bool:
        """Whether anything was redacted."""
        return self.redactions > 0

    def as_dict(self) -> dict[str, Any]:
        """The report as JSON data."""
        return {
            "redactions": self.redactions,
            "detected_types": list(self.detected_types),
        }


def public_http_url(value: Any) -> bool:
    """Whether ``value`` is an absolute ``http(s)`` URL to a public host.

    A URL with credentials, or one naming a loopback, private, link-local or
    single-label host, is not public and stays redacted.
    """
    parts = _split_http_url(value)
    if parts is None or parts.scheme not in {"http", "https"}:
        return False
    host = (parts.hostname or "").lower()
    if not host or parts.username is not None or parts.password is not None:
        return False
    return _public_hostname(host)


class PersistencePrivacyGuard:
    """Deep sanitizer for data entering durable or external observability stores."""

    def __init__(
        self,
        *,
        deny_terms: Iterable[str] | None = None,
        citable_fields: Iterable[str] = (),
    ) -> None:
        self._citable = frozenset(field_name(name) for name in citable_fields)
        terms = runtime_deny_terms() if deny_terms is None else usable_terms(deny_terms)
        self._patterns = (
            *PATTERNS,
            *(
                ("identity_term", re.compile(re.escape(term), re.IGNORECASE))
                for term in terms
            ),
        )

    def sanitize(
        self, value: Any, *, record_class: str | None = None
    ) -> tuple[Any, PrivacyReport]:
        """A sanitized copy of ``value`` and what was redacted.

        ``record_class`` is the ontology class of the top-level record, when
        the caller knows it; redaction then decides from that class.
        """
        counts: dict[str, int] = {}
        clean = self._value(value, counts, (), record_class)
        return clean, PrivacyReport(sum(counts.values()), tuple(sorted(counts)))

    def sanitize_text(self, value: str) -> tuple[str, PrivacyReport]:
        """:meth:`sanitize` for one string."""
        clean, report = self.sanitize(value)
        return str(clean), report

    def _value(
        self,
        value: Any,
        counts: dict[str, int],
        context: tuple[str, ...],
        declared: str | None = None,
    ) -> Any:
        if isinstance(value, str):
            return self._text(value, counts)
        if isinstance(value, dict):
            return {
                key: self._entry(str(key), item, counts, context, value, declared)
                for key, item in value.items()
            }
        if isinstance(value, list | tuple | set | frozenset):
            return [self._value(item, counts, context) for item in value]
        if isinstance(value, int | float | bool) or value is None:
            return value
        counts["opaque_object"] = counts.get("opaque_object", 0) + 1
        return f"[REDACTED_OBJECT:{type(value).__name__}]"

    def _entry(
        self,
        key: str,
        item: Any,
        counts: dict[str, int],
        context: tuple[str, ...],
        record: dict[Any, Any],
        declared: str | None = None,
    ) -> Any:
        field = field_name(key)
        if field in self._citable and public_http_url(item):
            return item
        redaction = field_redaction(field, item, context, record, declared)
        if redaction is not None:
            label, replacement = redaction
            counts[label] = counts.get(label, 0) + 1
            return replacement
        if is_secret_list(field) and isinstance(item, dict | list | tuple):
            shown = masked_secrets(field, item, lambda each: each)
            if shown != item:
                counts["secret_field"] = counts.get("secret_field", 0) + 1
            item = shown
        if field in STRUCTURAL_ID_FIELDS and isinstance(item, str):
            return item
        if isinstance(item, str) and infrastructure_value_field(
            field, context, record, declared
        ):
            # An infrastructure address is not personal; credentials still go.
            return self._text(item, counts, skip=_ADDRESS_PATTERNS)
        return self._value(item, counts, (*context, field))

    def _text(
        self, value: str, counts: dict[str, int], skip: frozenset[str] = frozenset()
    ) -> str:
        clean = value
        for label, pattern in self._patterns:
            if label in skip:
                continue
            clean, count = pattern.subn(f"[REDACTED_{label.upper()}]", clean)
            if count:
                counts[label] = counts.get(label, 0) + count
        return clean


def sanitize_for_persistence(
    value: Any, *, deny_terms: Iterable[str] | None = None
) -> tuple[Any, PrivacyReport]:
    """Sanitize ``value``; the report carries only counts and types."""
    return PersistencePrivacyGuard(deny_terms=deny_terms).sanitize(value)


def sanitize_tool_response(
    value: Any, *, plain: Collection[str] | PlainPlaces = ()
) -> Any:
    """Redact only secrets from a tool response or tool error; keep the cause visible.

    A tool result goes back to the caller that asked for it, not into a store,
    so it is not scrubbed like :func:`sanitize_for_persistence`. Local file
    paths, host names and addresses named in a result or an error stay, because
    they are usually the cause the caller needs (SCION-CONNECTOR-CONTROL-R025.7).
    Removed: values under secret-named fields (``password``, ``token``,
    ``api_key``, ...), scheme credentials (``Bearer ...``), credentials embedded
    in URLs, well-known token shapes, ``key=value`` secret assignments, the pair of a
    header and the value of a command-line option with a secret name.
    ``plain`` holds the fields, or the places in the answer, that the connector states as
    harmless identifiers; a value in the form of a known secret is removed there too.
    """
    return _sanitized(value, PlainPlaces.of(plain))


def _sanitized(value: Any, plain: PlainPlaces) -> Any:
    if isinstance(value, str):
        text = _USER_IN_TEXT.sub(r"\1[REDACTED_SECRET]", redact_text(value))
        return _OPTION_IN_TEXT.sub(_masked_option, text)
    if isinstance(value, dict):
        return {
            key: _shown_field(field_name(str(key)), item, value, plain.field(str(key)))
            for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        if _is_header_pair(value):
            return [value[0], "[REDACTED_SECRET]"]
        # An argument list names the secret in the entry before the value.
        named = [False, *(_names_secret(item) for item in value)]
        return [
            "[REDACTED_SECRET]"
            if after and isinstance(item, str) and not item.startswith("-")
            else _sanitized(item, plain.entry())
            for after, item in zip(named, value, strict=False)
        ]
    return value


def _shown_field(
    field: str, item: Any, record: dict[Any, Any], plain: PlainPlaces
) -> Any:
    """One field of a record without the secrets that its name tells of."""
    if field in plain.names or (plain.is_plain and isinstance(item, str | int)):
        return _sanitized(item, plain)
    if isinstance(item, list | tuple) and plain.entry().is_plain:
        return [
            each
            if each is None
            else _sanitized(each, plain)
            if isinstance(each, str)
            else HIDDEN_SECRET
            for each in item
        ]
    if holds_secret(field, item, record):
        return HIDDEN_SECRET
    if is_secret_list(field) and isinstance(item, dict | list | tuple):
        return masked_secrets(field, item, partial(_sanitized, plain=plain), plain)
    return _sanitized(item, plain)


def _is_header_pair(value: list[Any] | tuple[Any, ...]) -> bool:
    """Whether a list is the name and the value of one header with a credential."""
    if len(value) != 2 or not all(isinstance(each, str) and each for each in value):
        return False
    name = value[0].casefold()
    # Two field names in a list, ``["token", "name"]``, are no header.
    known = name in {"authorization", "cookie"} or re.fullmatch(r"\w+(?:-\w+)+", name)
    return bool(known) and is_secret_field(field_name(name))


def _names_secret(item: Any) -> bool:
    """Whether a command-line entry is an option whose value is a secret."""
    option = _OPTION.fullmatch(item) if isinstance(item, str) else None
    return option is not None and is_secret_field(field_name(option[1]))


def _masked_option(found: re.Match[str]) -> str:
    """One ``--option value`` of a command line without the value of a secret."""
    if not is_secret_field(field_name(found[2])):
        return found[0]
    return f"{found[1]}[REDACTED_SECRET]"
