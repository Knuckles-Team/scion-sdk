"""The input schema of a condensed MCP tool (SCION-CONNECTOR-CONTROL-R941.2).

The input schema is a discriminated union keyed by method (and action): one
branch per operation holding exactly the operation's own schema — its path,
query, header and body parameters — with ``additionalProperties: false``.
There is no ``params_json`` fallback where the spec types the operation; the
one fallback an untyped operation keeps is declared on its own branch.

The SDK control arguments (``method``, ``action``, the destructive-ops
``confirm`` and ``dry_run``, ``approval_ref`` and ``instance``) are the
transport of the call, never part of an operation's upstream schema; they are
advertised on every branch so a client that cannot elicit can confirm.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from scion_sdk.mcp._condensed_group import CondensedTool, ServedOperation
from scion_sdk.mcp._condensed_model import (
    Operation,
    body_name,
    is_untyped,
    parameter_names,
)
from scion_sdk.mcp._method_invoke import (
    _CONFIRM_DESCRIPTION,
    _INSTANCE_DESCRIPTION,
)

__all__ = ["ToolControls", "tool_controls", "tool_description", "tool_schema"]

_APPROVAL_DESCRIPTION = (
    "Owner approval receipt for this operation; required by every "
    "owner-approved operation of this tool."
)
_PREVIEW_DESCRIPTION = (
    "Preview this call without running it: a dry run changes nothing and "
    "needs no confirmation."
)


@dataclass(frozen=True)
class ToolControls:
    """The control arguments one tool advertises, as schema fragments."""

    confirm: bool = False
    dry_run: bool = False
    approval: bool = False
    instance: bool = False

    def fragments(self) -> dict[str, Any]:
        """The advertised control properties, in canonical order."""
        properties: dict[str, Any] = {}
        if self.confirm:
            properties["confirm"] = {
                "type": "boolean",
                "description": _CONFIRM_DESCRIPTION,
            }
        if self.dry_run:
            properties["dry_run"] = {
                "type": "boolean",
                "description": _PREVIEW_DESCRIPTION,
            }
        if self.approval:
            properties["approval_ref"] = {
                "type": ["string", "null"],
                "description": _APPROVAL_DESCRIPTION,
            }
        if self.instance:
            properties["instance"] = {
                "type": ["string", "null"],
                "description": _INSTANCE_DESCRIPTION,
            }
        return properties


def tool_controls(
    operations: tuple[ServedOperation, ...],
    *,
    with_instance: bool,
    approval_of: Mapping[str, bool] | None = None,
) -> ToolControls:
    """The controls of one tool: destructive ops carry confirm and preview."""
    destructive = any(
        served.operation.method in ("POST", "PUT", "PATCH", "DELETE")
        for served in operations
    )
    approvals = approval_of or {}
    return ToolControls(
        confirm=destructive,
        dry_run=destructive,
        approval=any(
            approvals.get(served.operation.operation_id) for served in operations
        ),
        instance=with_instance,
    )


def _param_schema(param: dict[str, Any]) -> dict[str, Any]:
    schema = param.get("schema")
    return dict(schema) if isinstance(schema, dict) else {"type": "string"}


def _operation_branch(
    operation: Operation,
    action: str | None,
    controls: ToolControls,
) -> dict[str, Any]:
    """One branch: the operation's own schema, keyed by method (and action).

    Every property shows the parameter's wire name (R026.2); the dispatch
    maps it to the client's ``python_name``.
    """
    properties: dict[str, Any] = {"method": {"const": operation.method}}
    required = ["method"]
    if action is not None:
        properties["action"] = {"const": action}
        required.append("action")
    properties.update(controls.fragments())
    for param in operation.parameters:
        wire, _ = parameter_names(param)
        properties[wire] = _param_schema(param)
        if param.get("required"):
            required.append(wire)
    if operation.body is not None:
        properties[body_name(operation.body)] = _body_schema(operation)
        if operation.body.get("required"):
            required.append(body_name(operation.body))
    if is_untyped(operation):
        properties["params_json"] = {
            "type": "string",
            "description": (
                "JSON object of arguments for this operation; the upstream "
                "spec types none of them."
            ),
        }
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _body_schema(operation: Operation) -> dict[str, Any]:
    schema = (operation.body or {}).get("schema")
    return dict(schema) if isinstance(schema, dict) else {"type": "object"}


def tool_schema(tool: CondensedTool, controls: ToolControls) -> dict[str, Any]:
    """The tool's input schema: the method (and action) enum over its branches."""
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "method": {
                "type": "string",
                "enum": list(tool.methods),
                "description": "The HTTP method of the operation to run.",
            }
        },
        "required": ["method"],
        "oneOf": [
            _operation_branch(served.operation, served.action, controls)
            for served in tool.operations
        ],
    }
    if tool.actions:
        schema["properties"]["action"] = {
            "type": "string",
            "enum": list(tool.actions),
            "description": "The sub-action to run; its method is implied.",
        }
    return schema


def tool_description(tool: CondensedTool) -> str:
    """The tool description: the resource's operations, in serve order."""
    lines = [f"Run one {tool.resource} operation by method."]
    for served in tool.operations:
        operation = served.operation
        label = f"{operation.method} {operation.path}"
        if served.action is not None:
            label += f" (action {served.action})"
        lines.append(
            f"- {label}: {operation.summary}" if operation.summary else f"- {label}"
        )
    return "\n".join(lines)
