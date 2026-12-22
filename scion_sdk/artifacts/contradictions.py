"""Classes whose parents exclude each other, found without an engine.

The engine refuses a whole pack whose ontology holds such a class
(SCION-CONNECTOR-CONTROL-R993). The rule follows the parents of a class through
the connector's ontologies into the core catalog. It is applied where a
connector is checked and released, never where a released one starts.
"""

from __future__ import annotations

from collections.abc import Iterable

from rdflib import OWL, RDFS, Graph, URIRef
from rdflib.collection import Collection

from scion_sdk.ontology.core_catalog import disjoint_classes

__all__ = ["contradictory_parents"]


def _direct_parents(graph: Graph) -> dict[str, set[str]]:
    parents: dict[str, set[str]] = {}
    for predicate in (RDFS.subClassOf, OWL.equivalentClass):
        for child, parent in graph.subject_objects(predicate):
            if not isinstance(child, URIRef):
                continue
            if isinstance(parent, URIRef):
                parents.setdefault(str(child), set()).add(str(parent))
                if predicate == OWL.equivalentClass:
                    parents.setdefault(str(parent), set()).add(str(child))
                continue
            members = graph.value(parent, OWL.intersectionOf)
            if members is not None:
                parents.setdefault(str(child), set()).update(
                    str(m) for m in Collection(graph, members) if isinstance(m, URIRef)
                )
    return parents


def contradictory_parents(ontologies: Iterable[str]) -> list[str]:
    """One finding for each class of ``ontologies`` with two disjoint ancestors.

    A finding names the class, the two parents of it that lead there and the
    disjoint classes they reach.
    """
    graph = Graph()
    for text in ontologies:
        graph.parse(data=text, format="turtle")
    core = disjoint_classes()
    index = {iri: number for number, iri in enumerate(core.members)}
    parents = _direct_parents(graph)

    def reached(start: str) -> set[int]:
        found: set[int] = set()
        seen, queue = {start}, [start]
        while queue:
            iri = queue.pop()
            found.update(core.under.get(iri, ()))
            if iri in index:
                found.add(index[iri])
            new = parents.get(iri, set()) - seen
            seen |= new
            queue.extend(sorted(new))
        return found

    findings = []
    for cls, direct in sorted(parents.items()):
        via: dict[int, str] = {}
        for parent in sorted(direct):
            for member in reached(parent):
                via.setdefault(member, parent)
        for group in core.groups:
            hit = [member for member in group if member in via]
            if len(hit) > 1:
                first, second = hit[:2]
                findings.append(
                    f"{cls}: parents {via[first]} and {via[second]} are under the "
                    f"disjoint classes {core.members[first]} and {core.members[second]}"
                )
                break
    return findings
