"""The engine's compiled core catalog, shipped as generated data.

The medulla engine refuses a connector pack whose ontology declares a class
with no ``rdfs:subClassOf`` path to a class the engine's compiled core catalog
declares (``ONTOLOGY_ORPHAN``). The catalog is compiled into the engine binary
from the medulla source tree; the published medulla wheel does not carry it.
Connector builders that pick ontology parents, and conformance checks that
verify a pack before its first push, need the declared class set of the exact
medulla release this SDK pins.

``core_catalog.json`` holds that set for the pinned release, generated from the
medulla source at the pinned tag by ``scripts/gen_core_catalog.py``. Never
hand-edit the JSON and never keep a second copy of the class list: regenerate
it when the medulla pin moves.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import TypedDict

__all__ = ["catalog_medulla_version", "classes_by_namespace", "declared_classes"]


class _Document(TypedDict):
    medulla_version: str
    source: str
    classes: list[str]


@cache
def _document() -> _Document:
    """The shipped catalog document, validated once per process."""
    path = resources.files("scion_sdk") / "ontology" / "core_catalog.json"
    try:
        raw: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"the core catalog document does not load: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(
            "the core catalog document is not an object; run scripts/gen_core_catalog.py"
        )
    version = raw.get("medulla_version")
    source = raw.get("source")
    classes = raw.get("classes")
    if not isinstance(version, str) or not isinstance(source, str):
        raise ValueError(
            "the core catalog document has no version or source; run scripts/gen_core_catalog.py"
        )
    if not isinstance(classes, list) or not all(
        isinstance(iri, str) for iri in classes
    ):
        raise ValueError(
            "the core catalog document holds classes that are not IRIs; regenerate it"
        )
    return {"medulla_version": version, "source": source, "classes": classes}


def catalog_medulla_version() -> str:
    """The medulla release the shipped catalog was generated from."""
    return _document()["medulla_version"]


def declared_classes() -> frozenset[str]:
    """Every class IRI the engine's compiled core catalog declares for that release."""
    return frozenset(_document()["classes"])


def _namespace(iri: str) -> str:
    """The namespace of one IRI: the part up to and including its last ``#`` or ``/``."""
    if "#" in iri:
        return iri.rsplit("#", 1)[0] + "#"
    return iri.rsplit("/", 1)[0] + "/"


def classes_by_namespace() -> dict[str, tuple[str, ...]]:
    """The declared classes grouped by namespace, each group sorted.

    A connector builder picks one core-namespace parent and one domain-module
    parent for each of its classes; the domain groups (``.../infrastructure#``,
    ``.../catalog#`` and friends) are the pool the domain parent comes from.
    """
    groups: dict[str, list[str]] = {}
    for iri in declared_classes():
        groups.setdefault(_namespace(iri), []).append(iri)
    return {
        namespace: tuple(sorted(members))
        for namespace, members in sorted(groups.items())
    }
