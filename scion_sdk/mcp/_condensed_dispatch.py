"""Dispatch of a condensed MCP tool (SCION-CONNECTOR-CONTROL-R940.5).

A condensed tool calls only the layer-1 methods: the served handler resolves
the client, selects the layer-1 client method of the chosen operation and
calls it through the one invocation path
(:func:`scion_sdk.mcp._method_invoke._invoke`). The hand-written guard inside
the client method still runs — a generated tool can never route around it —
and every write method (POST, PUT, PATCH, DELETE) or declared destructive
operation passes the one destructive-ops mechanism whatever the annotations
say.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from fastmcp import Context
from fastmcp.server.dependencies import transform_context_annotations

from scion_sdk.mcp._condensed_group import ServedOperation
from scion_sdk.mcp._condensed_model import (
    WRITE_METHODS,
    body_name,
    is_untyped,
    parameter_names,
)
from scion_sdk.mcp._method_invoke import _invoke, jsonable_result
from scion_sdk.mcp.action_dispatch import is_destructive_action, parse_json_object
from scion_sdk.mcp.destructive import is_declared_destructive

__all__ = ["DispatchPlan", "build_handler", "build_plan", "select_operation"]

#: Control arguments of every condensed call; never operation parameters.
CONTROL_ARGUMENTS = frozenset(
    {"method", "action", "confirm", "approval_ref", "instance", "dry_run", "dryRun"}
)


@dataclass(frozen=True)
class _Entry:
    """One served operation with its dispatch facts."""

    served: ServedOperation
    destructive: bool
    approval_required: bool
    wire_to_client: Mapping[str, str]
    required: frozenset[str]
    untyped: bool


DispatchPlan = tuple[_Entry, ...]


def _wire_map(served: ServedOperation) -> dict[str, str]:
    """``{wire name: client parameter name}`` of one operation."""
    mapping = {
        wire: client
        for wire, client in map(parameter_names, served.operation.parameters)
    }
    if served.operation.body is not None:
        key = body_name(served.operation.body)
        mapping[key] = key
    return mapping


def _required_wires(served: ServedOperation) -> frozenset[str]:
    """The wire names the operation requires."""
    required: set[str] = set()
    for param in served.operation.parameters:
        if param.get("required"):
            wire, _ = parameter_names(param)
            required.add(wire)
    if served.operation.body is not None and served.operation.body.get("required"):
        required.add(body_name(served.operation.body))
    return frozenset(required)


def build_plan(
    operations: tuple[ServedOperation, ...],
    client_cls: type,
    *,
    approval_of: Mapping[str, bool] | None = None,
) -> DispatchPlan:
    """The dispatch plan of one tool: one entry per served operation."""
    approvals = approval_of or {}
    return tuple(
        _Entry(
            served,
            destructive=_destructive(
                served, getattr(client_cls, served.operation.operation_id)
            ),
            approval_required=approvals.get(served.operation.operation_id, False),
            wire_to_client=_wire_map(served),
            required=_required_wires(served),
            untyped=is_untyped(served.operation),
        )
        for served in operations
    )


def _destructive(served: ServedOperation, method: Callable[..., Any]) -> bool:
    """Writes and declared destructive operations, whatever the annotations."""
    if served.operation.method in WRITE_METHODS:
        return True
    if is_declared_destructive(method):
        return True
    return is_destructive_action(served.operation.operation_id)


def select_operation(
    plan: DispatchPlan, method: Any, action: Any, arguments: Mapping[str, Any]
) -> _Entry:
    """The entry the call selects, or the refusal that names the offenders.

    With several operations behind one (method, action) — a collection and
    its item, say — the call's arguments pick the most specific operation
    whose required parameters they carry; a tie refuses.
    """
    if not isinstance(method, str) or not method:
        raise ValueError("a condensed tool call must name its method")
    candidates = [
        entry
        for entry in plan
        if entry.served.operation.method == method
        and entry.served.action == (action if isinstance(action, str) else None)
    ]
    if not candidates:
        raise ValueError(_unknown(method, action, plan))
    if len(candidates) == 1:
        return candidates[0]
    matching = [
        entry
        for entry in candidates
        if all(name in arguments for name in entry.required)
    ]
    if not matching:
        raise ValueError(
            f"no operation of this tool matches the given arguments for "
            f"method {method!r}"
        )
    depth = max(len(entry.required) for entry in matching)
    best = [entry for entry in matching if len(entry.required) == depth]
    if len(best) > 1:
        raise ValueError(
            f"ambiguous operation for method {method!r}: the arguments match "
            f"more than one served operation"
        )
    return best[0]


def _unknown(method: Any, action: Any, plan: DispatchPlan) -> str:
    served = ", ".join(
        sorted(
            f"{entry.served.operation.method}"
            + (f"/{entry.served.action}" if entry.served.action else "")
            for entry in plan
        )
    )
    return f"unknown method/action {method!r}/{action!r}; this tool serves {served}"


def _operation_kwargs(entry: _Entry, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """The call's operation arguments, under their client names; undeclared refuses."""
    kwargs: dict[str, Any] = {}
    for name, value in arguments.items():
        if name in entry.wire_to_client:
            if value is not None:
                kwargs[entry.wire_to_client[name]] = value
        elif entry.untyped and name == "params_json":
            continue
        elif name not in CONTROL_ARGUMENTS:
            raise ValueError(
                f"unexpected argument {name!r}: this operation does not declare it"
            )
    if entry.untyped:
        extra = parse_json_object(arguments.get("params_json"))
        kwargs.update({k: v for k, v in extra.items() if v is not None})
    return kwargs


def build_handler(
    plan: DispatchPlan,
    *,
    get_client: Any,
    coercer: Callable[[Any], Any] | None = None,
    instances: Any = None,
) -> Callable[..., Any]:
    """The served handler of one condensed tool."""
    resolve = coercer or jsonable_result

    async def handler(ctx: Context | None = None, **arguments: Any) -> Any:
        method = arguments.pop("method", None)
        action = arguments.pop("action", None)
        confirm = bool(arguments.pop("confirm", False))
        approval_ref = arguments.pop("approval_ref", None)
        instance = arguments.pop("instance", None)
        dry_run = arguments.pop("dry_run", None)
        preview = dry_run is True or arguments.pop("dryRun", None) is True
        entry = select_operation(plan, method, action, arguments)
        kwargs = _operation_kwargs(entry, arguments)
        if preview:
            kwargs["dry_run"] = True
        return await _invoke(
            entry.served.operation.operation_id,
            get_client,
            kwargs=kwargs,
            ctx=ctx,
            destructive=entry.destructive,
            coercer=resolve,
            confirm=confirm,
            instance=instance,
            instances=instances,
            approval_ref=approval_ref,
            approval_required=entry.approval_required,
        )

    # A tool built with an explicit schema never passes through fastmcp's
    # function parsing, so the context annotation is transformed here with
    # fastmcp's own registration-time step: ``ctx`` arrives as the live
    # ``Context`` (or ``None`` off a request) and is kept out of the schema.
    return transform_context_annotations(handler)
