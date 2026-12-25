"""The ontology texts a connector serves, without what the engine refuses in them.

One bad statement costs a connector its whole pack. Four of them stand in released
connectors, and none of them is lost when it goes (SCION-CONNECTOR-CONTROL-R999.15):

- ``STAMPED_PROPERTY``: the identity and state of a pack member, which only the
  engine writes (``cp:componentId`` and its neighbours);
- ``APPROVAL_CLAIM``: ``vg:approved`` with any value but the plain word ``false``.
  Only an operator approves. The engine refuses the statement in a pack, and a mapping
  without it is not approved;
- ``OWN_LINK_KEY``: a ``LinkKey`` class of the connector's own. The core class takes
  its place, or two connectors could never meet at one key;
- ``OWN_LINK_KEY_SHAPE``: a shape that targets such a class. With the core class in its
  place the rule of one connector would judge the keys of all;
- ``CONTRADICTORY_PARENTS``: a parent that excludes another parent of the class.

Each one is named in the log of the server, and the connector check and the release
refuse it, so the text of the next release is right. A text without a fault is served
byte for byte, and the rest of a text with one keeps its bytes.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from scion_sdk.ontology.contradictions import (
    SUB_CLASS_OF,
    contradictory_individuals,
    contradictory_parents,
    parents_to_drop,
    says_little,
)
from scion_sdk.ontology.turtle_triples import (
    Statement,
    Term,
    TurtleSyntaxError,
    Verb,
    count_triples,
    read_statements,
)
from scion_sdk.ontology_namespaces import CORE_NAMESPACE, module_namespace

__all__ = [
    "faults_to_choose",
    "ontology_faults",
    "own_classes",
    "read_ontology_files",
    "served_ontologies",
]

_logger = logging.getLogger(__name__)

_PACK = module_namespace("connector-pack")
#: What the engine writes on each member of a pack, copied from the engine's rule.
_STAMPED = frozenset(
    f"{_PACK}{name}"
    for name in ("componentId", "entryRevision", "packDigest", "lifecycle")
)
_APPROVED = f"{module_namespace('virtual-graph')}approved"
_LINK_KEY = f"{CORE_NAMESPACE}LinkKey"
_OWL_CLASS = "http://www.w3.org/2002/07/owl#Class"
_SHAPES = "shapes/"
_TARGET = "http://www.w3.org/ns/shacl#targetClass"

Edit = tuple[int, int, str]


@dataclass
class _Repair:
    """What has to go from the texts of one connector, and what was found."""

    own_keys: frozenset[str]
    parents: frozenset[tuple[str, str]]
    #: The shapes that go, each by its IRI.
    shapes: frozenset[str]
    faults: list[str] = field(default_factory=list)

    def drops(self, subject: str | None, verb: Verb, term: Term) -> bool:
        """Whether one statement goes; a fault that is no parent is noted here."""
        predicate = verb.predicate.iri or ""
        if subject in self.own_keys:
            return True
        if predicate in _STAMPED:
            name = predicate.removeprefix(_PACK)
            self.faults.append(
                f"STAMPED_PROPERTY: {subject or 'a blank node'} states cp:{name}, "
                "which only the engine writes"
            )
            return True
        if predicate == _APPROVED and not term.is_false:
            self.faults.append(
                f"APPROVAL_CLAIM: {subject or 'a blank node'} states vg:approved, "
                "which only an operator decides"
            )
            return True
        return predicate == SUB_CLASS_OF and (subject, term.iri) in self.parents

    def verbs(self, subject: str | None, verbs: Sequence[Verb]) -> list[Edit] | None:
        """The edits of one list of predicates, or ``None`` when nothing of it stays."""
        edits: list[Edit] = []
        empty: set[int] = set()
        for number, verb in enumerate(verbs):
            gone = {
                place
                for place, term in enumerate(verb.objects)
                if self.drops(subject, verb, term)
            }
            if len(gone) == len(verb.objects):
                empty.add(number)
                continue
            edits += _without([(t.start, t.end) for t in verb.objects], gone)
            edits += self.term(verb.predicate)
            for place, term in enumerate(verb.objects):
                if place not in gone:
                    edits += self.term(term)
        if len(empty) == len(verbs):
            return None
        spans = [(v.predicate.start, v.objects[-1].end) for v in verbs]
        return edits + _without(spans, empty)

    def term(self, term: Term) -> list[Edit]:
        """The edits inside one term that stays."""
        if term.iri in self.own_keys:
            return [(term.start, term.end, f"<{_LINK_KEY}>")]
        if term.members is not None:
            return [edit for member in term.members for edit in self.term(member)]
        if term.inner:
            edits = self.verbs(None, term.inner)
            return [(term.start, term.end, "[]")] if edits is None else edits
        return []

    def text(self, text: str) -> str:
        """``text`` without what goes."""
        edits: list[Edit] = []
        for statement in read_statements(text):
            subject = statement.subject
            if subject.iri in self.own_keys | self.shapes or _targets(
                statement, self.own_keys
            ):
                edits.append((statement.start, statement.end, ""))
                continue
            if not statement.verbs:
                alone = self.verbs(None, subject.inner)
                whole = (statement.start, statement.end, "")
                edits += [whole] if alone is None else alone
                continue
            edits += self.term(subject)
            found = self.verbs(subject.iri, statement.verbs)
            if found is not None:
                edits += found
            elif subject.inner:
                edits.append((subject.end, statement.verbs[-1].objects[-1].end, ""))
            else:
                edits.append((statement.start, statement.end, ""))
        for start, end, new in sorted(edits, reverse=True):
            text = f"{text[:start]}{new}{text[end:]}"
        return text


def _without(spans: Sequence[tuple[int, int]], gone: set[int]) -> list[Edit]:
    """Cut the places of ``gone`` out of a list, each with one separator."""
    edits: list[Edit] = []
    place = 0
    while place < len(spans):
        if place not in gone:
            place += 1
            continue
        last = place
        while last + 1 in gone:
            last += 1
        if last + 1 < len(spans):
            edits.append((spans[place][0], spans[last + 1][0], ""))
        else:
            edits.append((spans[place - 1][1], spans[last][1], ""))
        place = last + 1
    return edits


def _own_keys(texts: Sequence[str]) -> frozenset[str]:
    return frozenset(
        subject
        for text in texts
        for statement in read_statements(text)
        if (subject := statement.subject.iri)
        and subject != _LINK_KEY
        and subject.endswith(("#LinkKey", "/LinkKey"))
        and any(t.iri == _OWL_CLASS for v in statement.verbs for t in v.objects)
    )


def _targets(statement: Statement, keys: frozenset[str]) -> bool:
    """Whether a shape in ``statement`` targets one of the classes ``keys``."""

    def in_verbs(verbs: Sequence[Verb]) -> bool:
        return any(
            (verb.predicate.iri == _TARGET and term.iri in keys) or in_term(term)
            for verb in verbs
            for term in verb.objects
        )

    def in_term(term: Term) -> bool:
        return in_verbs(term.inner) or any(map(in_term, term.members or ()))

    return in_verbs(statement.verbs) or in_term(statement.subject)


def _key_shapes(texts: Sequence[str], keys: frozenset[str]) -> list[str | None]:
    """The shapes that target a class of ``keys``; ``None`` for one without an IRI."""
    if not keys:
        return []
    found = [
        statement.subject.iri
        for text in texts
        for statement in read_statements(text)
        if _targets(statement, keys)
    ]
    return list(dict.fromkeys(found))


@lru_cache(maxsize=32)
def _served(
    files: tuple[tuple[str, str], ...],
) -> tuple[tuple[tuple[str, str], ...], tuple[str, ...]]:
    """The files that are Turtle, repaired, and every fault that was found."""
    unread = [(name, error) for name, text in files if (error := _unread(text))]
    broken = {name for name, _ in unread}
    files = tuple(each for each in files if each[0] not in broken)
    ontologies = [text for name, text in files if not name.startswith(_SHAPES)]
    keys = _own_keys(ontologies)
    dropped = parents_to_drop(ontologies)
    shapes = _key_shapes([text for _, text in files], keys)
    repair = _Repair(
        keys,
        frozenset((d.cls, d.parent) for d in dropped),
        frozenset(filter(None, shapes)),
    )
    served = tuple((name, repair.text(text)) for name, text in files)
    faults = [f"NOT_TURTLE: {name}: {error}" for name, error in unread]
    faults += [
        f"OWN_LINK_KEY: {key} is a key class of the connector; {_LINK_KEY} takes its place"
        for key in sorted(keys)
    ]
    faults += [
        f"OWN_LINK_KEY_SHAPE: {shape or 'a blank node'} targets a key class of the "
        "connector and is not served"
        for shape in shapes
    ]
    faults += [
        f"CONTRADICTORY_PARENTS: {drop.cls}: the parent {drop.parent} excludes "
        f"{', '.join(drop.kept)} and is not served"
        for drop in dropped
    ]
    return served, tuple(faults + repair.faults)


def served_ontologies(connector: str, files: Mapping[str, str]) -> dict[str, str]:
    """The texts to serve for the ontology files of one connector.

    ``files`` holds the text of each file by its path under ``ontology/``. The files
    are read together, because the parents of one class can stand in several. One that
    is no Turtle is named and served as it is.
    """
    served, faults = _served(tuple(files.items()))
    _name_once(connector, faults)
    return dict(files) | dict(served)


@lru_cache(maxsize=32)
def _name_once(connector: str, faults: tuple[str, ...]) -> None:
    for fault in faults:
        _logger.warning("%s: %s", connector, fault)


def read_ontology_files(directory: Path) -> dict[str, str]:
    """The text of ``*.ttl`` and ``shapes/*.ttl`` under ``directory``, by path.

    A byte that is no UTF-8 stays as a surrogate, which no reader of Turtle takes: the
    file is a finding of the check and stops no server.
    """
    return {
        path.relative_to(directory).as_posix(): path.read_text(
            encoding="utf-8", errors="surrogateescape"
        )
        for folder in (directory, directory / "shapes")
        for path in sorted(folder.glob("*.ttl"))
    }


def ontology_faults(files: Mapping[str, str]) -> list[str]:
    """Every fault a connector has to repair in its ontology before a release.

    The ones a server leaves out are named with those that it cannot repair: a class
    that still contradicts itself and an individual of two disjoint classes
    (``CONTRADICTORY_INDIVIDUAL``). A file that is no Turtle is served as it is, so
    it is a fault too (``NOT_TURTLE``), and the other files are judged without it.
    """
    served, faults = _served(tuple(files.items()))
    ontologies = [text for name, text in served if not name.startswith(_SHAPES)]
    left = [
        f"CONTRADICTORY_PARENTS: {each}" for each in contradictory_parents(ontologies)
    ]
    left += [
        f"CONTRADICTORY_INDIVIDUAL: {each}"
        for each in contradictory_individuals(ontologies)
    ]
    return [*faults, *left]


def faults_to_choose(files: Mapping[str, str]) -> list[str]:
    """The faults that the served text settles by a guess.

    To drop an upper class or the general concept beside a core class loses nothing.
    Any other parent says something, and an approval is an operator's act.
    """
    served, faults = _served(tuple(files.items()))
    readable = [files[name] for name, _ in served if not name.startswith(_SHAPES)]
    guessed = [
        f"{drop.cls}: {drop.parent}"
        for drop in parents_to_drop(readable)
        if not says_little(drop.parent)
    ]
    return guessed + [each for each in faults if each.startswith("APPROVAL_CLAIM")]


def own_classes(files: Mapping[str, str]) -> frozenset[str]:
    """The classes that the readable ontology files declare."""
    return frozenset(
        statement.subject.iri
        for text in files.values()
        if not _unread(text)
        for statement in read_statements(text)
        if statement.subject.iri
        and any(t.iri == _OWL_CLASS for v in statement.verbs for t in v.objects)
    )


def _unread(text: str) -> str:
    """Why ``text`` is no Turtle, or nothing."""
    try:
        count_triples(text)
    except TurtleSyntaxError as error:
        return str(error)
    return ""
