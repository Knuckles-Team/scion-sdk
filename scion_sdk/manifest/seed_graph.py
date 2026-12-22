"""Seed graph of a connector: instance identity, object catalog and references.

SCION-CONNECTOR-CONTROL-R068 and R907. The seed holds no bulk data. It is
emitted as sorted Turtle with prefixes in three parts, each with a SHA-256 digest,
and each non-empty part is served as ``seed://<connector>/<part>.ttl``. The ``catalog``
part also carries the connector's instance data (SCION-CONNECTOR-CONTROL-R999).
A part over the per-body bounds is split into numbered sub-parts, bucketed by
subject IRI so an unchanged subject stays in its sub-part, and served as
``seed://<connector>/<part>/<n>.ttl`` (SCION-CONNECTOR-CONTROL-R999.7).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

__all__ = [
    "MAX_SEED_BYTES",
    "MAX_SEED_TRIPLES",
    "SEED_MAX_TOTAL_BYTES_ENV",
    "SEED_PARTS",
    "SeedGraphDeclaration",
    "SeedGraphError",
    "SeedTriple",
    "SeedTurtle",
    "emit_seed_turtle",
    "seed_max_total_bytes",
    "split_part",
]

MAX_SEED_TRIPLES = 50_000
MAX_SEED_BYTES = 8 * 1024 * 1024
SEED_PARTS = ("identity", "catalog", "references")
#: The knob bounding the bytes of every sub-part of every part together (R936.7).
SEED_MAX_TOTAL_BYTES_ENV = "SCION_SEED_MAX_TOTAL_BYTES"
_TOTAL_DEFAULT = 256 * 1024 * 1024
_TOTAL_RANGE = (8 * 1024 * 1024, 4 * 1024 * 1024 * 1024)
_MAX_BUCKETS = 1 << 16
_BULK_LITERAL_LIMIT = 1_024
#: A flat JSON array or object of scalars up to this length is a value, not a row.
_FLAT_JSON_LIMIT = 256
#: A namespace and a local name that needs no escape in Turtle.
_SPLIT_IRI = re.compile(
    r"(?P<namespace>[^<>\"{}|^`\\\s]*[#/:])(?P<local>\w[\w-]*)", re.ASCII
)
#: A namespace used less often costs more as a prefix line than it saves.
_PREFIX_MIN_USES = 3


class SeedGraphError(ValueError):
    """The seed is refused; ``code`` is closed."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class SeedTriple:
    """One triple; ``literal`` marks ``object`` as a literal, else an IRI.

    A literal may carry a ``datatype`` IRI or a ``language`` tag, not both.
    """

    subject: str
    predicate: str
    object: str
    literal: bool = False
    datatype: str | None = None
    language: str | None = None
    #: Authored in a connector's own ``seed/<part>/*.ttl``: a structured literal (an
    #: example argument value) is a value there, so only the length bound applies.
    authored: bool = False

    def __post_init__(self) -> None:
        if (self.datatype or self.language) and not self.literal:
            raise SeedGraphError("seed_annotation_on_iri")
        if self.datatype and self.language:
            raise SeedGraphError("seed_datatype_and_language")

    def object_text(self, prefixes: Mapping[str, str]) -> str:
        """The object as Turtle, an IRI of a known namespace with its prefix."""
        if not self.literal:
            return _iri(self.object, prefixes)
        text = self.object.replace("\\", "\\\\").replace('"', '\\"')
        text = text.replace("\n", "\\n").replace("\r", "\\r")
        if self.datatype:
            return f'"{text}"^^{_iri(self.datatype, prefixes)}'
        return f'"{text}"@{self.language}' if self.language else f'"{text}"'

    def iris(self) -> tuple[str, ...]:
        """The IRIs the triple names after its subject."""
        named = self.datatype if self.literal else self.object
        return (self.predicate, named) if named else (self.predicate,)


def _iri(value: str, prefixes: Mapping[str, str]) -> str:
    match = _SPLIT_IRI.fullmatch(value)
    prefix = prefixes.get(match["namespace"]) if match else None
    return f"{prefix}:{match['local']}" if match and prefix else f"<{value}>"


def _turtle(triples: Iterable[SeedTriple]) -> str:
    """One body: the prefixes it uses, then each subject once with its sorted facts.

    The prefixes follow from the body alone, so another body never changes this one.
    """
    subjects: dict[str, set[SeedTriple]] = defaultdict(set)
    for triple in triples:
        subjects[triple.subject].add(triple)
    if not subjects:
        return ""
    uses = Counter(
        match["namespace"]
        for subject, facts in subjects.items()
        for iri in (subject, *(iri for fact in facts for iri in fact.iris()))
        if (match := _SPLIT_IRI.fullmatch(iri))
    )
    known = sorted(name for name, count in uses.items() if count >= _PREFIX_MIN_USES)
    prefixes = {name: f"n{number}" for number, name in enumerate(known)}
    lines = [f"@prefix {prefix}: <{name}> ." for name, prefix in prefixes.items()]
    for subject in sorted(subjects):
        facts = sorted(
            {
                f"{_iri(fact.predicate, prefixes)} {fact.object_text(prefixes)}"
                for fact in subjects[subject]
            }
        )
        lines.append(f"{_iri(subject, prefixes)} " + " ;\n ".join(facts) + " .")
    return "".join(f"{line}\n" for line in lines)


