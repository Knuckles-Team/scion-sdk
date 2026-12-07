"""The portable ontology codec: JSON or YAML to OWL Turtle and back.

SCION-CONNECTOR-CONTROL-R936.1 and R936.7. :class:`PortableSchema` is the
frozen model of classes, properties, domains, ranges, cardinalities and
disjoint classes; ``from_portable`` writes the OWL Turtle and ``to_portable``
reads it back through the SDK's one flat Turtle reader
(:mod:`scion_sdk.turtle_reader`). There is no second reader.

The lossless subset is the set of constructs every codec direction
preserves: classes and properties named by absolute IRIs, single-line
labels and comments, domains, ranges and bounded cardinalities, and
disjoint pairs of declared classes. Cardinalities are written flat on the
property (``owl:minCardinality`` / ``owl:maxCardinality``) because the flat
profile has no blank nodes for restriction shapes; both directions
preserve that flattening, so it stays inside the subset. A construct
outside the subset is left out of the conversion and reported in the loss
report; a caller asking for a lossless conversion meets
:data:`ONTOLOGY_CODEC_LOSSY`.

The closed refusal codes are :data:`ONTOLOGY_CODEC_INVALID` (a document
that does not parse or breaks a bound), :data:`ONTOLOGY_CODEC_UNSUPPORTED`
(a construct the format does not know) and :data:`ONTOLOGY_CODEC_LOSSY`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from scion_sdk.turtle_reader import RDF_TYPE, AccessContractError, parse_graph

__all__ = [
    "ONTOLOGY_CODEC_INVALID",
    "ONTOLOGY_CODEC_LOSSY",
    "ONTOLOGY_CODEC_UNSUPPORTED",
    "OntologyCodecError",
    "PortableClass",
    "PortableConversion",
    "PortableProperty",
    "PortableSchema",
    "TurtleConversion",
    "from_portable",
    "to_portable",
]

ONTOLOGY_CODEC_INVALID = "ONTOLOGY_CODEC_INVALID"
ONTOLOGY_CODEC_UNSUPPORTED = "ONTOLOGY_CODEC_UNSUPPORTED"
ONTOLOGY_CODEC_LOSSY = "ONTOLOGY_CODEC_LOSSY"

_RDFS = "http://www.w3.org/2000/01/rdf-schema#"
_OWL = "http://www.w3.org/2002/07/owl#"

_LABEL = _RDFS + "label"
_COMMENT = _RDFS + "comment"
_DOMAIN = _RDFS + "domain"
_RANGE = _RDFS + "range"
_CLASS = _OWL + "Class"
_OBJECT_PROPERTY = _OWL + "ObjectProperty"
_DISJOINT_WITH = _OWL + "disjointWith"
_MIN_CARDINALITY = _OWL + "minCardinality"
_MAX_CARDINALITY = _OWL + "maxCardinality"

_KNOWN_PREDICATES = frozenset(
    {
        RDF_TYPE,
        _LABEL,
        _COMMENT,
        _DOMAIN,
        _RANGE,
        _DISJOINT_WITH,
        _MIN_CARDINALITY,
        _MAX_CARDINALITY,
    }
)

_PREFIX_LINES = (
    "@prefix owl: <http://www.w3.org/2002/07/owl#> .",
    "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
)

#: An absolute IRI the flat Turtle profile can write: a scheme, then no
#: whitespace and no character the profile's token or IRI syntax forbids.
_IRI_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:[^\s<>\"{}|\\^`]*$")


class OntologyCodecError(ValueError):
    """The codec refused the document; ``code`` is one of the closed codes."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PortableClass(_Frozen):
    """One declared class: an absolute IRI with an optional label/comment."""

    iri: str
    label: str = ""
    comment: str = ""


class PortableProperty(_Frozen):
    """One declared object property with its domain, range and cardinality.

    ``min_cardinality`` defaults to 0 and is written only when it differs;
    ``max_cardinality`` is ``None`` when the property states no bound.
    """

    iri: str
    domain: str | None = None
    range: str | None = None
    min_cardinality: int = 0
    max_cardinality: int | None = None

    @model_validator(mode="after")
    def _bounded(self) -> PortableProperty:
        if self.min_cardinality < 0:
            raise ValueError("min_cardinality is negative")
        if self.max_cardinality is not None:
            if self.max_cardinality < 0:
                raise ValueError("max_cardinality is negative")
            if self.max_cardinality < self.min_cardinality:
                raise ValueError("max_cardinality is below min_cardinality")
        return self


