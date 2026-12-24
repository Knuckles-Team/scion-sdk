"""Addresses that the ontology of the engine has retired, and what replaced each one.

The engine reads a pack with such an address as if it held the current one. It refuses a
retired namespace for which it knows no replacement. A pack that is built now carries
current addresses only (SCION-CONNECTOR-CONTROL-R939.1). The lists come from the source of
the pinned engine release, as part of the core catalog.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from functools import cache
from typing import NamedTuple

from scion_sdk.ontology.core_catalog import RetiredAddresses, retired_addresses
from scion_sdk.ports.sink import CapturedConnectorPack

__all__ = ["RetiredUse", "current_address", "retired_in_pack"]

_ADDRESS = re.compile(r"https?://[^\s<>\"'\\,;)}\]`]+")
_NAME_CHARACTER = re.compile(r"[A-Za-z0-9_\-#/]")


class RetiredUse(NamedTuple):
    """One retired address in one entry; ``current`` is empty when nothing replaced it."""

    entry: str
    address: str
    current: str

    def __str__(self) -> str:
        now = f"is now {self.current}" if self.current else "has no current name"
        return f"{self.address} in {self.entry} {now}"


@cache
def _terms() -> dict[str, str]:
    return dict(retired_addresses().terms)


def _moved(address: str, retired: RetiredAddresses) -> str | None:
    """The address under the namespace that replaced its own; the first entry wins."""
    for old, new in retired.namespaces:
        rest = address.removeprefix(old)
        if rest == address:
            continue
        if old.endswith(("#", "/")) or not _NAME_CHARACTER.match(rest):
            return new + rest
    return None


def current_address(address: str) -> str | None:
    """What replaced ``address``: ``None`` when it is current, empty when nothing did."""
    retired = retired_addresses()
    moved = _moved(address, retired)
    if moved is None and any(host in address for host in retired.hosts):
        return ""
    return _terms().get(moved or address, moved)


def _named_in(body: str, turtle: bool) -> Iterable[str]:
    """The addresses of a body. Turtle can name one by a prefix, so it is parsed."""
    if not turtle:
        return _ADDRESS.findall(body)
    from rdflib import Graph, URIRef

    graph = Graph().parse(data=body, format="turtle")
    terms = {str(t) for triple in graph for t in triple if isinstance(t, URIRef)}
    return terms | {str(namespace) for _, namespace in graph.namespaces()}


def retired_in_pack(pack: CapturedConnectorPack) -> Iterator[RetiredUse]:
    """Every retired address that the entries of a pack name, in the order of the pack."""
    archive = pack.archive
    for entry in (archive.server, *archive.entries):
        where = entry.body
        data = archive.data[where.offset : where.offset + where.length]
        body, turtle = (
            data.decode("utf-8", "replace"),
            entry.media_type == "text/turtle",
        )
        for address in sorted(set(_named_in(body, turtle))):
            current = current_address(address)
            if current is not None:
                yield RetiredUse(str(entry.uri), address, current)
