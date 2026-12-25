"""Fields an ingest sends that the connector's own pack does not declare.

Without ``strict_schema`` the engine stores a record and leaves such a field
out, and its receipt does not name it. The SDK therefore compares each record
with the connector's declaration before it sends it. Only names are kept, never
values.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import cache
from importlib.metadata import entry_points
from typing import Any

from scion_sdk.connector_identity import CONNECTOR_ENTRY_POINT_GROUP
from scion_sdk.ingest.live_declaration import load_declaration
from scion_sdk.links.pack_vocabulary import class_names

__all__ = [
    "IngestFindings",
    "count_unmapped",
    "declared_fields",
    "note_mistyped",
    "recording_unmapped",
    "relation_domain",
]

#: Payload members the engine reads without a field mapping.
_ENGINE_MEMBERS = frozenset(
    {"id", "node_type", "externalToolId", "_governance", "_row_version", "source_text"}
)
_LOG = logging.getLogger(__name__)
_warned: set[tuple[str, str]] = set()
_recorders: list[IngestFindings] = []


@cache
def _declaration(connector: str) -> Any:
    """The installed connector's declaration, or ``None`` when it has none."""
    for point in entry_points(group=CONNECTOR_ENTRY_POINT_GROUP):
        if point.name != connector:
            continue
        try:
            return load_declaration(point.value.split(":", 1)[0].strip())
        except (ImportError, ValueError):
            return None
    return None


def declared_fields(connector: str) -> Mapping[str, frozenset[str]] | None:
    """The source fields of each record type, or ``None`` when none is declared."""
    declaration = _declaration(connector)
    if declaration is None:
        return None
    return {
        record_type: frozenset(mapping.fields)
        for record_type, mapping in declaration.schema_mappings.items()
    }


def relation_domain(connector: str, record_type: str) -> str:
    """The name under which the pack declares the relationships of a record type."""
    declaration = _declaration(connector)
    if declaration is None:
        return record_type
    return class_names(declaration.schema_mappings).get(record_type, record_type)


def count_unmapped(
    connector: str, records: Iterable[tuple[str, Mapping[str, Any]]]
) -> dict[str, int]:
    """``{"Type.field": records}`` for the fields the declaration does not have.

    A record type the declaration does not name is left to the engine, which
    refuses it. Each type is warned about once in a process.
    """
    declared = declared_fields(connector)
    if declared is None:
        return {}
    found: Counter[str] = Counter()
    names: dict[str, set[str]] = {}
    for record_type, payload in records:
        fields = declared.get(record_type)
        if fields is None:
            continue
        for name in payload.keys() - fields - _ENGINE_MEMBERS:
            found[f"{record_type}.{name}"] += 1
            names.setdefault(record_type, set()).add(name)
    for record_type, unmapped in names.items():
        if (connector, record_type) not in _warned:
            _warned.add((connector, record_type))
            _LOG.warning(
                "%s: the pack does not declare these fields of %s, the engine "
                "does not store them: %s",
                connector,
                record_type,
                ", ".join(sorted(unmapped)),
            )
    if _recorders:
        _recorders[-1].unmapped.update(found)
    return dict(found)


def note_mistyped(
    connector: str, records: Iterable[tuple[str, Mapping[str, Any]]]
) -> None:
    """Record the values that do not fit the datatype their mapping declares.

    The engine refuses the whole batch for one such value and names the field, so
    this runs for the tests of a connector only and costs a served ingest nothing.
    """
    declaration = _declaration(connector) if _recorders else None
    if declaration is None:
        return
    for record_type, payload in records:
        mapping = declaration.schema_mappings.get(record_type)
        if mapping is None:
            continue
        typed = {k: v for k, v in mapping.fields.items() if v.startswith("xsd:")}
        for name, datatype in {**typed, **mapping.datatypes}.items():
            if name in payload and not _fits(payload[name], datatype):
                kind = type(payload[name]).__name__
                place = f"{record_type}.{name}: {kind} for {datatype}"
                _recorders[-1].mistyped[place] += 1


def _fits(value: Any, datatype: str) -> bool:
    """The engine's own rule for a JSON value and a datatype."""
    if value is None:
        return True
    whole = isinstance(value, int) and not isinstance(value, bool)
    match datatype.removeprefix("xsd:"):
        case "string" | "date" | "dateTime" | "anyURI":
            return isinstance(value, str)
        case "boolean":
            return isinstance(value, bool)
        case "integer" | "int" | "long":
            return whole
        case "nonNegativeInteger":
            return whole and value >= 0
        case _:
            return whole or isinstance(value, float)


@dataclass
class IngestFindings:
    """What a connector ingested that its pack does not declare as it was sent."""

    unmapped: Counter[str] = field(default_factory=Counter)
    mistyped: Counter[str] = field(default_factory=Counter)


@contextmanager
def recording_unmapped() -> Iterator[IngestFindings]:
    """Collect every unmapped field and unfit value while the block runs.

    A test that sends such a field on purpose opens its own block and looks at it;
    the innermost block alone gets the finding, so the test plugin does not fail it.
    """
    recorder = IngestFindings()
    _recorders.append(recorder)
    try:
        yield recorder
    finally:
        # By identity: two empty findings are equal.
        _recorders[:] = [each for each in _recorders if each is not recorder]
