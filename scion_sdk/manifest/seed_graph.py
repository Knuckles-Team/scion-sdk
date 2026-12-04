"""Seed graph of a connector: instance identity, object catalog and references.

SCION-CONNECTOR-CONTROL-R068 and R907. The seed holds no bulk data. It is
emitted as sorted Turtle in three parts, each with a SHA-256 digest, and each
non-empty part is served as ``seed://<connector>/<part>.ttl``. The ``catalog``
part also carries the connector's instance data (SCION-CONNECTOR-CONTROL-R936).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

__all__ = [
    "MAX_SEED_BYTES",
    "MAX_SEED_TRIPLES",
    "SEED_PARTS",
    "SeedGraphDeclaration",
    "SeedGraphError",
    "SeedTriple",
    "SeedTurtle",
    "emit_seed_turtle",
]

MAX_SEED_TRIPLES = 50_000
MAX_SEED_BYTES = 8 * 1024 * 1024
SEED_PARTS = ("identity", "catalog", "references")
_BULK_LITERAL_LIMIT = 1_024
#: A flat JSON array or object of scalars up to this length is a value, not a row.
_FLAT_JSON_LIMIT = 256


class SeedGraphError(ValueError):
    """The seed is refused; ``code`` is closed."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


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
    turtle: str
    parts: dict[str, str]
    digests: dict[str, str]
    digest: str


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


def emit_seed_turtle(declaration: SeedGraphDeclaration) -> SeedTurtle:
    """Sorted Turtle in three parts with a digest each; deterministic."""
    parts: dict[str, str] = {}
    total = 0
    for name in SEED_PARTS:
        triples = getattr(declaration, name)
        if any(_is_bulk(t) for t in triples):
            raise SeedGraphError("seed_bulk_data")
        total += len(triples)
        parts[name] = "".join(
            f"{line}\n" for line in sorted({t.line() for t in triples})
        )
    turtle = "".join(parts[name] for name in SEED_PARTS)
    if total > MAX_SEED_TRIPLES or len(turtle.encode()) > MAX_SEED_BYTES:
        raise SeedGraphError("seed_too_large")
    digests = {
        name: hashlib.sha256(text.encode()).hexdigest() for name, text in parts.items()
    }
    return SeedTurtle(
        turtle, parts, digests, hashlib.sha256(turtle.encode()).hexdigest()
    )
