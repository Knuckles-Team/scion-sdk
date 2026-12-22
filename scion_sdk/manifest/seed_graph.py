"""Seed graph of a connector: instance identity, object catalog and references.

SCION-CONNECTOR-CONTROL-R068 and R907. The seed holds no bulk data. It is
emitted as sorted Turtle in three parts, each with a SHA-256 digest, and each
non-empty part is served as ``seed://<connector>/<part>.ttl``. The ``catalog``
part also carries the connector's instance data (SCION-CONNECTOR-CONTROL-R999).
A part over the per-body bounds is split into numbered sub-parts, bucketed by
subject IRI so an unchanged subject stays in its sub-part, and served as
``seed://<connector>/<part>/<n>.ttl`` (SCION-CONNECTOR-CONTROL-R999.7).
"""

from __future__ import annotations

import hashlib
import json
import os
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

    def line(self) -> str:
        if self.literal:
            text = self.object.replace("\\", "\\\\").replace('"', '\\"')
            text = text.replace("\n", "\\n").replace("\r", "\\r")
            obj = f'"{text}"'
            if self.datatype:
                obj += f"^^<{self.datatype}>"
            elif self.language:
                obj += f"@{self.language}"
        else:
            obj = f"<{self.object}>"
        return f"<{self.subject}> <{self.predicate}> {obj} ."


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
    lines = sorted({t.line(): t.subject for t in triples}.items())
    buckets = 1
    while buckets <= _MAX_BUCKETS:
        bodies: list[list[str]] = [[] for _ in range(buckets)]
        for line, subject in lines:
            bodies[_bucket(subject, buckets)].append(line)
        if all(
            len(body) <= MAX_SEED_TRIPLES
            and sum(len(line.encode()) + 1 for line in body) <= MAX_SEED_BYTES
            for body in bodies
        ):
            return tuple("".join(f"{line}\n" for line in body) for body in bodies)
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
