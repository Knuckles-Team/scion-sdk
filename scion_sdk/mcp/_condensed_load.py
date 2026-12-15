"""The operation loaders of the condensed MCP surface.

SCION-CONNECTOR-CONTROL-R941.1: OpenAPI 3.x, Swagger 2.0, route tables and
GraphQL all load onto the one :class:`~scion_sdk.mcp._condensed_model.
Operation` model, and the connector's API client class is layer 1: one
typed method per operationId. A client operation whose path is unknown
refuses registration with ``CONNECTOR_OPERATION_PATH_MISSING``.
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping, Sequence
from typing import Any

from scion_sdk.mcp._condensed_model import (
    CANONICAL_METHODS,
    Operation,
    derive_operation_id,
    path_param_entries,
)
from scion_sdk.mcp._method_introspect import (
    _DOC_VERB_PATH,
    _domain_methods,
    _manifest_index,
    operation_verb,
)

__all__ = [
    "operations_from_client",
    "operations_from_graphql",
    "operations_from_openapi",
    "operations_from_routes",
]

_PARAM_LOCATIONS = ("path", "query", "header")


def _lookup(document: Mapping[str, Any], ref: str) -> Any:
    """The node one ``#/...`` reference pointer names, or the refusal."""
    if not ref.startswith("#/"):
        raise ValueError(f"unresolvable reference {ref!r}")
    target: Any = document
    for part in ref[2:].split("/"):
        if not isinstance(target, Mapping) or part not in target:
            raise ValueError(f"unresolvable reference {ref!r}")
        target = target[part]
    return target


def _resolve_schema(
    document: Mapping[str, Any], schema: Any, seen: frozenset[str] = frozenset()
) -> Any:
    """Resolve a schema's reference pointers recursively; cycles stop."""
    if isinstance(schema, list):
        return [_resolve_schema(document, item, seen) for item in schema]
    if not isinstance(schema, Mapping):
        return schema
    ref = schema.get("$ref")
    if isinstance(ref, str):
        if ref in seen:
            return {"type": "object"}
        return _resolve_schema(document, _lookup(document, ref), seen | {ref})
    return {
        key: _resolve_schema(document, value, seen) for key, value in schema.items()
    }


def _resolve(document: Mapping[str, Any], node: Any) -> Any:
    """One ``$ref`` hop (a path item, a parameter or a requestBody)."""
    if not isinstance(node, Mapping):
        return node
    ref = node.get("$ref")
    return _lookup(document, ref) if isinstance(ref, str) else node


def _parameter_entry(
    document: Mapping[str, Any], param: Mapping[str, Any], location: str
) -> dict[str, Any]:
    """One manifest-shaped parameter entry with its resolved schema."""
    return {
        "name": str(param["name"]),
        "schema": _resolve_schema(document, param.get("schema") or {}),
        "required": bool(param.get("required", location == "path")),
        "in": location,
    }


