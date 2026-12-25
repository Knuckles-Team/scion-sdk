"""Addresses of a pack that hold a credential or a path of the host.

An address is shown, logged and stored. The report of a fault names the scheme, the host
and the names of the parameters, and never a value (SCION-CONNECTOR-CONTROL-R074.10).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import parse_qsl, urlsplit

__all__ = ["address_faults", "shown_address"]

#: The parameter names that carry a credential.
_CREDENTIAL = re.compile(
    r"(?:^|[_.-])(?:auth|authorization|credentials?|key|pass|passwd|password|pwd|secret"
    r"|session|sid|sig|signature|token|jwt)$|(?:api|access|private|shared)[_-]?key"
    r"|token$|secret$|password$",
    re.IGNORECASE,
)
#: A template keeps the place of a value and not the value.
_PLACE = re.compile(r"\{[^{}]*\}")


def shown_address(address: str) -> str:
    """``address`` without user information, path and values, fit for a report."""
    try:
        parts = urlsplit(address)
        host = parts.hostname or ""
        names = sorted({name for name, _ in parse_qsl(parts.query, True)})
    except ValueError:
        return "an address that cannot be read"
    query = "?" + ", ".join(names) if names else ""
    return f"{parts.scheme}://{host}{query}"


def _fault(address: str) -> str:
    try:
        parts = urlsplit(address)
        _ = parts.port, parts.hostname
    except ValueError:
        return "cannot be read"
    if "@" in parts.netloc:
        return "holds user information"
    if parts.scheme.lower() == "file" or address.startswith(("/", "~", "\\\\")):
        return "names a file of the host"
    for name, value in parse_qsl(f"{parts.query}&{parts.fragment}", True):
        if _CREDENTIAL.search(name) and value and not _PLACE.fullmatch(value):
            return "holds a credential in a parameter"
    return "" if parts.scheme else "has no scheme"


def address_faults(addresses: Iterable[str]) -> list[str]:
    """Each unsafe address, shown without what makes it unsafe, with its fault."""
    return [
        f"{shown_address(address)} {fault}"
        for address in addresses
        if (fault := _fault(address))
    ]
