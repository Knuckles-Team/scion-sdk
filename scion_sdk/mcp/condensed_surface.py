"""The condensed MCP surface: one tool per resource with a ``method`` parameter.

SCION-CONNECTOR-CONTROL-R940 makes this the connector standard. The owner
direction of 2026-12-12 supersedes the 2026-10-18 one-tool-per-operation
rule: CRUD-related endpoints combine into a single MCP tool that also
provides a ``method`` parameter, the API wrapper stays 1:1 with the upstream
spec, and the MCP surface is condensed for MCP optimization.

Layer 1 is the connector's API client: one typed method per upstream
operation (operationId), loaded from OpenAPI 2/3, route tables or GraphQL
through the one intermediate model :class:`Operation`. Layer 2 is the served
MCP surface: one tool per resource with a ``method`` parameter, generated
from layer 1 by the one deterministic algorithm :func:`group_operations` —
the same input spec gives byte-identical tool names, enums, schemas and
annotations.

A condensed tool dispatches through layer 1 only: its handler resolves the
client, selects the layer-1 client method of the chosen operation and calls
it through the one invocation path, so a hand-written guard inside a client
method always runs, and every write passes the one destructive-ops mechanism
whatever the annotations say. The served server carries the surface census
(:func:`condensed_census`), which the pipelines api-parity gate reads.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from fastmcp.tools.function_tool import FunctionTool
from mcp.types import ToolAnnotations

from scion_sdk.mcp._condensed_dispatch import build_handler, build_plan
from scion_sdk.mcp._condensed_group import (
    CondensedTool,
    ServedOperation,
    census_entry,
    group_operations,
)
from scion_sdk.mcp._condensed_load import (
    operations_from_client,
    operations_from_graphql,
    operations_from_openapi,
    operations_from_routes,
)
from scion_sdk.mcp._condensed_model import (
    CANONICAL_METHODS,
    IDEMPOTENT_METHODS,
    WRITE_METHODS,
    Operation,
    is_untyped,
)
from scion_sdk.mcp._condensed_schema import (
    tool_controls,
    tool_description,
    tool_schema,
)
from scion_sdk.mcp._tool_surface_base import registered_tools

__all__ = [
    "CANONICAL_METHODS",
    "CENSUS_ATTRIBUTE",
    "GATED_TAG",
    "GRANULAR_TAG",
    "IDEMPOTENT_METHODS",
    "UNTYPED_TOOLS_ATTRIBUTE",
    "WRITE_METHODS",
    "CondensedTool",
    "Operation",
    "ServedOperation",
    "condensed_census",
    "group_operations",
    "needs_owner_approval",
    "operations_from_client",
    "operations_from_graphql",
    "operations_from_openapi",
    "operations_from_routes",
    "register_condensed_surface",
    "surface_annotations",
    "surface_census",
]

#: Tag stamped on every served condensed tool (the fleet's gate vocabulary).
GRANULAR_TAG = "granular"
#: Tag stamped on every served tool, held back from a default session view.
GATED_TAG = "gated"
#: Server attribute recording the served condensed surface census (R940.3).
CENSUS_ATTRIBUTE = "_condensed_surface_census"
#: Server attribute recording tools whose operations the spec does not type.
UNTYPED_TOOLS_ATTRIBUTE = "_untyped_operation_tools"

_READ_TOKENS = frozenset(
    {"get", "list", "search", "read", "fetch", "find", "query", "count", "ping"}
)


def surface_annotations(tool: CondensedTool) -> ToolAnnotations:
    """The tool annotations of one condensed tool, from its method set.

    ``readOnlyHint`` only when every method is GET or HEAD; ``destructiveHint``
    when DELETE is present; ``idempotentHint`` only when every method is
    idempotent (SCION-CONNECTOR-CONTROL-R940.2).
    """
    read_only = all(method in ("GET", "HEAD") for method in tool.methods)
    return ToolAnnotations(
        title=tool.resource.replace("_", " ").capitalize(),
        read_only_hint=read_only,
        destructive_hint=False if read_only else "DELETE" in tool.methods,
        idempotent_hint=all(method in IDEMPOTENT_METHODS for method in tool.methods),
        open_world_hint=True,
    )


def surface_census(
    operations: Sequence[Operation], tools: Sequence[CondensedTool]
) -> dict[str, Any]:
    """The census of one connector: both layers and the reachability map.

    Every upstream operation is reachable through exactly one
    (tool, method[, action]); a duplicate or an uncovered operation refuses
    with ``SURFACE_REACHABILITY`` naming each offender
    (SCION-CONNECTOR-CONTROL-R940.3).
    """
    names = [tool.name for tool in tools]
    if len(set(names)) != len(names):
        raise ValueError(
            "SURFACE_REACHABILITY: a tool name is served twice: "
            + ", ".join(sorted({n for n in names if names.count(n) > 1}))
        )
    served: dict[str, tuple[str, str, str | None]] = {}
    offenders: list[str] = []
    for tool in tools:
        for served_operation in tool.operations:
            operation_id = served_operation.operation.operation_id
            if operation_id in served:
                offenders.append(
                    f"{operation_id} is served by {served[operation_id][0]} "
                    f"and {tool.name}"
                )
            served[operation_id] = (
                tool.name,
                served_operation.operation.method,
                served_operation.action,
            )
    uncovered = sorted(
        operation.operation_id
        for operation in operations
        if operation.operation_id not in served
    )
    offenders += [f"{name} is served by no condensed tool" for name in uncovered]
    if offenders:
        raise ValueError("SURFACE_REACHABILITY: " + "; ".join(offenders))
    return {
        "operations": len(operations),
        "tools": len(tools),
        "reachability": {
            operation_id: {
                "tool": key[0],
                "method": key[1],
                "action": key[2],
            }
            for operation_id, key in sorted(served.items())
        },
    }


def condensed_census(mcp: Any) -> dict[str, Any]:
    """The served condensed surface census of a built server.

    A plain JSON-ready dict: for every served condensed tool, its resource
    name, its ``method`` enum, its ``action`` enum (when it has actions) and
    the layer-1 client methods the tool serves, each as
    ``(method, path, operation_id)``. A server that serves no condensed
    surface reports an empty census.
    """
    census = getattr(mcp, CENSUS_ATTRIBUTE, None)
    return dict(census) if isinstance(census, dict) else {}


def _approval_flags(manifest: list[dict[str, Any]] | None) -> dict[str, bool]:
    return {
        str(entry["method"]): bool(entry.get("owner_approval_required"))
        for entry in manifest or []
    }


def needs_owner_approval(name: str) -> bool:
    """Whether a merge or arm-merge write must carry the owner-approval flag.

    A write whose name holds the ``merge`` token must be flagged, unless it
    starts with ``cancel_`` or ``disable_`` (SCION-SCM-R003.3). This is the
    one rule of the flag: a connector declaration or a surface generator asks
    it which operations carry ``owner_approval_required`` instead of copying
    the rule.
    """
    if name.startswith(("cancel_", "disable_")):
        return False
    if "merge" not in name.casefold().split("_"):
        return False
    return name.split("_", 1)[0] not in _READ_TOKENS


def _check_approval_flags(
    operations: Sequence[Operation], approvals: dict[str, bool]
) -> None:
    for operation in operations:
        if operation.method in ("GET", "HEAD"):
            continue
        if needs_owner_approval(operation.operation_id) and not approvals.get(
            operation.operation_id
        ):
            raise ValueError(
                f"TOOL_APPROVAL_FLAG_MISSING: operation "
                f"{operation.operation_id!r}: merge or arm-merge methods must "
                "set owner_approval_required on their manifest entry"
            )


def _register_one(
    mcp: Any,
    tool: CondensedTool,
    *,
    client_cls: type,
    get_client: Any,
    result_coercer: Callable[[Any], Any] | None,
    instances: Any,
    approvals: dict[str, bool],
) -> str:
    """Register one condensed tool; return its name."""
    if tool.name in registered_tools(mcp):
        raise ValueError(f"condensed tool name collides: {tool.name!r}")
    plan = build_plan(tool.operations, client_cls, approval_of=approvals)
    controls = tool_controls(
        tool.operations,
        with_instance=instances is not None,
        approval_of=approvals,
    )
    tool_object = FunctionTool(
        fn=build_handler(
            plan,
            get_client=get_client,
            coercer=result_coercer,
            instances=instances,
        ),
        name=tool.name,
        description=tool_description(tool),
        parameters=tool_schema(tool, controls),
        tags={GRANULAR_TAG, GATED_TAG, tool.resource},
        annotations=surface_annotations(tool),
        meta={"owner_approval_required": True} if controls.approval else None,
    )
    mcp.add_tool(tool_object)
    return tool.name


def register_condensed_surface(
    mcp: Any,
    *,
    client_cls: type,
    get_client: Any,
    prefix: str,
    manifest: list[dict[str, Any]] | None = None,
    result_coercer: Callable[[Any], Any] | None = None,
    instances: Any = None,
) -> list[str]:
    """Serve the condensed surface of one connector's client class.

    One tool per resource with a ``method`` parameter, generated by
    :func:`group_operations` over the client's operations; the served server
    carries the census :func:`condensed_census` reads.

    Raises:
        ValueError: an operation's path is unknown
            (``CONNECTOR_OPERATION_PATH_MISSING``), the census finds a
            duplicate or uncovered operation (``SURFACE_REACHABILITY``), a
            merge write lacks the owner-approval flag
            (``TOOL_APPROVAL_FLAG_MISSING``), or a tool name collides.
    """
    operations = operations_from_client(client_cls, manifest)
    tools = group_operations(operations, prefix=prefix)
    surface_census(operations, tools)
    approvals = _approval_flags(manifest)
    _check_approval_flags(operations, approvals)
    names: list[str] = []
    untyped: set[str] = set(getattr(mcp, UNTYPED_TOOLS_ATTRIBUTE, set()))
    for tool in tools:
        name = _register_one(
            mcp,
            tool,
            client_cls=client_cls,
            get_client=get_client,
            result_coercer=result_coercer,
            instances=instances,
            approvals=approvals,
        )
        names.append(name)
        if any(is_untyped(s.operation) for s in tool.operations):
            untyped.add(name)
    setattr(mcp, UNTYPED_TOOLS_ATTRIBUTE, untyped)
    # A connector that serves more than one client class accumulates the census:
    # each registration merges its entries into the server's census.
    served = getattr(mcp, CENSUS_ATTRIBUTE, None)
    census = dict(served) if isinstance(served, dict) else {}
    census.update({tool.name: census_entry(tool) for tool in tools})
    setattr(mcp, CENSUS_ATTRIBUTE, census)
    return names