@dataclass(frozen=True)
class SeedGraphDeclaration:
    instance_iri: str
    identity: tuple[SeedTriple, ...] = ()
    catalog: tuple[SeedTriple, ...] = ()
    references: tuple[SeedTriple, ...] = ()

    def __post_init__(self) -> None:
        if not self.instance_iri.strip():
            raise SeedGraphError("seed_instance_iri_blank")


@dataclass(frozen=True)
class SeedTurtle:
    """The emitted seed: whole parts, their sub-parts and the digests of both."""

    turtle: str
    parts: dict[str, str]
    digests: dict[str, str]
    digest: str
    sub_parts: dict[str, tuple[str, ...]]
    sub_digests: dict[str, tuple[str, ...]]


def _is_flat_json_value(text: str) -> bool:
    """A short JSON array or object whose members are all scalars."""
    if len(text) > _FLAT_JSON_LIMIT:
        return False
    try:
        value = json.loads(text)
    except ValueError:
        return False
    members = value if isinstance(value, list) else list(value.values())
    return not any(isinstance(member, list | dict) for member in members)


def _is_bulk(triple: SeedTriple) -> bool:
    if not triple.literal:
        return False
    text = triple.object.lstrip()
    if len(triple.object) > _BULK_LITERAL_LIMIT:
        return True
    if triple.authored:
        return False
    return text[:1] in ("[", "{") and not _is_flat_json_value(text)


def seed_max_total_bytes() -> int:
    """The total-bytes knob: ``SCION_SEED_MAX_TOTAL_BYTES``, default 256 MiB, 8 MiB to 4 GiB.

    Raises:
        SeedGraphError: ``seed_total_knob_invalid`` for a value that is not an integer in range.
    """
    raw = os.environ.get("SCION_SEED_MAX_TOTAL_BYTES", "")
    if not raw:
        return _TOTAL_DEFAULT
    try:
        value = int(raw)
    except ValueError:
        raise SeedGraphError("seed_total_knob_invalid") from None
    if not _TOTAL_RANGE[0] <= value <= _TOTAL_RANGE[1]:
        raise SeedGraphError("seed_total_knob_invalid")
    return value


def _bucket(subject: str, buckets: int) -> int:
    return (
        int.from_bytes(hashlib.sha256(subject.encode()).digest()[:8], "big") % buckets
    )


def split_part(triples: tuple[SeedTriple, ...] | list[SeedTriple]) -> tuple[str, ...]:
    """The bodies of one part: one, or numbered sub-parts bucketed by subject IRI.

    The bucket count is the smallest power of two for which every body is within
    ``MAX_SEED_BYTES`` and ``MAX_SEED_TRIPLES``. Doubling the count moves a subject from
    bucket ``b`` to ``b`` or ``b + n``, so an unchanged subject keeps its sub-part
    while the count is unchanged. A sub-part may hold no triple.

    Raises:
        SeedGraphError: ``seed_too_large`` when one subject alone exceeds the bounds.
    """
    distinct = set(triples)
    buckets = 1
    while buckets <= _MAX_BUCKETS:
        groups: list[list[SeedTriple]] = [[] for _ in range(buckets)]
        for triple in distinct:
            groups[_bucket(triple.subject, buckets)].append(triple)
        if all(len(group) <= MAX_SEED_TRIPLES for group in groups):
            bodies = tuple(_turtle(group) for group in groups)
            if all(len(body.encode()) <= MAX_SEED_BYTES for body in bodies):
                return bodies
        buckets *= 2
    raise SeedGraphError("seed_too_large")


def emit_seed_turtle(declaration: SeedGraphDeclaration) -> SeedTurtle:
    """Sorted Turtle in three parts with a digest each, deterministic; a large part is split."""
    parts: dict[str, str] = {}
    sub_parts: dict[str, tuple[str, ...]] = {}
    for name in SEED_PARTS:
        triples = getattr(declaration, name)
        if any(_is_bulk(t) for t in triples):
            raise SeedGraphError("seed_bulk_data")
        bodies = split_part(triples)
        sub_parts[name] = bodies
        parts[name] = "".join(bodies) if len(bodies) > 1 else bodies[0]
    turtle = "".join(parts[name] for name in SEED_PARTS)
    if len(turtle.encode()) > seed_max_total_bytes():
        raise SeedGraphError("seed_too_large")
    digests = {
        name: hashlib.sha256(text.encode()).hexdigest() for name, text in parts.items()
    }
    sub_digests = {
        name: tuple(hashlib.sha256(body.encode()).hexdigest() for body in bodies)
        for name, bodies in sub_parts.items()
    }
    return SeedTurtle(
        turtle,
        parts,
        digests,
        hashlib.sha256(turtle.encode()).hexdigest(),
        sub_parts,
        sub_digests,
    )
