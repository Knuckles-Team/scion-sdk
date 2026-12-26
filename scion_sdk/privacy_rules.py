"""Redaction rules: identifier patterns, sensitive field names, deny terms."""

from __future__ import annotations

import json
import re
import socket
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Final

from scion_sdk.config import setting
from scion_sdk.credentials.resolution import resolve_secret_reference
from scion_sdk.upstream_wire import UPSTREAM_META_KEY

__all__ = [
    "PATTERNS",
    "RETURNS_SECRET_META_KEY",
    "SECRET_FIELDS_META_KEY",
    "STRUCTURAL_ID_FIELDS",
    "declared_secret_fields",
    "field_name",
    "field_redaction",
    "holds_secret",
    "infrastructure_value_field",
    "is_secret_field",
    "record_type",
    "runtime_deny_terms",
    "schema_properties",
    "usable_terms",
]

PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("tax_id", re.compile(r"\b\d{2}-\d{7}\b")),
    ("credit_card", re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    (
        "api_token",
        re.compile(
            r"(?i)\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,})\b"
        ),
    ),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}")),
    (
        "phone",
        re.compile(
            r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}(?!\w)"
        ),
    ),
    (
        "windows_user_path",
        re.compile(
            r"(?i)(?:[A-Z]:[\\/]|/mnt/[a-z]/)(?:Users|Documents and Settings)"
            r"[\\/][^\\/\s]+(?:[\\/][^\s]*)?"
        ),
    ),
    ("windows_absolute_path", re.compile(r"(?i)\b[A-Z]:[\\/][^\r\n\t]+")),
    ("posix_user_path", re.compile(r"(?<![\w.])/(?:home|Users)/[^/\s]+(?:/[^\s]*)?")),
    (
        "posix_local_path",
        re.compile(
            r"(?<![\w.])/(?:mnt|opt|private/tmp|root|srv|tmp|var/tmp|workspace|workspaces)"
            r"(?:/[^\s]*)?"
        ),
    ),
    ("file_uri", re.compile(r"(?i)\bfile://[^\s]+")),
    (
        "ipv4",
        re.compile(
            r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])"
        ),
    ),
    (
        "mac_address",
        re.compile(r"(?i)(?<![0-9a-f])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![0-9a-f])"),
    ),
    ("iban", re.compile(r"(?i)\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){11,30}\b")),
)

_SECRET_NAME = re.compile(
    r"(?:^|_)(?:token|secret|password|passwd|passphrase|api_key|apikey|private_key"
    r"|access_key|secret_key|client_secret|credentials|connection_string|dsn"
    r"|auth_header|authorization|cookie|session_key|secret_data)(?:_(?:value|plaintext|raw))?$"
)
# A cursor or coordination token, and a flag about a secret, hold no secret value.
_NOT_SECRET_NAME = re.compile(
    r"(?:^|_)(?:continuation|page|fencing|cancellation|next|sync|cursor)_token$"
    r"|^(?:has|is)_"
)


#: Names compared without their separators, also as an ending
#: (``discord_webhook_url``, ``wifi_psk``).
_SECRET_ENDING = re.compile(
    r"(?:webhook|webhookurl|streamkeys?|registrationkey|licen[sc]ekey|encryptionkey"
    r"|privatekey|psk|passphrase|totp|otpseed|recoverycodes?)$"
)
#: The fields that name what a sibling ``value`` holds.
_NAMING_FIELDS = frozenset({"field", "id", "key", "kind", "label", "name", "type"})


def is_secret_field(field: str) -> bool:
    """Whether a normalized field name ends in a credential word (R025.7.2)."""
    if _NOT_SECRET_NAME.search(field):
        return False
    return bool(
        _SECRET_NAME.search(field)
        or _SECRET_ENDING.search(field.replace("_", ""))
        # ``pass`` only as a whole word: not ``passed``, ``passes``, ``bypass``.
        or field.split("_")[-1] == "pass"
    )


def holds_secret(field: str, item: Any, record: Mapping[Any, Any]) -> bool:
    """Whether ``item`` under ``field`` of ``record`` is redacted by name.

    A ``value`` is secret when a sibling names a secret one. A flag, a number
    under a name that is not clearly a credential, and an object stay: the
    fields of an object are judged by their own names.
    """
    if field == "value" and any(
        isinstance(named, str) and is_secret_field(field_name(named))
        for key, named in record.items()
        if field_name(key) in _NAMING_FIELDS
    ):
        return populated(item)
    if not is_secret_field(field) or item in (None, ""):
        return False
    if _SECRET_NAME.search(field):
        return True
    if isinstance(item, list | tuple):
        webhooks = field.replace("_", "").endswith("webhook")
        return not (webhooks and any(isinstance(entry, dict) for entry in item))
    return isinstance(item, str)


