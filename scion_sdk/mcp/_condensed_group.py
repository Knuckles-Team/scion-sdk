"""The one deterministic grouping algorithm of the condensed MCP surface.

SCION-CONNECTOR-CONTROL-R941.2: :func:`group_operations` turns layer-1
operations into condensed tools with no environment mode, no randomness and
no clock — the same input spec always gives byte-identical tool names,
enums, schemas and annotations.

The written rule, with its tie-breakers:

1. Path normalization strips a leading literal segment shared by every path
   only while every path continues with another literal after it, so the API
   root never swallows a resource and no path is left starting with a
   parameter.
2. A collection path and its item path (``/projects``, ``/projects/{id}``)
   form one resource. A nested literal chain after an item parameter names
   the resource ``parent_child`` with the documented singularisation of the
   parent segment.
3. A literal segment after an item parameter is an ``action`` on the parent
   resource with the method implied when it has no descendant paths and
   every one of its operations is a write. Tie-breakers, in order: the
   operation tags (a leaf whose operations all carry a tag the parent
   resource's operations also carry is an action; the tie-breaker fires only
   when both sides carry tags, so an untagged side stays silent), then path
   order (the lexicographic order of the paths decides, and it orders every
   enum).
4. The tool name is ``<prefix>_<resource>``; the ``method`` parameter is an
   enum of exactly the resource's methods in the canonical order; the
   ``action`` enum is in path (lexicographic) order; the operations of a
   tool are ordered by method rank, then path, then action.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from scion_sdk.mcp._condensed_model import (
    CANONICAL_METHODS,
    WRITE_METHODS,
    Operation,
)
from scion_sdk.mcp._method_introspect import _tool_name

__all__ = [
    "CondensedTool",
    "ServedOperation",
    "group_operations",
    "singularize_segment",
]


@dataclass(frozen=True)
class ServedOperation:
    """One layer-1 operation a condensed tool serves, under its action."""

    operation: Operation
    action: str | None = None


@dataclass(frozen=True)
class CondensedTool:
    """One served condensed MCP tool: one resource, a method enum, actions."""

    name: str
    resource: str
    methods: tuple[str, ...]
    actions: tuple[str, ...]
    operations: tuple[ServedOperation, ...]


def singularize_segment(word: str) -> str:
    """The documented singularisation of a parent segment.

    ``ies`` becomes ``y``; an ``ss``, ``us`` or ``is`` ending is kept; a
    final ``s`` is dropped; any other form is kept unchanged.
    """
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("s"):
        return word[:-1]
    return word


def _is_param(segment: str) -> bool:
    return segment.startswith("{") and segment.endswith("}")


def _normalized_segments(paths: Sequence[str]) -> list[list[str]]:
    """Each path's segments after the guarded shared-prefix strip."""
    segments = [path.strip("/").split("/") for path in paths]
    while True:
        heads = {row[0] for row in segments if row}
        if len(heads) != 1:
            return segments
        head = heads.pop()
        continues_literal = all(
            len(row) > 1 and not _is_param(row[1]) for row in segments
        )
        if _is_param(head) or not continues_literal:
            return segments
        for row in segments:
            row.pop(0)


def _leaf_actions(
    operations: Sequence[Operation], segments: Sequence[Sequence[str]]
) -> dict[int, str]:
    """``operation index -> action`` for every action leaf (the written rule).

    A leaf is the last literal segment of a path whose previous segment is an
    item parameter, that has no descendant paths and whose operations are all
    writes. The tag tie-breaker refuses the action when the leaf's operations
    do not all carry a tag the parent resource's operations also carry.
    """
    by_path: dict[tuple[str, ...], list[int]] = {}
    for index, row in enumerate(segments):
        by_path.setdefault(tuple(row), []).append(index)
    leaves: dict[int, str] = {}
    for index, row in enumerate(segments):
        if not _leaf_candidate(operations, segments, by_path, index, row):
            continue
        leaves[index] = row[-1]
    return leaves


def _leaf_candidate(
    operations: Sequence[Operation],
    segments: Sequence[Sequence[str]],
    by_path: dict[tuple[str, ...], list[int]],
    index: int,
    row: Sequence[str],
) -> bool:
    """Whether operation ``index`` sits on an action leaf.

    A leaf is a literal segment after an item parameter (``/projects/{id}/
    archive``), the last literal of its path, with no descendant paths and
    only write operations. The tag tie-breaker refuses the action when the
    leaf's operations do not all carry a tag the parent's operations also
    carry.
    """
    if len(row) < 2 or not _is_param(row[-2]) or _is_param(row[-1]):
        return False
    prefix = tuple(row)
    if any(
        len(other) > len(prefix) and tuple(other[: len(prefix)]) == prefix
        for other in segments
    ):
        return False  # the leaf has descendant paths
    path_ops = [operations[i] for i in by_path[tuple(row)]]
    if not all(op.method in WRITE_METHODS for op in path_ops):
        return False
    return _tags_agree(operations, segments, row, path_ops)