def _bucket_parameters(
    document: Mapping[str, Any], params: Sequence[Mapping[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """Parameters split by location; an unmodelled location refuses."""
    buckets: dict[str, list[dict[str, Any]]] = {
        location: [] for location in _PARAM_LOCATIONS
    }
    for param in params:
        resolved = _resolve(document, param)
        location = str(resolved.get("in", ""))
        if location not in buckets:
            raise ValueError(f"parameter location {location!r} is not modelled")
        buckets[location].append(_parameter_entry(document, resolved, location))
    return buckets


def _summary_and_tags(op: Mapping[str, Any]) -> tuple[str, tuple[str, ...]]:
    return (
        str(op.get("summary") or op.get("description") or ""),
        tuple(str(tag) for tag in op.get("tags") or ()),
    )


def _openapi_operation(
    document: Mapping[str, Any],
    path: str,
    method: str,
    op: Mapping[str, Any],
    item_params: Sequence[Mapping[str, Any]],
    swagger: bool,
) -> Operation:
    """One OpenAPI operation; Swagger 2 reads its body parameter inline."""
    params = [*item_params, *(op.get("parameters") or [])]
    body: dict[str, Any] | None = None
    if swagger:
        buckets, body = _swagger_buckets(document, params)
    else:
        buckets = _bucket_parameters(document, params)
        body = _openapi_body(document, op.get("requestBody"))
    summary, tags = _summary_and_tags(op)
    return Operation(
        operation_id=str(op.get("operationId") or derive_operation_id(method, path)),
        method=method,
        path=path,
        path_params=_template_path_params(path, buckets["path"]),
        query_params=tuple(buckets["query"]),
        header_params=tuple(buckets["header"]),
        body=body,
        summary=summary,
        tags=tags,
    )


def _swagger_buckets(
    document: Mapping[str, Any], params: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any] | None]:
    buckets: dict[str, list[dict[str, Any]]] = {
        location: [] for location in _PARAM_LOCATIONS
    }
    body: dict[str, Any] | None = None
    for param in params:
        resolved = _resolve(document, param)
        location = str(resolved.get("in", ""))
        if location == "body":
            body = {
                "schema": _resolve_schema(document, resolved.get("schema") or {}),
                "required": bool(resolved.get("required", False)),
            }
        elif location == "formData":
            raise ValueError("Swagger 2 formData parameters are not modelled")
        elif location in buckets:
            buckets[location].append(_parameter_entry(document, resolved, location))
        else:
            raise ValueError(f"parameter location {location!r} is not modelled")
    return buckets, body


def _openapi_body(document: Mapping[str, Any], body: Any) -> dict[str, Any] | None:
    """The requestBody entry of an OpenAPI 3 operation."""
    if body is None:
        return None
    resolved = _resolve(document, body)
    content = resolved.get("content") or {}
    if not isinstance(content, Mapping) or not content:
        raise ValueError("a requestBody must declare at least one media type")
    schema = (content[sorted(content)[0]] or {}).get("schema") or {}
    return {
        "schema": _resolve_schema(document, schema),
        "required": bool(resolved.get("required", False)),
    }


def operations_from_openapi(document: Mapping[str, Any]) -> list[Operation]:
    """Load an OpenAPI 3.x or Swagger 2.0 document onto the operation model.

    The same API expressed in either format loads the same model. A
    document without paths, or one that declares no supported version,
    refuses at load.
    """
    paths = document.get("paths")
    if not isinstance(paths, Mapping) or not paths:
        raise ValueError("the OpenAPI document has no paths")
    version = str(document.get("openapi") or document.get("swagger") or "")
    if not version.startswith(("3", "2")):
        raise ValueError("the document declares no supported OpenAPI version")
    swagger = not version.startswith("3")
    operations: list[Operation] = []
    for path, item in paths.items():
        if not isinstance(item, Mapping):
            raise ValueError(f"path {path!r} is not an object")
        item = _resolve(document, item)
        item_params = item.get("parameters") or []
        for method in CANONICAL_METHODS:
            op = item.get(method.lower())
            if isinstance(op, Mapping):
                operations.append(
                    _openapi_operation(document, path, method, op, item_params, swagger)
                )
    return operations


def _route_parameters(
    row: Mapping[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """A route row's parameters, each naming its location."""
    buckets: dict[str, list[dict[str, Any]]] = {
        location: [] for location in _PARAM_LOCATIONS
    }
    for param in row.get("parameters") or []:
        location = str(param.get("in", ""))
        if location not in buckets:
            raise ValueError("every route row parameter must name its location")
        buckets[location].append(_parameter_entry({}, param, location))
    return buckets


def operations_from_routes(rows: Sequence[Mapping[str, Any]]) -> list[Operation]:
    """Load a route table onto the operation model.

    One row per operation with a method and a path; a row without either
    refuses at load, and a row without an id of its own derives a
    deterministic one from its method and path.
    """
    operations: list[Operation] = []
    for row in rows:
        method = str(row.get("method", "")).upper()
        path = str(row.get("path", ""))
        if method not in CANONICAL_METHODS or not path:
            raise ValueError("every route row must name a method and a path")
        buckets = _route_parameters(row)
        operation_id = str(row.get("operation_id") or row.get("id") or "")
        operations.append(
            Operation(
                operation_id=operation_id or derive_operation_id(method, path),
                method=method,
                path=path,
                path_params=_template_path_params(path, buckets["path"]),
                query_params=tuple(buckets["query"]),
                header_params=tuple(buckets["header"]),
                body=row.get("body"),
                summary=str(row.get("summary") or ""),
                tags=tuple(str(tag) for tag in row.get("tags") or ()),
            )
        )
    return operations


def operations_from_graphql(entries: Sequence[Mapping[str, Any]]) -> list[Operation]:
    """Load GraphQL operations onto the same model with method POST."""
    operations: list[Operation] = []
    for entry in entries:
        name = str(entry.get("name", ""))
        if not name:
            raise ValueError("every GraphQL entry must name its operation")
        operations.append(
            Operation(
                operation_id=name,
                method="POST",
                path=str(entry.get("path") or "/graphql"),
                body=entry.get("body"),
                summary=str(entry.get("summary") or ""),
                tags=tuple(str(tag) for tag in entry.get("tags") or ()),
            )
        )
    return operations


def _docstring_path(method: Any) -> str | None:
    match = _DOC_VERB_PATH.search(inspect.getdoc(method) or "")
    return match.group(2) if match else None


def _template_path_params(
    path: str, declared: Sequence[Mapping[str, Any]]
) -> tuple[dict[str, Any], ...]:
    """Path parameters of a path template; declared entries win over the template.

    The template order comes first, so the same document always gives the
    same parameter order. A ``{name}`` the document never declares still
    reaches the served schema as a required string.
    """
    merged: dict[str, dict[str, Any]] = {p["name"]: p for p in path_param_entries(path)}
    for entry in declared:
        merged[str(entry["name"])] = dict(entry)
    return tuple(merged.values())


def _client_parameters(
    path: str, declared: Sequence[Mapping[str, Any]]
) -> tuple[
    tuple[dict[str, Any], ...], tuple[dict[str, Any], ...], tuple[dict[str, Any], ...]
]:
    """Manifest parameters split by location; the path template fills the rest.

    A declared parameter wins over the template entry of the same name.
    """
    buckets: dict[str, list[dict[str, Any]]] = {
        location: [] for location in _PARAM_LOCATIONS
    }
    for param in declared:
        if "name" not in param:
            raise ValueError("every manifest parameter must name itself")
        location = str(param.get("in", "path"))
        if location not in buckets:
            raise ValueError(f"parameter location {location!r} is not modelled")
        entry = dict(param)
        entry.setdefault("schema", {})
        entry.setdefault("required", location == "path")
        buckets[location].append(entry)
    path_params = _template_path_params(path, buckets["path"])
    return path_params, tuple(buckets["query"]), tuple(buckets["header"])


def _client_operation(
    name: str, method: Any, entry: Mapping[str, Any]
) -> Operation | None:
    """One client method as an operation, or ``None`` when it is no operation.

    A method that claims an operation (a manifest entry, a ``VERB /path``
    docstring line or a verb its body sends) without a known path refuses
    registration with ``CONNECTOR_OPERATION_PATH_MISSING``.
    """
    verb = operation_verb(method, entry)
    path = str(entry.get("path") or "") or _docstring_path(method)
    if not entry and verb is None and path is None:
        return None  # a hand-written client helper, not an upstream operation
    if verb is None or path is None:
        missing = "path" if path is None else "method"
        raise ValueError(
            f"CONNECTOR_OPERATION_PATH_MISSING: client operation {name!r} has "
            f"no known {missing}; registration refuses an operation whose "
            "path is unknown"
        )
    declared = [p for p in entry.get("parameters") or [] if isinstance(p, Mapping)]
    path_params, query_params, header_params = _client_parameters(path, declared)
    doc = inspect.getdoc(method) or ""
    summary = str(entry.get("summary") or entry.get("description") or "")
    return Operation(
        operation_id=name,
        method=verb,
        path=path,
        path_params=path_params,
        query_params=query_params,
        header_params=header_params,
        body=entry.get("requestBody"),
        summary=summary or doc.split("\n", 1)[0].strip(),
        tags=tuple(str(tag) for tag in entry.get("tags") or ()),
    )


def operations_from_client(
    client_cls: type, manifest: list[dict[str, Any]] | None = None
) -> list[Operation]:
    """Layer 1: one operation per public client method that is an operation."""
    index = _manifest_index(manifest)
    operations: list[Operation] = []
    for name in _domain_methods(client_cls):
        operation = _client_operation(
            name, getattr(client_cls, name), index.get(name, {})
        )
        if operation is not None:
            operations.append(operation)
    return operations