_LOCATION_FIELDS = frozenset(
    [
        "base_url",
        "canonical_url",
        "dsn",
        "endpoint",
        "endpoint_url",
        "file_path",
        "home",
        "host",
        "hostname",
        "href",
        "html_url",
        "local_path",
        "path",
        "pdf_url",
        "root_path",
        "source_uri",
        "source_url",
        "uri",
        "url",
        "web_url",
        "weburl",
        "workspace_path",
    ]
)
_PERSON_FIELDS = frozenset(
    [
        "assignee",
        "author",
        "author_name",
        "birth_date",
        "created_by",
        "date_of_birth",
        "employee_id",
        "first_name",
        "full_name",
        "ip_address",
        "last_name",
        "owner",
        "owner_name",
        "person_name",
        "requester",
        "updated_by",
        "user_email",
        "user_name",
        "username",
    ]
)
_PERSON_CONTEXT = frozenset({"author", "employee", "owner", "person", "user"})
#: Opaque keys, edge endpoints and content digests: skipped by the free-text
#: pass (a hex digest can look like an IBAN), never rewritten.
STRUCTURAL_ID_FIELDS = frozenset(
    [
        "id",
        "node_id",
        "source",
        "target",
        "src",
        "dst",
        "parent",
        "agent_id",
        "run_id",
        "trace_id",
        "content_hash",
        "blob_digest",
        "digest",
    ]
)
_FIELD_REDACTIONS: tuple[tuple[frozenset[str], str, str], ...] = (
    (_LOCATION_FIELDS, "location_field", "[REDACTED_LOCATION]"),
)
_IGNORED_TERMS = frozenset(
    [
        "admin",
        "administrator",
        "cache",
        "config",
        "data",
        "home",
        "root",
        "runner",
        "system",
        "tmp",
        "user",
        "workspace",
    ]
)
_MIN_TERM = 3


def field_name(value: object) -> str:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(value).strip())
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def populated(item: object) -> bool:
    if item is None:
        return False
    if isinstance(item, str | dict | list | tuple | set | frozenset):
        return bool(item)
    return True


def _local_identity_terms() -> set[str]:
    candidates = {
        str(setting(name, "")).strip() for name in ("LOGNAME", "USER", "USERNAME")
    }
    candidates.add(Path.home().name.strip())
    candidates.add(socket.gethostname().strip())
    return candidates


def _policy_terms() -> list[str]:
    reference = str(setting("PERSISTENCE_PRIVACY_DENY_TERMS_REF", "")).strip()
    if not reference:
        return []
    raw = resolve_secret_reference(reference)
    try:
        value = json.loads(raw)
    except ValueError:
        value = raw.split(",")
    return (
        [term for term in value if isinstance(term, str)]
        if isinstance(value, list)
        else []
    )


def usable_terms(terms: Iterable[str]) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                term.strip()
                for term in terms
                if len(term.strip()) >= _MIN_TERM
                and term.strip().casefold() not in _IGNORED_TERMS
            }
        )
    )


@lru_cache(maxsize=1)
def runtime_deny_terms() -> tuple[str, ...]:
    """Local account/host names and the optional policy list, resolved once.

    Cached for the process: guards are built on async paths, where a secret
    lookup per call would block the event loop.
    """
    return usable_terms([*_local_identity_terms(), *_policy_terms()])


#: Record-type vocabulary: the words that name what a record IS, read from its
#: own class marker or the field that holds it. Person wins when one label names
#: both (``team_member``), because a person's data must stay redacted.
_PERSON_TYPES = frozenset(
    {
        "actor",
        "assignee",
        "author",
        "contact",
        "customer",
        "employee",
        "individual",
        "member",
        "owner",
        "patient",
        "person",
        "requester",
        "user",
    }
)
_ORGANIZATION_TYPES = frozenset(
    {
        "board",
        "channel",
        "company",
        "department",
        "group",
        "organisation",
        "organization",
        "org",
        "project",
        "team",
        "workspace",
    }
)
_INFRASTRUCTURE_TYPES = frozenset(
    {
        "cluster",
        "container",
        "deployment",
        "endpoint",
        "environment",
        "host",
        "ingress",
        "instance",
        "namespace",
        "network",
        "node",
        "pod",
        "registry",
        "repository",
        "server",
        "service",
        "stack",
        "swarm",
        "volume",
    }
)
#: Keys whose string value declares the class of the record that holds them.
_CLASS_MARKERS = (
    "type",
    "@type",
    "class",
    "kind",
    "record_type",
    "entity_type",
    "ontology_class",
)
#: Sibling fields that only a person record carries.
_PERSON_EVIDENCE = frozenset(
    {
        "birth_date",
        "date_of_birth",
        "email",
        "employee_id",
        "first_name",
        "full_name",
        "last_name",
        "person_name",
        "user_email",
        "user_name",
        "username",
    }
)