def _tags_agree(
    operations: Sequence[Operation],
    segments: Sequence[Sequence[str]],
    row: Sequence[str],
    leaf_ops: Sequence[Operation],
) -> bool:
    """The tag tie-breaker: silent unless both sides carry tags.

    The parent's operations are every operation on a path prefix of the
    leaf's parent (the resource the leaf would nest under). A leaf whose
    operations all carry a tag the parent resource's operations also carry
    is an action; disjoint tags name a nested resource instead
    (SCION-CONNECTOR-CONTROL-R941.2). An untagged side keeps the
    tie-breaker silent.
    """
    parent = tuple(row[:-1])
    parent_tags = {
        tag
        for i, other in enumerate(segments)
        if len(other) < len(row) and tuple(other) == parent[: len(other)]
        for tag in operations[i].tags
    }
    leaf_tags = {tag for op in leaf_ops for tag in op.tags}
    if not parent_tags or not leaf_tags:
        return True  # an untagged side: the tie-breaker stays silent
    return all(set(op.tags) & parent_tags for op in leaf_ops)


def _resource_name(segments: Sequence[str]) -> str:
    """The resource name of a (possibly action-stripped) path."""
    literals = [segment for segment in segments if not _is_param(segment)]
    first_param = next(
        (i for i, segment in enumerate(segments) if _is_param(segment)), None
    )
    nested = first_param is not None and any(
        not _is_param(s) for s in segments[first_param + 1 :]
    )
    if nested:
        return singularize_segment(literals[0]) + "_" + "_".join(literals[1:])
    return "_".join(literals)


def _validate(operations: Sequence[Operation]) -> None:
    """Refuse an operation the model cannot serve, by name."""
    seen: set[str] = set()
    for operation in operations:
        if operation.method not in CANONICAL_METHODS:
            raise ValueError(
                f"unknown HTTP method {operation.method!r} for operation "
                f"{operation.operation_id!r}"
            )
        if not operation.path.startswith("/"):
            raise ValueError(
                f"operation {operation.operation_id!r} has no absolute path"
            )
        if operation.operation_id in seen:
            raise ValueError(f"duplicate operation id {operation.operation_id!r}")
        seen.add(operation.operation_id)


def group_operations(
    operations: Sequence[Operation], *, prefix: str
) -> list[CondensedTool]:
    """The condensed tools of ``operations``, named under ``prefix``.

    The one deterministic algorithm of R941.2: the same input gives
    byte-identical tool names, enums, schemas and annotations.
    """
    _validate(operations)
    segments = _normalized_segments([op.path for op in operations])
    leaves = _leaf_actions(operations, segments)
    buckets: dict[str, list[ServedOperation]] = {}
    for index, operation in enumerate(operations):
        action = leaves.get(index)
        row = segments[index][:-1] if action is not None else segments[index]
        buckets.setdefault(_resource_name(row), []).append(
            ServedOperation(operation, action)
        )
    return [
        _build_tool(name, entries, prefix) for name, entries in sorted(buckets.items())
    ]


def _build_tool(
    resource: str, entries: list[ServedOperation], prefix: str
) -> CondensedTool:
    """One condensed tool, ordered by method rank, then path, then action."""
    entries.sort(
        key=lambda served: (
            CANONICAL_METHODS.index(served.operation.method),
            served.operation.path,
            served.action or "",
        )
    )
    methods = tuple(
        method
        for method in CANONICAL_METHODS
        if any(served.operation.method == method for served in entries)
    )
    actions = tuple(sorted({s.action for s in entries if s.action}))
    return CondensedTool(
        name=_tool_name(resource, prefix),
        resource=resource,
        methods=methods,
        actions=actions,
        operations=tuple(entries),
    )


def operation_keys(tool: CondensedTool) -> list[tuple[str, str, str | None]]:
    """Every ``(tool, method, action)`` key the tool serves, in serve order."""
    return [(tool.name, s.operation.method, s.action) for s in tool.operations]


def census_entry(tool: CondensedTool) -> dict[str, Any]:
    """The served census record of one tool, JSON-ready (R941.3)."""
    return {
        "resource": tool.resource,
        "methods": list(tool.methods),
        "actions": list(tool.actions),
        "operations": [
            [s.operation.method, s.operation.path, s.operation.operation_id]
            for s in tool.operations
        ],
    }
