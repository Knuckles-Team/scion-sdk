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
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import TypedDict

__all__ = [
    "CoreProperty",
    "RetiredAddresses",
    "catalog_medulla_version",
    "catalog_source_commit",
    "classes_by_namespace",
    "declared_classes",
    "declared_properties",
    "disjoint_classes",
    "resolve_property",
    "retired_addresses",
    "reviewed_core_classes",
]


@dataclass(frozen=True)
class CoreProperty:
    """One object property the engine's core ontologies declare."""

    iri: str
    domain: tuple[str, ...]
    range: tuple[str, ...]

    @property
    def name(self) -> str:
        """The local name: the part of the IRI after its last ``#`` or ``/``."""
        return self.iri.rsplit("#", 1)[-1].rsplit("/", 1)[-1]


@dataclass(frozen=True)
class DisjointSets:
    """Which core classes exclude each other, and which class is under which."""

    members: tuple[str, ...]
    groups: tuple[tuple[int, ...], ...]
    under: dict[str, tuple[int, ...]]


@dataclass(frozen=True)
class RetiredAddresses:
    """Retired terms and namespaces, each with what replaced it, and the retired hosts."""

    terms: tuple[tuple[str, str], ...]
    namespaces: tuple[tuple[str, str], ...]
    hosts: tuple[str, ...]


class _Document(TypedDict):
    medulla_version: str
    source: str
    source_commit: str | None
    classes: list[str]
    properties: list[CoreProperty]
    disjoint: DisjointSets
    retired: RetiredAddresses


def _disjoint_sets(raw: object) -> DisjointSets:
    try:
        if not isinstance(raw, dict):
            raise TypeError("disjoint is not an object")
        return DisjointSets(
            members=tuple(str(item) for item in raw["members"]),
            groups=tuple(tuple(int(i) for i in group) for group in raw["groups"]),
            under={
                str(iri): tuple(int(i) for i in found)
                for iri, found in raw["under"].items()
            },
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "the core catalog document has no disjoint classes; run scripts/gen_core_catalog.py"
        ) from exc


def _retired(raw: object) -> RetiredAddresses:
    try:
        if not isinstance(raw, dict):
            raise TypeError("retired is not an object")
        return RetiredAddresses(
            terms=tuple((str(old), str(new)) for old, new in raw["terms"]),
            namespaces=tuple((str(old), str(new)) for old, new in raw["namespaces"]),
            hosts=tuple(str(host) for host in raw["hosts"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(
            "the core catalog document has no retired addresses; run scripts/gen_core_catalog.py"
        ) from exc


def retired_addresses() -> RetiredAddresses:
    """The addresses that the pinned engine release retired, and what replaced them."""
    return _document()["retired"]


def disjoint_classes() -> DisjointSets:
    """The disjoint classes of the engine's core ontologies."""
    return _document()["disjoint"]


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
    return {
        "medulla_version": version,
        "source": source,
        "source_commit": _commit(raw.get("source_commit")),
        "classes": classes,
        "properties": _properties(raw.get("properties")),
        "disjoint": _disjoint_sets(raw.get("disjoint")),
        "retired": _retired(raw.get("retired")),
    }


def _commit(raw: object) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or len(raw) != 40 or set(raw) - set("0123456789abcdef"):
        raise ValueError(
            "the core catalog document holds a source commit that is not a full hash; regenerate it"
        )
    return raw


def _properties(raw: object) -> list[CoreProperty]:
    """The validated property list; a malformed entry refuses the whole document."""
    problem = "the core catalog document holds malformed properties; regenerate it"
    if not isinstance(raw, list):
        raise ValueError(problem)
    out: list[CoreProperty] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError(problem)
        iri = entry.get("iri")
        domain = _iri_list(entry.get("domain"), problem)
        range_ = _iri_list(entry.get("range"), problem)
        if not isinstance(iri, str) or not iri:
            raise ValueError(problem)
        out.append(CoreProperty(iri, domain, range_))
    return out


def _iri_list(raw: object, problem: str) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ValueError(problem)
    return tuple(str(item) for item in raw)


def catalog_source_commit() -> str | None:
    """The medulla commit the shipped catalog was read from, when it records one."""
    return _document()["source_commit"]


def catalog_medulla_version() -> str:
    """The medulla release the shipped catalog was generated from."""
    return _document()["medulla_version"]


def declared_classes() -> frozenset[str]:
    """Every class IRI the engine's compiled core catalog declares for that release."""
    return frozenset(_document()["classes"])


def declared_properties() -> tuple[CoreProperty, ...]:
    """Every object property of the pinned release, with its domain and range."""
    return tuple(_document()["properties"])


@cache
def _by_name() -> dict[str, tuple[CoreProperty, ...]]:
    groups: dict[str, list[CoreProperty]] = {}
    for prop in _document()["properties"]:
        groups.setdefault(prop.name, []).append(prop)
    return {name: tuple(group) for name, group in groups.items()}


def resolve_property(name: str) -> tuple[CoreProperty, ...]:
    """The declared properties whose local name (or full IRI) is ``name``.

    An empty tuple means the pinned release does not declare it.
    """
    if "#" in name or "/" in name:
        return tuple(p for p in _document()["properties"] if p.iri == name)
    return _by_name().get(name, ())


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


@cache
def _reviewed_names() -> dict[str, dict[str, list[str]]]:
    file = resources.files("scion_sdk") / "ontology" / "reviewed_core_names.json"
    names: dict[str, dict[str, list[str]]] = json.loads(
        file.read_text(encoding="utf-8")
    )
    return names


def reviewed_core_classes(connector: str, location: str) -> dict[str, str]:
    """The core classes that this data location may name without their address, by name.

    A person has read each entry against the meaning in the core. The same name is right
    in one place and wrong in the next: a ``Person`` is an author in one connector and a
    user account in another. So an entry counts for its connector and location only
    (SCION-CONNECTOR-CONTROL-R916.11).
    """
    names = set(_reviewed_names().get(connector, {}).get(location, ()))
    if not names:
        return {}
    return {
        name: iri
        for iri in declared_classes()
        if (name := iri.rsplit("#", 1)[-1].rsplit("/", 1)[-1]) in names
    }
