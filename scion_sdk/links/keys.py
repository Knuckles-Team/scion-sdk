"""Link-key normalizers (SCION-SOURCE-INGEST-R926.1).

Both sides of a cross-connector join compute the same key string from their
own fields. A normalizer is a pure function from one raw value to the full key
(``<key kind>:<value>``); it raises ``ValueError`` when the value cannot be a
key. :func:`make_normalizer` builds one from a cleaning step and a pattern, so a
contract entry states its rule in one line and no entry hand-rolls validation.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from collections.abc import Callable
from urllib.parse import parse_qsl, urlencode, urlsplit

from scion_sdk.config import csv_values, setting
from scion_sdk.privacy_reference import persistence_reference

__all__ = [
    "MAX_KEY_LENGTH",
    "KeyNormalizer",
    "lower_trimmed",
    "make_normalizer",
    "upper_trimmed",
]

#: The longest key a contract may mint; bounds the work and the node id.
MAX_KEY_LENGTH = 512

KeyNormalizer = Callable[[str], str]


def lower_trimmed(raw: str) -> str:
    """The value with surrounding whitespace removed, lower-cased."""
    return raw.strip().lower()


def upper_trimmed(raw: str) -> str:
    """The value with surrounding whitespace removed, upper-cased."""
    return raw.strip().upper()


def make_normalizer(
    key_kind: str, clean: Callable[[str], str], pattern: str
) -> KeyNormalizer:
    """A normalizer minting ``<key_kind>:<clean(raw)>``.

    ``pattern`` must match the whole cleaned value, or the value is not a key.
    The pattern is compiled once, here, so the hot path pays one match per call.
    """
    compiled = re.compile(pattern)

    def normalize(raw: str) -> str:
        value = clean(raw)
        if len(value) > MAX_KEY_LENGTH or compiled.fullmatch(value) is None:
            raise ValueError(f"not a valid {key_kind} key")
        return f"{key_kind}:{value}"

    return normalize


# --- Key functions of the shipped contracts (SCION-SOURCE-INGEST-R926.5 to .20) ---
#
# Each is a pure function from one raw value to the full key ``<kind>:<value>``
# and raises ``ValueError`` when the value cannot be a key. A contract that keys
# more than one kind of thing accepts an explicit ``<kind>:`` prefix on the raw
# value; a raw value with no prefix takes the contract's documented default.

_INCIDENT_NUMBER = re.compile(r"(?<![A-Z0-9])(INC|CHG|SIR)([0-9]{4,10})(?![0-9])")
_NAMESPACED_INCIDENT = re.compile(
    r"([a-z][a-z0-9_-]{0,31}):([A-Za-z0-9][A-Za-z0-9._-]{0,127})"
)
_HOST_LABEL = r"[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?"
_HOSTNAME = re.compile(rf"(?:\*\.)?{_HOST_LABEL}(?:\.{_HOST_LABEL})*")
_HARDWARE_ID = re.compile(r"[0-9a-f]{8,32}")
_MAC_SEPARATORS = re.compile(r"[:.\-\s]")
_URL_AUTHORITY = re.compile(r"^(?:[^/@]*@)?([^/:?#]+|\[[^\]]+\])")
# A leading ``scheme:`` that is not the start of ``host:port``.
_URL_SCHEME = re.compile(r"^([a-z][a-z0-9+.-]*):(?!\d+(?:[/?#]|$))")
#: Schemes that name a local socket, a file or a resource, never a network host.
_NON_NETWORK_SCHEMES = frozenset(
    {
        "unix",
        "file",
        "npipe",
        "pipe",
        "fd",
        "http+unix",
        "unix+http",
        "mailto",
        "urn",
        "data",
    }
)
#: Names every machine gives itself: a key from one would join unrelated systems.
_SELF_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "broadcasthost",
    }
)
#: Values that stand for "no value" in a source and must never become a key.
_PLACEHOLDERS = frozenset(
    {"unknown", "none", "null", "nil", "na", "n-a", "n/a", "undefined", "tbd", "unset"}
)
_PLACEHOLDER_MAILBOXES = frozenset(
    {
        "noreply",
        "no-reply",
        "donotreply",
        "do-not-reply",
        "nobody",
        "unknown",
        "none",
        "null",
    }
)
#: SHA-256 of zero bytes: every empty file shares it.
_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
_SHARED_REPOSITORY_SCHEMES = frozenset(
    {"http", "https", "ssh", "git", "git+ssh", "ssh+git"}
)
_SHA256 = re.compile(r"[0-9a-f]{64}")
_TRACKING = re.compile(
    r"^(utm_[a-z]+|fbclid|gclid|msclkid|mc_cid|mc_eid|ref_src|igshid)$"
)


def _split_kind(raw: str, kinds: tuple[str, ...], default: str) -> tuple[str, str]:
    """``(kind, value)``: an explicit ``<kind>:`` prefix on ``raw`` wins, else ``default``."""
    text = raw.strip()
    head, sep, rest = text.partition(":")
    if sep and head.lower() in kinds:
        return head.lower(), rest.strip()
    return default, text


def _is_self_host(host: str) -> bool:
    """Whether ``host`` is a loopback or unspecified name or address."""
    if host in _SELF_HOSTS or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def _host_of(raw: str) -> str:
    """The lower-case network host of a host name, ``host:port`` or URL; no trailing dot.

    A URL with no network host (a local socket, a file, a named pipe, an empty
    authority) and a name every machine gives itself (``localhost``, a loopback
    address) have no host: they raise rather than key.
    """
    text = raw.strip().lower()
    scheme = _URL_SCHEME.match(text)
    if scheme is not None:
        rest = text[scheme.end() :]
        if scheme.group(1) in _NON_NETWORK_SCHEMES or not rest.startswith("//"):
            raise ValueError("no network host")
        text = rest[2:]
    match = _URL_AUTHORITY.match(text)
    if match is None:
        raise ValueError("no host")
    host = match.group(1).rstrip(".")
    if not _HOSTNAME.fullmatch(host):
        raise ValueError("not a host name")
    if _is_self_host(host):
        raise ValueError("a loopback or unspecified host names no real host")
    return host


def _label(raw: str, what: str) -> str:
    """A hyphen-joined lower-case label of at most 63 characters; a placeholder is no label."""
    label = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    if not label or len(label) > 63 or label in _PLACEHOLDERS:
        raise ValueError(f"not {what}")
    return label


def _blank_hardware(compact: str) -> bool:
    """Whether a hardware address is all zeros or all ones, the placeholder every driver reports."""
    return len(set(compact)) == 1 and compact[0] in "0f"


def incident_key(raw: str) -> str:
    """The key of an incident or change.

    A shared number (``INC``, ``CHG`` or ``SIR`` and its digits, in a record
    field or free text) is the cross-system identifier:
    ``incident:INC0012345`` or ``change:CHG0030001``. Any other id is only
    meaningful inside the system that issued it, so it is namespaced by that
    system and given as ``<system>:<id>`` (an edge's ``key_namespace`` supplies
    the system): ``incident:<system>:<id>``. A bare id with no system refuses.
    """
    match = _INCIDENT_NUMBER.search(raw.upper())
    if match is not None:
        prefix, digits = match.groups()
        return f"{'change' if prefix == 'CHG' else 'incident'}:{prefix}{digits}"
    named = _NAMESPACED_INCIDENT.fullmatch(raw.strip())
    if named is None or named.group(1) in ("incident", "change"):
        raise ValueError("no incident or change number, and no <system>:<id> form")
    system, identifier = named.groups()
    if identifier.lower() in _PLACEHOLDERS or not identifier.strip("0"):
        raise ValueError("not an incident id")
    return f"incident:{system}:{identifier}"


def service_key(raw: str) -> str:
    """``service:<label>``; any run of characters outside letters and digits becomes one hyphen."""
    kind, value = _split_kind(raw, ("service", "customer"), "service")
    if kind == "customer":
        return customer_key(value)
    return f"service:{_label(value, 'a service name')}"


def customer_key(raw: str) -> str:
    """``customer:<domain>``: the lower-case primary web domain, without scheme, port, path or ``www.``."""
    host = _host_of(raw.removeprefix("customer:"))
    host = host.removeprefix("www.")
    if "." not in host:
        raise ValueError("not a web domain")
    return f"customer:{host}"


def commitment_key(raw: str) -> str:
    """A service key, or a ``customer:`` key when ``raw`` is prefixed ``customer:`` or is a web domain."""
    text = raw.strip()
    if text.lower().startswith("customer:"):
        return customer_key(text)
    if re.fullmatch(
        r"(?:[a-z][a-z0-9+.-]*://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::[0-9]+)?(?:/.*)?",
        text.lower(),
    ):
        return customer_key(text)
    return service_key(text)


def host_key(raw: str) -> str:
    """``host:<fqdn>`` from a host name or URL, or ``device:<hardware address>`` for a hardware address."""
    kind, value = _split_kind(raw, ("host", "device"), "")
    compact = _MAC_SEPARATORS.sub("", value.lower())
    if kind == "device" or (
        kind == ""
        and len(compact) in (12, 16)
        and _HARDWARE_ID.fullmatch(compact)
        and re.fullmatch(r"[0-9a-f:.\-]+", value.lower())
    ):
        if not _HARDWARE_ID.fullmatch(compact) or _blank_hardware(compact):
            raise ValueError("not a hardware address")
        return f"device:{compact}"
    return f"host:{_host_of(value)}"


def hostname_key(raw: str) -> str:
    """``hostname:<fqdn>`` from a name or URL; a wildcard label is kept literally."""
    return f"hostname:{_host_of(raw.removeprefix('hostname:'))}"


def table_key(raw: str) -> str:
    """``table:<database>.<schema>.<table>`` (lower-case); ``topic:<name>`` or ``collection:<store>.<name>`` when prefixed."""
    kind, value = _split_kind(raw, ("table", "topic", "collection"), "table")
    if kind == "topic":
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,249}", value):
            raise ValueError("not a topic name")
        return f"topic:{value}"
    parts = value.lower().split(".")
    wanted = 2 if kind == "collection" else 3
    if len(parts) != wanted or not all(re.fullmatch(r"[a-z0-9_$-]+", p) for p in parts):
        raise ValueError(f"not a {kind} name")
    return f"{kind}:{'.'.join(parts)}"


def process_key(raw: str) -> str:
    """``process:<definition key>`` (lower-case), or ``app:<service name>`` when prefixed ``app:``."""
    kind, value = _split_kind(raw, ("process", "app"), "process")
    if kind == "app":
        return f"app:{_label(value, 'an application name')}"
    definition = value.lower()
    if definition in _PLACEHOLDERS or not re.fullmatch(
        r"[a-z0-9][a-z0-9._:-]{0,127}", definition
    ):
        raise ValueError("not a process definition key")
    return f"process:{definition}"


def control_key(raw: str) -> str:
    """``control:<framework>:<reference>`` from ``<framework>:<reference>``; whitespace removed from the reference."""
    framework, sep, reference = raw.strip().partition(":")
    framework = framework.strip().lower()
    reference = re.sub(r"\s+", "", reference)
    if (
        not sep
        or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", framework)
        or not reference
    ):
        raise ValueError("not a <framework>:<reference> control")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._()/-]{0,127}", reference):
        raise ValueError("not a control reference")
    return f"control:{framework}:{reference}"


def forge_hosts() -> frozenset[str]:
    """The code-forge host names this tenant configures: ``LINK_FORGE_HOSTS``, comma-separated."""
    return frozenset(
        h.lower().rstrip(".") for h in csv_values(setting("LINK_FORGE_HOSTS", ""))
    )


def repository_key(raw: str) -> str:
    """``repository:<host>/<owner>/<name>`` from the clone or web URL of a repository.

    Accepts an https, http, ssh or git URL or an scp-style address whose host is
    one of the configured code forges (``LINK_FORGE_HOSTS``) and whose path is
    exactly ``<owner>/<name>`` (a trailing ``.git`` or slash is dropped). A URL
    of any other host, a page of a forge that is not a repository (``/login``,
    ``/<owner>/<name>/issues``) and an unconfigured tenant all refuse: a secret
    store's login URI for an ordinary website is not a repository.
    """
    text = raw.strip()
    scp = re.fullmatch(r"(?:[^@/\s]+@)?([^:/\s]+):(?!//)/?(.+)", text)
    if "://" in text:
        parts = urlsplit(text)
        if parts.scheme.lower() not in _SHARED_REPOSITORY_SCHEMES:
            raise ValueError("not a repository URL scheme")
        host, path = (parts.hostname or ""), parts.path
    elif scp is not None:
        host, path = scp.group(1), scp.group(2)
    else:
        raise ValueError("not a clone URL")
    host = host.lower().rstrip(".")
    if host not in forge_hosts():
        raise ValueError("not a configured code forge host")
    segments = [
        s for s in path.lower().removesuffix("/").removesuffix(".git").split("/") if s
    ]
    if len(segments) != 2:
        raise ValueError("not an <owner>/<name> repository path")
    owner, name = segments
    if not re.fullmatch(r"[a-z0-9._-]+", owner) or not re.fullmatch(
        r"[a-z0-9._-]+", name
    ):
        raise ValueError("not a repository path")
    return f"repository:{host}/{owner}/{name}"


def media_key(raw: str) -> str:
    """``media:<sha256>``: a content SHA-256 as given, or the SHA-256 of ``kind|title|year``."""
    text = raw.strip()
    if _SHA256.fullmatch(text.lower()):
        digest = text.lower()
        if digest == _EMPTY_SHA256 or not digest.strip("0"):
            raise ValueError("the digest of no content names no media item")
        return f"media:{digest}"
    pieces = text.split("|")
    if len(pieces) != 3:
        raise ValueError("neither a SHA-256 nor kind|title|year")
    kind, title, year = (p.strip() for p in pieces)
    folded = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", title.lower())).strip()
    if not kind or not folded or not re.fullmatch(r"[0-9]{4}", year):
        raise ValueError("kind|title|year needs a kind, a title and a four-digit year")
    digest = hashlib.sha256(f"{kind.lower()}|{folded}|{year}".encode()).hexdigest()
    return f"media:{digest}"


def device_key(raw: str) -> str:
    """``device:<id>``: the lower-case serial number or hardware address, separators removed."""
    value = re.sub(r"[:.\-\s]", "", raw.strip().lower().removeprefix("device:"))
    if (
        not re.fullmatch(r"[a-z0-9]{6,64}", value)
        or value in _PLACEHOLDERS
        or _blank_hardware(value)
    ):
        raise ValueError("not a hardware identifier")
    return f"device:{value}"


def url_key(raw: str) -> str:
    """``url:<sha256>`` of the canonical URL: lower-case scheme and host, default port, fragment, tracking parameters and trailing slash removed."""
    text = raw.strip()
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("not an http(s) URL")
    default = 443 if parts.scheme == "https" else 80
    port = "" if parts.port in (None, default) else f":{parts.port}"
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not _TRACKING.match(k.lower())
        ]
    )
    path = parts.path.rstrip("/")
    canonical = f"{parts.scheme}://{parts.hostname.lower().rstrip('.')}{port}{path}" + (
        f"?{query}" if query else ""
    )
    return f"url:{hashlib.sha256(canonical.encode()).hexdigest()}"


def app_key(raw: str) -> str:
    """``app:<client id>`` lower-case, as the identity provider issues it."""
    value = raw.strip().lower().removeprefix("app:")
    if value in _PLACEHOLDERS or not re.fullmatch(
        r"[a-z0-9][a-z0-9._:@-]{0,127}", value
    ):
        raise ValueError("not an application id")
    return f"app:{value}"


def nutrient_key(raw: str) -> str:
    """``nutrient:<name>``: lower-case, spaces and underscores as hyphens (``vitamin-d``)."""
    value = re.sub(r"[\s_]+", "-", raw.strip().lower().removeprefix("nutrient:")).strip(
        "-"
    )
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", value):
        raise ValueError("not a nutrient name")
    return f"nutrient:{value}"


def person_key(raw: str) -> str:
    """``person:<digest>``: the keyed digest of the lower-cased, trimmed email address (a ``mailto:`` scheme is dropped, never keyed).

    The digest is the HMAC-SHA-256 of ``persistence_reference`` under the tenant's
    pseudonymization key (``PERSISTENCE_IDENTITY_HMAC_KEY_REF``). With no key
    configured the address would be only SHA-256 hashed and so guessable, so this
    refuses rather than mint a key. The result is a function of the address and
    that key, the same on every connector of the tenant.

    An already-keyed value ``person:<64 lowercase hex>`` passes through unchanged,
    exact shape only (SCION-SOURCE-INGEST-R926.13.1), so a zero-PII projection
    that computed the key with this function can emit the alias without the raw
    address; any other value behind the ``person:`` prefix refuses.
    """
    text = raw.strip()
    if text.startswith("person:"):
        if _SHA256.fullmatch(text.removeprefix("person:")) is None:
            raise ValueError("not an already-keyed person value")
        return text
    address = text.lower().removeprefix("mailto:")
    address = address.partition("?")[0]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
        raise ValueError("not an email address")
    if address.partition("@")[0] in _PLACEHOLDER_MAILBOXES:
        raise ValueError("a placeholder mailbox names no person")
    if not str(setting("PERSISTENCE_IDENTITY_HMAC_KEY_REF", "")).strip():
        raise ValueError("no tenant pseudonymization key is configured")
    reference = persistence_reference("person", address, namespace="link-key")
    return f"person:{reference.rsplit('_', 1)[-1]}"