class PortableSchema(_Frozen):
    """The frozen portable form: classes, properties and disjoint classes."""

    classes: tuple[PortableClass, ...] = ()
    properties: tuple[PortableProperty, ...] = ()
    disjoint: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class TurtleConversion:
    """What ``from_portable`` produced: the Turtle and the loss report."""

    turtle: str
    loss_report: tuple[str, ...]


@dataclass(frozen=True)
class PortableConversion:
    """What ``to_portable`` produced: the schema and the loss report."""

    schema: PortableSchema
    loss_report: tuple[str, ...]


def _invalid(message: str) -> OntologyCodecError:
    return OntologyCodecError(ONTOLOGY_CODEC_INVALID, message)


def _unsupported(message: str) -> OntologyCodecError:
    return OntologyCodecError(ONTOLOGY_CODEC_UNSUPPORTED, message)


def _lossless_required(loss_report: tuple[str, ...]) -> None:
    if loss_report:
        raise OntologyCodecError(
            ONTOLOGY_CODEC_LOSSY,
            "the loss report is not empty: " + "; ".join(loss_report),
        )


def _parse_document(document: str | Mapping[str, Any]) -> Any:
    if isinstance(document, Mapping):
        return document
    text = str(document).strip()
    if not text:
        raise _invalid("the document is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - the lockfile ships PyYAML
        raise _invalid("the document is neither JSON nor parseable YAML") from exc
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise _invalid("the document does not parse") from exc


def _check_iri(iri: str, what: str) -> None:
    if not iri:
        raise _invalid(f"{what} has an empty iri")
    if not _IRI_RE.match(iri):
        raise _unsupported(
            f"{what} {iri!r} is not an absolute IRI the flat Turtle profile can write"
        )


def _check_entry(entry: PortableClass | PortableProperty, seen: set[str]) -> None:
    _check_iri(entry.iri, "ontology entry")
    if entry.iri in seen:
        raise _invalid(f"duplicate iri {entry.iri!r}")
    seen.add(entry.iri)


def _checked_schema(schema: PortableSchema) -> None:
    seen: set[str] = set()
    for klass in schema.classes:
        _check_entry(klass, seen)
    for prop in schema.properties:
        _check_entry(prop, seen)
    declared = {entry.iri for entry in schema.classes}
    for domain, codomain in schema.disjoint:
        _check_iri(domain, "disjoint class")
        _check_iri(codomain, "disjoint class")
        if domain not in declared or codomain not in declared:
            raise _invalid(
                f"disjoint pair ({domain!r}, {codomain!r}) names an undeclared class"
            )


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _flat(text: str) -> bool:
    """Whether ``text`` stays inside the flat profile's string token."""
    return all(char == "\t" or (ord(char) >= 0x20) for char in text)


def _emit_class(entry: PortableClass, loss: list[str]) -> str:
    statements = [f"<{entry.iri}> a owl:Class"]
    for name, field in (("label", entry.label), ("comment", entry.comment)):
        if not field:
            continue
        if not _flat(field):
            loss.append(f"class {entry.iri}: {name} is outside the flat string profile")
            continue
        statements.append(f'rdfs:{name} "{_escape(field)}"')
    return "; ".join(statements) + " ."


def _emit_property(entry: PortableProperty) -> str:
    statements = [f"<{entry.iri}> a owl:ObjectProperty"]
    for name, value in (("domain", entry.domain), ("range", entry.range)):
        if value is not None:
            _check_iri(value, f"property {entry.iri} {name}")
            statements.append(f"rdfs:{name} <{value}>")
    if entry.min_cardinality:
        statements.append(f"owl:minCardinality {entry.min_cardinality}")
    if entry.max_cardinality is not None:
        statements.append(f"owl:maxCardinality {entry.max_cardinality}")
    return "; ".join(statements) + " ."


def from_portable(
    document: str | Mapping[str, Any], *, lossless: bool = False
) -> TurtleConversion:
    """The OWL Turtle of ``document`` (JSON, YAML or a mapping) and its loss.

    Raises :data:`ONTOLOGY_CODEC_INVALID` when the document does not parse
    or breaks a bound, :data:`ONTOLOGY_CODEC_UNSUPPORTED` for a construct
    the flat Turtle format does not know, and :data:`ONTOLOGY_CODEC_LOSSY`
    when ``lossless`` is asked of a document whose loss report is not
    empty.
    """
    parsed = _parse_document(document)
    try:
        schema = PortableSchema.model_validate(parsed)
    except ValidationError as exc:
        raise _invalid(f"the document breaks the portable schema: {exc}") from exc
    _checked_schema(schema)
    loss: list[str] = []
    lines = list(_PREFIX_LINES)
    lines.extend(_emit_class(entry, loss) for entry in schema.classes)
    lines.extend(_emit_property(entry) for entry in schema.properties)
    lines.extend(
        f"<{domain}> owl:disjointWith <{codomain}> ."
        for domain, codomain in schema.disjoint
    )
    turtle = "\n".join(lines) + "\n"
    report = tuple(loss)
    if lossless:
        _lossless_required(report)
    return TurtleConversion(turtle=turtle, loss_report=report)


def to_portable(turtle: str, *, lossless: bool = False) -> PortableConversion:
    """The :class:`PortableSchema` of the OWL Turtle and its loss report.

    Reads through the SDK's one flat Turtle reader. A construct the reader
    does not know raises :data:`ONTOLOGY_CODEC_UNSUPPORTED`; a triple the
    lossless subset does not carry is left out of the schema and reported
    in the loss report, and ``lossless`` turns a non-empty report into
    :data:`ONTOLOGY_CODEC_LOSSY`.
    """
    try:
        graph = parse_graph(turtle)
    except AccessContractError as exc:
        raise _unsupported(
            f"the Turtle holds a construct the codec does not know: {exc}"
        ) from exc
    loss: list[str] = []
    classes: list[PortableClass] = []
    properties: list[PortableProperty] = []
    disjoint: list[tuple[str, str]] = []
    for subject, predicates in graph.items():
        types = {str(term) for term in predicates.get(RDF_TYPE, [])}
        for predicate in predicates:
            if predicate not in _KNOWN_PREDICATES:
                loss.append(
                    f"triple <{subject}> <{predicate}> is outside the lossless subset"
                )
        if _CLASS in types:
            if _OBJECT_PROPERTY in types:
                loss.append(
                    f"subject {subject!r} declares both class and property "
                    "roles; the flat subset keeps one role"
                )
            classes.append(_read_class(subject, predicates, loss))
        elif _OBJECT_PROPERTY in types:
            properties.append(_read_property(subject, predicates, loss))
        elif predicates:
            loss.append(
                f"subject {subject!r} carries triples without a class or "
                "property role; outside the lossless subset"
            )
        for other in predicates.get(_DISJOINT_WITH, []):
            if isinstance(other, str):
                disjoint.append((subject, other))
            else:
                loss.append(
                    f"triple <{subject}> owl:disjointWith {other!r} is "
                    "outside the lossless subset"
                )
    try:
        schema = PortableSchema(
            classes=tuple(classes),
            properties=tuple(properties),
            disjoint=tuple(disjoint),
        )
    except ValidationError as exc:
        raise _invalid(f"the Turtle breaks the portable schema: {exc}") from exc
    report = tuple(loss)
    if lossless:
        _lossless_required(report)
    return PortableConversion(schema=schema, loss_report=report)


def _read_class(
    subject: str, predicates: Mapping[str, list[Any]], loss: list[str]
) -> PortableClass:
    return PortableClass(
        iri=subject,
        label=_one_string(subject, predicates.get(_LABEL), loss, "label"),
        comment=_one_string(subject, predicates.get(_COMMENT), loss, "comment"),
    )


def _read_property(
    subject: str, predicates: Mapping[str, list[Any]], loss: list[str]
) -> PortableProperty:
    return PortableProperty(
        iri=subject,
        domain=_one_iri(subject, predicates.get(_DOMAIN), loss, "domain"),
        range=_one_iri(subject, predicates.get(_RANGE), loss, "range"),
        min_cardinality=(
            _one_count(subject, predicates.get(_MIN_CARDINALITY), loss, "min") or 0
        ),
        max_cardinality=_one_count(
            subject, predicates.get(_MAX_CARDINALITY), loss, "max"
        ),
    )


def _one_string(
    subject: str, objects: list[Any] | None, loss: list[str], name: str
) -> str:
    if objects is None:
        return ""
    if len(objects) != 1 or not isinstance(objects[0], str):
        loss.append(f"class {subject}: {name} is outside the lossless subset")
        return ""
    return objects[0]


def _one_iri(
    subject: str, objects: list[Any] | None, loss: list[str], name: str
) -> str | None:
    if objects is None:
        return None
    if len(objects) != 1 or not isinstance(objects[0], str):
        loss.append(f"property {subject}: {name} is outside the lossless subset")
        return None
    return objects[0]


def _one_count(
    subject: str, objects: list[Any] | None, loss: list[str], name: str
) -> int | None:
    if objects is None:
        return None
    if len(objects) != 1 or not isinstance(objects[0], int) or objects[0] < 0:
        loss.append(
            f"property {subject}: {name} cardinality is outside the lossless subset"
        )
        return None
    return objects[0]
