"""The link edges a package states in its source, checked without importing it.

A release reads a wheel and runs nothing from it, so it sees only what the source
states as a literal: the ``edges`` of each ``source_meta`` call and the class of
each record type in ``SCHEMA_MAPPINGS``. An edge that is computed is left to the
connector's own test run, which builds the server
(SCION-CONNECTOR-CONTROL-R999.16).
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from scion_sdk.links.pack_vocabulary import LinkVocabularyConflict, links_turtle

__all__ = ["stated_edge_faults"]


def _literal(node: ast.expr | None) -> Any:
    """The value of a literal, or ``None`` for anything that has to run."""
    try:
        return ast.literal_eval(node) if node is not None else None
    except (ValueError, TypeError):
        return None


def _edges(tree: ast.Module) -> Iterator[tuple[str, str]]:
    """``(record type, relationship)`` of each link edge a ``source_meta`` call states."""
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name = getattr(call.func, "id", getattr(call.func, "attr", None))
        if name != "source_meta":
            continue
        stated = {each.arg: each.value for each in call.keywords}
        record_type = _literal(stated.get("record_type"))
        edges = stated.get("edges")
        if not isinstance(record_type, str) or not isinstance(
            edges, ast.List | ast.Tuple
        ):
            continue
        for edge in map(_literal, edges.elts):
            if isinstance(edge, dict) and edge.get("contract") and edge.get("role"):
                yield record_type, str(edge.get("relationship"))


def _classes(tree: ast.Module) -> dict[str, str]:
    """The local name of the class that ``SCHEMA_MAPPINGS`` states for a record type."""
    found: dict[str, str] = {}
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if isinstance(node, ast.AnnAssign):
            targets = [node.target]
        if not any(getattr(each, "id", "") == "SCHEMA_MAPPINGS" for each in targets):
            continue
        mappings = _literal(getattr(node, "value", None))
        for record_type, mapping in (mappings or {}).items():
            stated = (
                mapping.get("ontology_class") if isinstance(mapping, dict) else None
            )
            if stated:
                found[record_type] = stated.rsplit("#", 1)[-1].rsplit("/", 1)[-1]
    return found


def _parsed(sources: Mapping[str, str]) -> Iterator[ast.Module]:
    """The files that are Python; a template in the package need not be."""
    for path, text in sources.items():
        try:
            yield ast.parse(text, filename=path)
        except (SyntaxError, ValueError):
            continue


def stated_edge_faults(
    package: str, sources: Mapping[str, str], ontologies: Iterable[str]
) -> list[str]:
    """Each stated link edge that the ontology of the package cannot take.

    ``sources`` holds the Python text of the package by path. A record type with no
    stated class is left out, because the SDK derives a class for it.
    """
    trees = list(_parsed(sources))
    classes = {k: v for tree in trees for k, v in _classes(tree).items()}
    edges = sorted({edge for tree in trees for edge in _edges(tree)})
    texts = tuple(ontologies)
    faults = []
    for record_type, relationship in edges:
        if record_type not in classes:
            continue
        try:
            links_turtle(package, [(record_type, relationship)], texts, classes)
        except LinkVocabularyConflict as conflict:
            faults.append(f"LINK_VOCABULARY_CONFLICT: {conflict}")
    return faults
