"""Pure record, property and edge extraction for declared sources."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from scion_sdk.ingest.model import (
    Entity,
    EntityRef,
    Relationship,
)
from scion_sdk.links.contracts import (
    LINK_KEY_NODE_TYPE,
    LinkContractError,
    declaration_problem,
    get_contract,
    key_node_id,
    normalize_key,
)
from scion_sdk.manifest.edge_path import parse_path_segment, split_path
from scion_sdk.manifest.sources import EdgeSpec, IngestSourceSpec

from ._sync_models import SourceSyncError

_SCALARS = (str, int, float, bool)


def _path(value: Any, path: str) -> Any:
    for part in [p for p in path.split(".") if p]:
        if isinstance(value, Mapping):
            value = value.get(part)
        elif (
            isinstance(value, Sequence)
            and not isinstance(value, str)
            and part.isdigit()
        ):
            index = int(part)
            value = value[index] if index < len(value) else None
        else:
            return None
    return value


def _records(result: Any, spec: IngestSourceSpec) -> list[Mapping[str, Any]]:
    found = _path(result, spec.records_path) if spec.records_path else result
    if not isinstance(found, Sequence) or isinstance(found, str | bytes):
        raise SourceSyncError(
            "malformed_result", f"{spec.records_path or 'result'} is not a record list"
        )
    records: list[Mapping[str, Any]] = []
    for item in found:
        if not isinstance(item, Mapping):
            raise SourceSyncError(
                "malformed_result", "page contains a non-object record"
            )
        _record_id(item, spec)
        records.append(item)
    return records


def _record_id(record: Mapping[str, Any], spec: IngestSourceSpec) -> str:
    """The record's ID at ``spec.id_field`` (a dotted path, as ``fields`` reads).

    Raises:
        SourceSyncError: ``malformed_result`` when the path does not resolve to a
            non-empty scalar on this record; the run fails, it never skips.
    """
    identifier = _path(record, spec.id_field)
    if (
        identifier is None
        or isinstance(identifier, Mapping | list)
        or not str(identifier).strip()
    ):
        raise SourceSyncError(
            "malformed_result",
            f"record has no usable declared ID at {spec.id_field!r}",
        )
    return str(identifier)


def _properties(record: Mapping[str, Any], spec: IngestSourceSpec) -> dict[str, Any]:
    kept: dict[str, Any] = {
        key: value
        for key, value in record.items()
        if isinstance(value, _SCALARS)
        or (isinstance(value, list) and all(isinstance(v, _SCALARS) for v in value))
    }
    for name, field_name in (("title", spec.title_field), ("text", spec.text_field)):
        value = record.get(field_name) if field_name else None
        if isinstance(value, _SCALARS):
            kept.setdefault(name, value)
    # Raw source data may be set by anybody who can edit the upstream record, so
    # it never names readers. A record that carries the member is closed, not
    # dropped: the default readers must not open what the source had shut.
    if "_governance" in record:
        kept["_governance"] = None
    return kept


def _references(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [item for item in value if item is not None and item != ""]
    return [value]


def _step_into(values: list[Any], part: str) -> list[Any]:
    items = [
        item
        for value in values
        for item in (value if isinstance(value, list) else [value])
    ]
    selector = parse_path_segment(part)
    found = [
        item[selector.field]
        for item in items
        if isinstance(item, Mapping) and selector.field in item
    ]
    if selector.match_key is None:
        return found
    return [
        entry
        for value in found
        for entry in (value if isinstance(value, list) else [value])
        if isinstance(entry, Mapping)
        and str(entry.get(selector.match_key)) == selector.match_value
    ]


def _resolve(record: Mapping[str, Any], path: str) -> list[Any]:
    """The values at ``path``; a list on the way is mapped element-wise.

    A segment ``field[key=value]`` keeps only the entries of ``field`` whose
    ``key`` equals ``value`` (see :func:`parse_path_segment`).
    """
    values: list[Any] = [record]
    for part in split_path(path):
        values = _step_into(values, part)
    return [ref for value in values for ref in _references(value)]


#: Called with ``(record_id, code)`` when one record's link key is refused.
KeyRefused = Callable[[str, str, str], None]


def _edges(
    record_id: str,
    record: Mapping[str, Any],
    spec: IngestSourceSpec,
    refused: KeyRefused,
) -> list[tuple[Entity | None, Relationship]]:
    """The target records and relationships ``spec.edges`` declare for ``record``.

    A link key that does not normalize is refused for that one edge: ``refused``
    hears it and the record keeps its other edges.
    """
    out: list[tuple[Entity | None, Relationship]] = []
    for edge in spec.edges:
        for ref in _resolve(record, edge.target_field):
            out.extend(
                _edge(record_id, spec.record_type, edge=edge, ref=ref, refused=refused)
            )
    return out


def _edge(
    record_id: str,
    record_type: str,
    *,
    edge: EdgeSpec,
    ref: Any,
    refused: KeyRefused,
) -> list[tuple[Entity | None, Relationship]]:
    element = ref if isinstance(ref, Mapping) else {}
    raw = element.get(edge.target_id_key) if edge.target_id_key and element else ref
    if raw is None or isinstance(raw, Mapping | list) or not str(raw).strip():
        return []
    if edge.contract is not None:
        if edge.key_namespace is not None:
            raw = f"{edge.key_namespace}:{raw}"
        return _link_edge(record_id, record_type, edge=edge, raw=raw, refused=refused)
    target_id = edge.target_id_template.format(type=edge.target_type, id=raw)
    if edge.target_stream is not None:
        reference = EntityRef(id=target_id, stream=edge.target_stream)
        return [
            (
                None,
                Relationship(
                    source=EntityRef(id=record_id, node_type=record_type),
                    target=reference,
                    relationship=edge.relationship,
                ),
            )
        ]
    properties = {
        name: element.get(key)
        for name, key in edge.target_fields.items()
        if isinstance(element.get(key), _SCALARS)
    }
    target = Entity(id=target_id, node_type=edge.target_type, properties=properties)
    relationship = Relationship(
        source=EntityRef(id=record_id, node_type=record_type),
        target=target_id,
        relationship=edge.relationship,
    )
    return [(target, relationship)]


def _link_edge(
    record_id: str,
    record_type: str,
    *,
    edge: EdgeSpec,
    raw: Any,
    refused: KeyRefused,
) -> list[tuple[Entity | None, Relationship]]:
    """The shared key node and the one relationship a contract edge emits.

    The key node id is a pure function of the contract and the normalized key,
    so two connectors (and a replay) mint the same node
    (SCION-SOURCE-INGEST-R926.3). Cost per reference: one registry lookup, one
    role check, one normalizer call and two small allocations.

    A malformed key is a data error of one record: the edge is refused through
    ``refused`` and nothing is emitted for it. An unknown contract or a wrong role
    or class is a declaration error and fails the run.
    """
    contract_name, role = edge.contract or "", edge.role or "anchor"
    problem = declaration_problem(contract_name, role, record_type, edge.relationship)
    if problem is not None:
        raise SourceSyncError(problem.code, str(problem))
    contract = get_contract(contract_name)
    try:
        key = normalize_key(contract, raw)
    except LinkContractError as exc:
        refused(record_id, exc.code, contract.name)
        return []
    node_id = key_node_id(contract, key)
    target = Entity(
        id=node_id,
        node_type=LINK_KEY_NODE_TYPE,
        properties={"contract": contract.name, "key": key},
    )
    relationship = Relationship(
        source=EntityRef(id=record_id, node_type=record_type),
        target=node_id,
        relationship=edge.relationship,
    )
    return [(target, relationship)]
