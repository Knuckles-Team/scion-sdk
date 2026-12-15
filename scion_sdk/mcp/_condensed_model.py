"""The layer-1 operation model of the condensed MCP surface.

SCION-CONNECTOR-CONTROL-R941.1: one intermediate :class:`Operation` per
upstream operation is the single input of the surface generator. Every source
(OpenAPI 2/3, a route table, GraphQL) loads onto this model, and the
connector's API client class is layer 1: one typed method per operationId.

Parameter entries keep the connector manifest shape (``name``,
``python_name``, ``schema``, ``required``) so the surface reuses the manifest
parameter shape of :mod:`scion_sdk.mcp._method_params` instead of parsing a
second format.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from scion_sdk.mcp._method_introspect import _camel_to_snake

__all__ = [
    "CANONICAL_METHODS",
    "IDEMPOTENT_METHODS",
    "WRITE_METHODS",
    "Operation",
    "body_name",
    "derive_operation_id",
    "is_untyped",
    "parameter_names",
    "path_param_entries",
]

#: The HTTP methods the condensed surface serves, in canonical enum order.
CANONICAL_METHODS: tuple[str, ...] = (
    "GET",
    "HEAD",
    "POST",
    "PUT",
    "PATCH",
    "DELETE",
)
#: Methods a repeat may replay without changing state further (R941.2).
IDEMPOTENT_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "PUT", "DELETE"})
#: Methods that write; each passes the one destructive-ops mechanism (R941.5).
WRITE_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_PATH_PARAM = re.compile(r"\{([^/{}]+)}")


@dataclass(frozen=True)
class Operation:
    """One upstream operation: the layer-1 unit of the condensed surface.

    ``operation_id`` names the connector's client method (layer 1); ``method``
    and ``path`` locate it upstream. ``path_params``, ``query_params`` and
    ``header_params`` carry the manifest parameter entries; ``body`` carries
    the manifest ``requestBody`` entry. ``summary`` and ``tags`` feed the
    tool description and the action tie-breakers.
    """

    operation_id: str
    method: str
    path: str
    path_params: tuple[dict[str, Any], ...] = ()
    query_params: tuple[dict[str, Any], ...] = ()
    header_params: tuple[dict[str, Any], ...] = ()
    body: dict[str, Any] | None = None
    summary: str = ""
    tags: tuple[str, ...] = ()

    @property
    def parameters(self) -> tuple[dict[str, Any], ...]:
        """Every declared parameter: path, then query, then header."""
        return self.path_params + self.query_params + self.header_params


def derive_operation_id(method: str, path: str) -> str:
    """A deterministic operation id from the method and path.

    A route-table row (or an OpenAPI operation) that carries no id of its
    own gets one built from its method and path template, so the same input
    always derives the same id: ``GET /projects/{project_id}`` derives
    ``get_projects_project_id``.
    """
    tokens = [method.lower()]
    tokens += [
        _camel_to_snake(segment.strip("{}")) for segment in path.split("/") if segment
    ]
    return "_".join(tokens)


def path_param_entries(path: str) -> tuple[dict[str, Any], ...]:
    """One required string parameter per ``{name}`` of the path template."""
    return tuple(
        {
            "name": name,
            "python_name": _camel_to_snake(name),
            "schema": {"type": "string"},
            "required": True,
        }
        for name in _PATH_PARAM.findall(path)
    )


def is_untyped(operation: Operation) -> bool:
    """Whether no source types the operation: the ``params_json`` fallback.

    The fallback exists only where the upstream spec types nothing (R941.2):
    an operation the spec types keeps its own schema, with no fallback.
    """
    return not operation.parameters and operation.body is None


def parameter_names(param: Mapping[str, Any]) -> tuple[str, str]:
    """``(wire name, client name)`` of one manifest parameter entry.

    The tool's input schema shows the wire name (SCION-CONNECTOR-CONTROL-
    R026.2); the client call passes the ``python_name`` (a Python keyword
    like ``from`` keeps its safe ``from_`` parameter).
    """
    wire = str(param["name"])
    return wire, str(param.get("python_name") or _camel_to_snake(wire))


def body_name(body: Mapping[str, Any] | None) -> str:
    """The schema property and client parameter name of the request body."""
    return str((body or {}).get("python_name") or "body")
