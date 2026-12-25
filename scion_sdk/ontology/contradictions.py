"""Classes and individuals that no model can hold, found without an engine.

The engine refuses a whole pack whose ontology holds a class with parents that
exclude each other (SCION-CONNECTOR-CONTROL-R993), and it leaves out the projection
of an ontology whose individuals contradict their classes
(SCION-CONNECTOR-CONTROL-R999.16). The rules follow the parents of a class through
the connector's ontologies into the core catalog.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from scion_sdk.ontology.core_catalog import declared_properties, disjoint_classes
from scion_sdk.ontology.turtle_triples import Statement, Term, read_statements
from scion_sdk.ontology_namespaces import CORE_NAMESPACE, module_namespace

__all__ = [
    "DroppedParent",
    "contradictory_individuals",
    "contradictory_parents",
    "parents_to_drop",
    "says_little",
]

_OWL = "http://www.w3.org/2002/07/owl#"
_RDFS = "http://www.w3.org/2000/01/rdf-schema#"
_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
SUB_CLASS_OF = f"{_RDFS}subClassOf"
_EQUIVALENT = f"{_OWL}equivalentClass"
_PERSON = f"{CORE_NAMESPACE}Person"
_CONCEPT = f"{CORE_NAMESPACE}Concept"
#: What says who may see a record or whose data it is: the classes of classification,
#: marking, consent, personal data and secrets in the engine's core ontologies.
_RESTRICTING = frozenset(
    f"{module_namespace(module)}{name}"
    for module, names in {
        "core": (
            "ClassifiedDocument",
            "ConsentRecord",
            "Credential",
            "DataClassification",
            "Marking",
            "Person",
            "PrivacyAssessment",
            "ProcessingActivity",
            "SecretAccessEvent",
        ),
        "catalog": (
            "ConfidentialityClassification",
            "CriticalityClassification",
            "PersonAsset",
        ),
        "connector-pack": ("IngestAccessPolicy", "PrivacyClass"),
        "data-platform": ("NamedAccessPolicy", "SecretEngine", "SecretPath"),
    }.items()
    for name in names
)
_UPPER = "http://purl.obolibrary.org/obo/"


@dataclass(frozen=True)
class DroppedParent:
    """One parent that is taken from a class, and the parents that stay."""

    cls: str
    parent: str
    kept: tuple[str, ...]


def _stated(statements: Iterable[Statement]) -> Iterator[tuple[str, str, Term]]:
    """Every triple with a named subject, in the order of the text."""
    for statement in statements:
        subject = statement.subject.iri
        for verb in statement.verbs:
            if subject and verb.predicate.iri:
                for term in verb.objects:
                    yield subject, verb.predicate.iri, term


class _Classes:
    """The parents of each class, in the order the texts name them."""

    def __init__(self, triples: Sequence[tuple[str, str, Term]]) -> None:
        self.core = disjoint_classes()
        self._index = {iri: number for number, iri in enumerate(self.core.members)}
        self.parents: dict[str, list[str]] = {}
        #: The parents a text states with ``rdfs:subClassOf`` and nothing else does.
        self.plain: set[tuple[str, str]] = set()
        fixed: set[tuple[str, str]] = set()
        for child, predicate, term in triples:
            if predicate not in {SUB_CLASS_OF, _EQUIVALENT}:
                continue
            if term.iri is None:
                for verb in term.inner:
                    if verb.predicate.iri == f"{_OWL}intersectionOf":
                        for member in verb.objects[0].members or ():
                            self._add(child, member.iri, fixed)
            elif predicate == SUB_CLASS_OF:
                self._add(child, term.iri, self.plain)
            else:
                self._add(child, term.iri, fixed)
                self._add(term.iri, child, fixed)
        self.plain -= fixed

    def _add(self, child: str, parent: str | None, kind: set[tuple[str, str]]) -> None:
        if parent is None:
            return
        known = self.parents.setdefault(child, [])
        if parent not in known:
            known.append(parent)
        kind.add((child, parent))

    def above(self, start: str) -> set[str]:
        """``start`` and every class over it that a text names."""
        seen, queue = {start}, [start]
        while queue:
            new = set(self.parents.get(queue.pop(), ())) - seen
            seen |= new
            queue.extend(new)
        return seen

    def reached(self, start: str) -> set[int]:
        """The disjoint core classes that ``start`` is under."""
        found: set[int] = set()
        for iri in self.above(start):
            found.update(self.core.under.get(iri, ()))
            if iri in self._index:
                found.add(self._index[iri])
        return found

    def restricts(self, parent: str) -> bool:
        """Whether ``parent`` says who may see a record or that it is a person."""
        names = self.above(parent)
        # The catalog names the classes under a person only by this disjoint class.
        person = self._index.get(_PERSON)
        return bool(names & _RESTRICTING) or person in self.reached(parent)

    def clash(self, hits: Iterable[int]) -> tuple[int, int] | None:
        """Two of ``hits`` that exclude each other."""
        held = set(hits)
        for group in self.core.groups:
            both = [member for member in group if member in held]
            if len(both) > 1:
                return both[0], both[1]
        return None

    def contradictions(self) -> dict[str, str]:
        """The finding of each class that is under two disjoint classes."""
        findings = {}
        for cls, direct in sorted(self.parents.items()):
            via: dict[int, str] = {}
            for parent in sorted(direct):
                for member in self.reached(parent):
                    via.setdefault(member, parent)
            pair = self.clash(via)
            if pair is not None:
                first, second = pair
                findings[cls] = (
                    f"{cls}: parents {via[first]} and {via[second]} are under the "
                    f"disjoint classes {self.core.members[first]} and "
                    f"{self.core.members[second]}"
                )
        return findings


def _classes(ontologies: Iterable[str]) -> _Classes:
    return _Classes([t for text in ontologies for t in _stated(read_statements(text))])


def contradictory_parents(ontologies: Iterable[str]) -> list[str]:
    """One finding for each class of ``ontologies`` with two disjoint ancestors.

    A finding names the class, the two parents of it that lead there and the
    disjoint classes they reach.
    """
    return list(_classes(ontologies).contradictions().values())


def _generality(parent: str) -> int:
    """How little a parent says, from a kind of one domain to the general concept."""
    if parent == _CONCEPT:
        return 3
    if parent.startswith(_UPPER):
        return 2
    return int(parent.startswith(CORE_NAMESPACE))


def says_little(parent: str) -> bool:
    """Whether a parent is an upper class or the general concept."""
    return _generality(parent) > 1


def _keep_compatible(classes: _Classes, cls: str) -> list[DroppedParent]:
    direct = classes.parents[cls]
    # A parent that restricts who may see a record is never dropped.
    loose = {
        parent
        for parent in direct
        if (cls, parent) in classes.plain and not classes.restricts(parent)
    }
    # A stable sort: parents that say the same amount stay in the order of the text.
    order = sorted(direct, key=lambda p: (p in loose, _generality(p)))
    kept: list[str] = []
    gone: list[str] = []
    held: set[int] = set()
    for parent in order:
        hits = classes.reached(parent)
        if parent in loose and classes.clash(held | hits):
            gone.append(parent)
        else:
            kept.append(parent)
            held |= hits
    classes.parents[cls] = [parent for parent in direct if parent not in gone]
    return [DroppedParent(cls, parent, tuple(kept)) for parent in gone]


def parents_to_drop(ontologies: Iterable[str]) -> list[DroppedParent]:
    """The parents without which no class of ``ontologies`` contradicts itself.

    Of the parents of one class the one stays that says the most: a kind of a domain
    before a kind of the core, then an upper class, and the general concept last. Of
    two that say the same amount the first one in the text stays. A parent of a
    classification, a marking or personal data goes before all of them and is never
    dropped: two of them that exclude each other stay a contradiction. A class is
    repaired after the classes over it, so a fault is taken out where it stands and
    not in each class below. A contradiction that ``owl:equivalentClass`` or an
    intersection states stays as it is.
    """
    classes = _classes(ontologies)
    dropped: list[DroppedParent] = []
    while bad := set(classes.contradictions()):
        first = [c for c in sorted(bad) if not bad & (classes.above(c) - {c})]
        found = [drop for cls in first for drop in _keep_compatible(classes, cls)]
        if not found:
            break
        dropped += found
    return dropped


def contradictory_individuals(ontologies: Iterable[str]) -> list[str]:
    """One finding for each named individual that is of two disjoint classes.

    An individual is of the classes it is typed with, of the domain of each
    property it has and of the range of each property that points to it. Only a
    contradiction between two of them is named here; a class that contradicts
    itself is a finding of :func:`contradictory_parents`.
    """
    triples = [t for text in ontologies for t in _stated(read_statements(text))]
    classes = _Classes(triples)
    ends: dict[str, dict[str, set[str]]] = {
        each.iri: {"domain": set(each.domain), "range": set(each.range)}
        for each in declared_properties()
    }
    wider: dict[str, set[str]] = {}
    vocabulary = {s for s, p, _ in triples if p in {SUB_CLASS_OF, _EQUIVALENT}}
    for subject, predicate, term in triples:
        if term.iri is None:
            continue
        if predicate in {f"{_RDFS}domain", f"{_RDFS}range"}:
            sides = ends.setdefault(subject, {"domain": set(), "range": set()})
            sides[predicate.removeprefix(_RDFS)].add(term.iri)
            vocabulary.add(subject)
        elif predicate == f"{_RDFS}subPropertyOf":
            wider.setdefault(subject, set()).add(term.iri)
            vocabulary.add(subject)
        elif (
            predicate == _TYPE
            and term.iri.startswith((_OWL, _RDFS))
            and term.iri != f"{_OWL}NamedIndividual"
        ):
            vocabulary.add(subject)

    def side(prop: str, name: str) -> set[str]:
        seen, queue = {prop}, [prop]
        while queue:
            new = wider.get(queue.pop(), set()) - seen
            seen |= new
            queue.extend(new)
        return {iri for each in seen for iri in ends.get(each, {}).get(name, ())}

    kinds: dict[str, dict[str, str]] = {}
    for subject, predicate, term in triples:
        if subject in vocabulary:
            continue
        if predicate == _TYPE:
            if term.iri:
                kinds.setdefault(subject, {}).setdefault(term.iri, "its type")
            continue
        for cls in sorted(side(predicate, "domain")):
            kinds.setdefault(subject, {}).setdefault(cls, f"the domain of {predicate}")
        if term.iri and term.iri not in vocabulary:
            for cls in sorted(side(predicate, "range")):
                kinds.setdefault(term.iri, {}).setdefault(
                    cls, f"the range of {predicate}"
                )
    findings = []
    for individual, held in sorted(kinds.items()):
        via: dict[int, str] = {}
        for cls in held:
            hits = classes.reached(cls)
            if not classes.clash(hits):
                for member in hits:
                    via.setdefault(member, cls)
        pair = classes.clash(via)
        if pair is not None:
            one, other = via[pair[0]], via[pair[1]]
            findings.append(
                f"{individual}: {one} ({held[one]}) and {other} ({held[other]}) "
                "are disjoint"
            )
    return findings