def _type_of(label: str) -> str | None:
    words = {word for word in field_name(label).split("_") if word}
    words |= {word.removesuffix("s") for word in words}
    for kind, vocabulary in (
        ("person", _PERSON_TYPES),
        ("organization", _ORGANIZATION_TYPES),
        ("infrastructure", _INFRASTRUCTURE_TYPES),
    ):
        if words & vocabulary:
            return kind
    return None


def record_type(
    context: tuple[str, ...],
    record: Mapping[str, Any] | None = None,
    declared: str | None = None,
) -> str:
    """Semantic type of the record that owns a field.

    One of ``person``, ``organization``, ``infrastructure``, ``other`` or
    ``unknown``. A ``declared`` ontology class (the class a connector maps the
    record to) decides first; a declared class outside the three vocabularies
    is ``other``. Otherwise read from the record's own class marker, from the nearest
    enclosing field that names a type, and from sibling fields only a person
    carries. Never from the name of the field being classified.
    """
    if declared:
        return _type_of(declared) or "other"
    if record is not None:
        for key, value in record.items():
            if field_name(key) in _CLASS_MARKERS and isinstance(value, str):
                found = _type_of(value)
                if found is not None:
                    return found
    for ancestor in reversed(context):
        found = _type_of(ancestor)
        if found is not None:
            return found
    if record is not None and any(
        field_name(key) in _PERSON_EVIDENCE for key in record
    ):
        return "person"
    return "unknown"


#: URL-valued location fields; a path on a local disk is never in this set.
_URL_FIELDS = frozenset(
    {
        "base_url",
        "endpoint",
        "endpoint_url",
        "host",
        "hostname",
        "uri",
        "url",
        "web_url",
        "weburl",
    }
)


def infrastructure_value_field(
    field: str,
    context: tuple[str, ...],
    record: Mapping[str, Any] | None = None,
    declared: str | None = None,
) -> bool:
    """Whether ``field`` holds the URL of an organizational or infrastructure thing.

    The owning record decides. Only when the record's type is unknown is a
    compound URL field typed by its subject word (``endpoint_url`` is the URL
    of an endpoint). Such a value is not personal data. Local paths are never
    URL fields here.
    """
    if field not in _URL_FIELDS:
        return False
    kind = record_type(context, record, declared)
    if kind == "unknown" and "_" in field:
        kind = _type_of(field.rsplit("_", 1)[0]) or kind
    elif kind == "unknown":
        kind = _type_of(field) or kind
    return kind in {"infrastructure", "organization"}


def field_redaction(
    field: str,
    item: Any,
    context: tuple[str, ...],
    record: Mapping[str, Any] | None = None,
    declared: str | None = None,
) -> tuple[str, str] | None:
    if not populated(item):
        return None
    if holds_secret(field, item, record or {}):
        return "secret_field", "[REDACTED_SECRET]"
    if infrastructure_value_field(field, context, record, declared):
        return None
    for fields, label, replacement in _FIELD_REDACTIONS:
        if field in fields:
            return label, replacement
    personal = (
        field in _PERSON_FIELDS
        or (field == "name" and any(part in _PERSON_CONTEXT for part in context))
        or (
            field == "display_name"
            and record_type(context, record, declared) == "person"
        )
    )
    return ("personal_field", "[REDACTED_PERSON]") if personal else None


def names_private_field(field: str, context: tuple[str, ...]) -> bool:
    """Whether a field is named as a secret or personal value, whatever it holds."""
    field, context = field_name(field), tuple(field_name(item) for item in context)
    if field in _PERSON_EVIDENCE:
        return True
    found = field_redaction(field, "value", context)
    return found is not None and found[0] in {"secret_field", "personal_field"}


RETURNS_SECRET_META_KEY: Final = "returnsSecret"
SECRET_FIELDS_META_KEY: Final = "secretFields"


def schema_properties(schema: Any) -> dict[str, Any]:
    """The ``properties`` of an object schema, or nothing."""
    props = schema.get("properties") if isinstance(schema, dict) else None
    return props if isinstance(props, dict) else {}


def declared_secret_fields(tool: Any) -> tuple[str, ...]:
    """The fields of a tool's answer it declares as newly minted secrets."""
    meta = getattr(tool, "meta", None) or {}
    if UPSTREAM_META_KEY in meta:
        return ()  # an upstream declares no field of its answer as readable
    declared = (
        list(meta.get(SECRET_FIELDS_META_KEY, ()))
        if meta.get(RETURNS_SECRET_META_KEY)
        else []
    )
    for name, prop in schema_properties(getattr(tool, "output_schema", None)).items():
        if (
            isinstance(prop, dict)
            and prop.get("x-secret-bearing")
            and name not in declared
        ):
            declared.append(name)
    return tuple(declared)
