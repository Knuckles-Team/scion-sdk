"""The composed size of a pack's schema members, measured as the engine measures it.

SCION-CONNECTOR-CONTROL-R999.4. The engine bounds the composed N-Triples projection of
the ``ontology`` members and, apart, of the ``shapes`` members at 2 MiB
(``MEDULLA-TYPED-PACKS-R061``). Each member is parsed on its own, its blank nodes are
scoped by the SHA-256 of its URI (``s<hex>_<label>``), and the statements of all
members are deduplicated and sorted, one ``<triple> .`` line each. This module builds
that text with pyoxigraph, the parser and N-Triples writer family the engine uses, so
the byte count equals the engine's.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable

import pyoxigraph

__all__ = ["MAX_SCHEMA_DOCUMENT_BYTES", "composed_schema_bytes", "oversized_member"]

MAX_SCHEMA_DOCUMENT_BYTES = 2 << 20


def _scoped[Term](term: Term, scope: str) -> Term | pyoxigraph.BlankNode:
    if isinstance(term, pyoxigraph.BlankNode):
        return pyoxigraph.BlankNode(f"s{scope}_{term.value}")
    return term


def _member_lines(uri: str, text: str) -> set[str]:
    scope = hashlib.sha256(uri.encode()).hexdigest()
    lines: set[str] = set()
    for quad in pyoxigraph.parse(text, format=pyoxigraph.RdfFormat.TURTLE):
        triple = pyoxigraph.Triple(
            _scoped(quad.subject, scope), quad.predicate, _scoped(quad.object, scope)
        )
        lines.add(f"{triple} .")
    return lines


def composed_schema_bytes(members: Iterable[tuple[str, str]]) -> int:
    """The byte length of the composed projection of ``(uri, turtle)`` members."""
    lines: set[str] = set()
    for uri, text in members:
        lines |= _member_lines(uri, text)
    return sum(len(line.encode()) + 1 for line in lines)


def oversized_member(members: Iterable[tuple[str, str]]) -> str | None:
    """The URI of the first member whose own body exceeds the bound, in URI order."""
    for uri, text in sorted(members, key=lambda m: m[0].encode()):
        if len(text.encode()) > MAX_SCHEMA_DOCUMENT_BYTES:
            return uri
    return None
