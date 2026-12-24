"""A connector's own seed Turtle: ``<package>/seed/<part>/*.ttl`` (SCION-CONNECTOR-CONTROL-R999.2).

Instance data of a connector that is not rendered from a declaration (workflows, app
catalogs, reference lists) lives in plain Turtle under ``seed/<part>/`` and is served
as part of that seed part. A part must be deterministic, so a blank node refuses.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from rdflib import OWL, RDF, BNode, Graph, Literal, URIRef

from scion_sdk.manifest.seed_graph import (
    SEED_PARTS,
    SeedGraphDeclaration,
    SeedGraphError,
    SeedTriple,
)
from scion_sdk.ontology_namespaces import module_namespace

__all__ = ["ADMITTED_PART", "check_seed_predicates", "seed_file_triples"]

#: The annotation that admits one pack property in one seed part (MEDULLA-TYPED-PACKS-R821.2).
ADMITTED_PART = URIRef(f"{module_namespace('connector-seed')}admittedPart")
_PROPERTY_TYPES = frozenset(
    {RDF.Property, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty}
)


def seed_file_triples(package_root: Path, part: str) -> tuple[SeedTriple, ...]:
    """The sorted triples of ``<package_root>/seed/<part>/*.ttl``; none when absent.

    Raises:
        ValueError: ``part`` is not a seed part.
        SeedGraphError: ``seed_not_turtle`` for a file that does not parse and
            ``seed_blank_node`` for a blank node.
    """
    if part not in SEED_PARTS:
        raise ValueError(f"{part!r} is not a seed part")
    triples: set[SeedTriple] = set()
    for path in sorted((package_root / "seed" / part).glob("*.ttl")):
        graph = Graph()
        name = path.relative_to(package_root).as_posix()
        try:
            graph.parse(data=path.read_text(encoding="utf-8"), format="turtle")
        except Exception as exc:
            raise SeedGraphError("seed_not_turtle", name) from exc
        for subject, predicate, obj in graph:
            if isinstance(subject, BNode) or isinstance(obj, BNode):
                raise SeedGraphError("seed_blank_node", name)
            if not isinstance(subject, URIRef) or not isinstance(predicate, URIRef):
                raise SeedGraphError("seed_not_turtle", name)
            if isinstance(obj, Literal):
                triples.add(
                    SeedTriple(
                        str(subject),
                        str(predicate),
                        str(obj),
                        literal=True,
                        datatype=str(obj.datatype) if obj.datatype else None,
                        language=obj.language,
                        authored=True,
                    )
                )
            else:
                triples.add(
                    SeedTriple(str(subject), str(predicate), str(obj), authored=True)
                )
    return tuple(
        sorted(triples, key=lambda t: (t.subject, t.predicate, t.literal, t.object))
    )


@lru_cache(maxsize=64)
def _declared_properties(path: str, mtime_ns: int) -> dict[str, frozenset[str]]:
    """Each property one ontology file declares with the seed parts it admits."""
    graph = Graph()
    graph.parse(path, format="turtle")
    declared: dict[str, set[str]] = {}
    for kind in _PROPERTY_TYPES:
        for subject in graph.subjects(RDF.type, kind):
            if isinstance(subject, URIRef):
                declared.setdefault(str(subject), set())
    for subject, _, value in graph.triples((None, ADMITTED_PART, None)):
        if str(subject) in declared:
            declared[str(subject)].add(str(value))
    return {key: frozenset(parts) for key, parts in declared.items()}


def _package_properties(package_root: Path) -> dict[str, frozenset[str]]:
    declared: dict[str, set[str]] = {}
    for path in sorted((package_root / "ontology").glob("*.ttl")):
        stat = path.stat()
        for predicate, parts in _declared_properties(
            str(path), stat.st_mtime_ns
        ).items():
            declared.setdefault(predicate, set()).update(parts)
    return {key: frozenset(parts) for key, parts in declared.items()}


def check_seed_predicates(
    package_root: Path, declaration: SeedGraphDeclaration
) -> None:
    """Refuse a seed triple that uses a pack property outside the parts it admits.

    The mirror of the engine's ``SEED_BULK_DATA`` rule with its part-scoped admission
    (MEDULLA-TYPED-PACKS-R821.2): a property the package's own ontology declares is
    domain vocabulary, usable in a seed part only when annotated
    ``seed:admittedPart "<part>"``.

    Raises:
        SeedGraphError: ``seed_domain_predicate``.
    """
    declared = _package_properties(package_root)
    if not declared:
        return
    for part in SEED_PARTS:
        for triple in getattr(declaration, part):
            parts = declared.get(triple.predicate)
            if parts is not None and part not in parts:
                raise SeedGraphError("seed_domain_predicate")
