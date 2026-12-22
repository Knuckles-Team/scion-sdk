"""An argument error names the argument and the kind of fault, never a given value.

The framework's validation error repeats what was sent, in the answer, the log
and the trace, so a password given to a tool comes back whole. Every served tool
is wrapped here, where the error arises, inside the request's span.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from functools import wraps
from typing import Any

from fastmcp.exceptions import ToolError, ValidationError
from fastmcp.server.transforms import GetToolNext, Transform
from fastmcp.tools import Tool
from fastmcp.utilities.versions import VersionSpec
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError as PydanticValidationError

__all__ = ["SafeArgumentErrors"]

#: An argument name the schema does not know may itself be a value.
_NAME_LENGTH = 16
_FAULT_LIMIT = 10
_UNKNOWN = frozenset(
    {"unexpected_keyword_argument", "unexpected_positional_argument", "extra_forbidden"}
)
_RANGE = ("greater_than", "less_than", "too_long", "too_short", "multiple_of")
_LIMITS = (
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "multipleOf",
    "pattern",
    "format",
)


class SafeArgumentErrors(Transform):
    """Serve every tool with validation errors that hold no given value."""

    async def get_tool(
        self, name: str, call_next: GetToolNext, *, version: VersionSpec | None = None
    ) -> Tool | None:
        tool = await call_next(name, version=version)
        return None if tool is None else _guarded(tool)


def _guarded(tool: Tool) -> Tool:
    run = tool._run

    @wraps(run)
    async def safe_run(arguments: dict[str, Any]) -> Any:
        try:
            return await run(arguments)
        except Exception as error:
            safe = _without_values(tool, error)
            if safe is None:
                raise
        # Raised outside the handler: the error that holds the values is not
        # kept as cause or context, so no traceback can print it.
        raise safe

    copy = tool.model_copy()
    object.__setattr__(copy, "_run", safe_run)
    return copy


def _chain(error: BaseException) -> list[BaseException]:
    found: list[BaseException] = []
    pending: list[BaseException | None] = [error]
    while pending:
        each = pending.pop()
        if each is not None and all(each is not seen for seen in found):
            found.append(each)
            pending += [each.__cause__, each.__context__]
    return found


def _without_values(tool: Tool, error: Exception) -> Exception | None:
    """``error`` rewritten when a validation error is in it, else ``None``."""
    chain = _chain(error)
    invalid = next((e for e in chain if isinstance(e, PydanticValidationError)), None)
    if invalid is None:
        return None
    # FastMCP raises its own ValidationError only for the arguments of a call.
    of_arguments = isinstance(error, ValidationError)
    head = (
        f"Invalid arguments for tool {tool.name!r}"
        if of_arguments
        else f"Tool {tool.name!r} could not read a value"
    )
    faults = _faults(tool.parameters, invalid, of_arguments)
    message = f"{head}: {'; '.join(faults)}"
    if of_arguments:
        safe: Exception = ValidationError(message, log_level=logging.WARNING)
        # The error handling reads the class of the cause: a caller's mistake.
        safe.__cause__ = ValueError(message)
        return safe
    if isinstance(error, MCPError):
        return MCPError(error.error.code, message, _reason(error.error.data))
    safe = ToolError(message)
    safe.__suppress_context__ = True
    return safe


def _reason(data: Any) -> dict[str, str] | None:
    reason = data.get("reason") if isinstance(data, Mapping) else None
    return {"reason": reason} if isinstance(reason, str) else None


def _faults(
    schema: Mapping[str, Any], invalid: PydanticValidationError, of_arguments: bool
) -> list[str]:
    declared = _declared_names(schema)
    details = invalid.errors(
        include_url=False, include_context=False, include_input=False
    )
    lines: list[str] = []
    for detail in details[:_FAULT_LIMIT]:
        kind, location = detail["type"], detail["loc"]
        unknown = kind in _UNKNOWN
        path = [
            str(part) if isinstance(part, int) or part in declared else "*"
            for part in (location[:-1] if unknown else location)
        ]
        if unknown and location:
            path.append(_short(location[-1]))
        line = f"{'.'.join(path) or 'arguments'}: {_fault(kind)}"
        expected = "" if unknown or not of_arguments else _expected(schema, location)
        lines.append(f"{line}, expected {expected}" if expected else line)
    if len(details) > _FAULT_LIMIT:
        lines.append(f"and {len(details) - _FAULT_LIMIT} more")
    return lines


def _short(name: object) -> str:
    text = re.sub(r"[^A-Za-z0-9_.-]", "?", str(name))
    return text if len(text) <= _NAME_LENGTH else f"{text[:_NAME_LENGTH]}..."


def _fault(kind: str) -> str:
    """The closed kind of fault; the framework's own type text is not passed on."""
    if kind.startswith("missing"):
        return "missing"
    if kind in _UNKNOWN:
        return "unknown argument"
    if kind in ("literal_error", "enum"):
        return "not in the allowed list"
    if any(part in kind for part in _RANGE) or kind.startswith("string_too"):
        return "out of range"
    if kind.endswith(("_type", "_parsing")):
        return "wrong type"
    return "invalid value"


def _declared_names(node: object) -> set[str]:
    """Every property name the schema declares, at any depth."""
    names: set[str] = set()
    if isinstance(node, Mapping):
        properties = node.get("properties")
        if isinstance(properties, Mapping):
            names.update(str(key) for key in properties)
        for value in node.values():
            names |= _declared_names(value)
    elif isinstance(node, list):
        for value in node:
            names |= _declared_names(value)
    return names


def _branches(schema: Mapping[str, Any], node: Any) -> list[Mapping[str, Any]]:
    """``node`` with its reference followed and its alternatives spread out."""
    if not isinstance(node, Mapping):
        return []
    if "$ref" in node:
        name = str(node["$ref"]).rsplit("/", 1)[-1]
        return _branches(schema, schema.get("$defs", {}).get(name))
    options = node.get("anyOf") or node.get("oneOf")
    if options:
        return [each for option in options for each in _branches(schema, option)]
    return [node]


def _expected(schema: Mapping[str, Any], location: Sequence[int | str]) -> str:
    """What the schema expects at ``location``; only schema content is shown."""
    nodes = _branches(schema, schema)
    for part in location:
        children: list[Any] = []
        for node in nodes:
            if isinstance(part, int):
                children.append(node.get("items"))
            elif part in node.get("properties", {}):
                children.append(node["properties"][part])
            else:
                children.append(node.get("additionalProperties"))
        below = [each for child in children for each in _branches(schema, child)]
        # A part that names a union member is not a step into the schema.
        nodes = below or nodes
    words = [_describe(node) for node in nodes if node.get("type") != "null"]
    return " or ".join(dict.fromkeys(word for word in words if word))


def _describe(node: Mapping[str, Any]) -> str:
    if "enum" in node:
        return f"one of {list(node['enum'])}"
    if "const" in node:
        return f"one of {[node['const']]}"
    kind = str(node.get("type", ""))
    limits = ", ".join(f"{key} {node[key]}" for key in _LIMITS if key in node)
    return f"{kind} ({limits})" if kind and limits else kind
