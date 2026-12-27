"""The tools a README describes: read from the live connector, or from its client source (SCION-CONNECTOR-BUILDER-R047).

Both providers return the same records, and the effect always comes from the SDK's own
rules (`operation_annotations`, `operation_effect`), so the README written while the tree
is generated equals the README rendered from the running connector.
"""

from __future__ import annotations

import ast
import asyncio
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from .readme_render import ToolRecord

if TYPE_CHECKING:
    from scion_sdk.mcp.plain_types import PlainTable

__all__ = [
    "live_tools",
    "served_tools",
    "stated_identifiers",
    "static_api_tools",
    "static_operation_tool",
]

_VERB = re.compile(r"^(GET|HEAD|POST|PUT|PATCH|DELETE)\b")
_SAMPLE = {
    "int": 1,
    "integer": 1,
    "float": 1.0,
    "number": 1.0,
    "bool": True,
    "boolean": True,
}


def static_operation_tool(
    name: str,
    verb: str | None,
    summary: str,
    *,
    declared_destructive: bool = False,
    required: Sequence[tuple[str, str]] = (),
    prefix: str = "",
) -> ToolRecord:
    """One operation tool as the SDK serves it: the effect follows the verb."""
    # Needs the mcp extra; the command line itself loads without it.
    from scion_sdk.mcp.method_tools import operation_effect

    return ToolRecord(
        name=f"{prefix}_{name}" if prefix else name,
        summary=summary,
        effect=operation_effect(verb, declared_destructive=declared_destructive),
        required=tuple(arg for arg, _kind in required),
        sample=tuple((arg, _SAMPLE.get(kind, "example")) for arg, kind in required),
    )


def static_api_tools(api_source: str, prefix: str) -> list[ToolRecord]:
    """The tools of each public method of the `Api` class in `api_source`."""
    found = []
    for node in ast.parse(api_source).body:
        if not (isinstance(node, ast.ClassDef) and node.name == "Api"):
            continue
        for item in node.body:
            if not isinstance(item, ast.FunctionDef) or item.name.startswith("_"):
                continue
            doc = (ast.get_docstring(item) or "").splitlines()
            first = doc[0] if doc else item.name.replace("_", " ")
            match = _VERB.match(first)
            positional = item.args.args[1:]
            defaults = len(item.args.defaults)
            required = [
                (arg.arg, ast.unparse(arg.annotation) if arg.annotation else "str")
                for arg in positional[: len(positional) - defaults]
            ]
            found.append(
                static_operation_tool(
                    item.name,
                    match.group(1) if match else None,
                    first,
                    declared_destructive=any(
                        ast.unparse(d.func if isinstance(d, ast.Call) else d).endswith(
                            "destructive_operation"
                        )
                        for d in item.decorator_list
                    ),
                    required=required,
                    prefix=prefix,
                )
            )
    return found


def served_tools(package: str) -> list[Any]:
    """The tools the connector's own server lists.

    Builds the server in process; it makes no call to any upstream and needs no secret.
    """
    from fastmcp import Client

    from scion_sdk.connector import build_server

    _, server = build_server(package, command_args=[])

    async def listing() -> list[Any]:
        async with Client(server) as client:
            return list(await client.list_tools())

    return asyncio.run(listing())


def stated_identifiers(package: str) -> PlainTable:
    """The harmless identifiers by which the connector's own server masks its answers."""
    from scion_sdk.connector import build_server
    from scion_sdk.mcp.secret_redaction import plain_table_of

    _, server = build_server(package, command_args=[])
    return plain_table_of(server)


def live_tools(package: str) -> list[ToolRecord]:
    """The served tools, with the effect each declares."""
    records = []
    for tool in served_tools(package):
        meta = tool.meta or {}
        annotations = tool.annotations
        effect = meta.get("effect")
        if effect is None and annotations is not None:
            if annotations.readOnlyHint:
                effect = "read"
            elif annotations.destructiveHint:
                effect = "destructive"
        schema = getattr(tool, "input_schema", None) or {}
        properties = schema.get("properties", {})
        required = tuple(schema.get("required", ()))
        records.append(
            ToolRecord(
                name=tool.name,
                summary=(tool.description or "").splitlines()[0]
                if tool.description
                else tool.name,
                effect=effect,
                required=required,
                sample=tuple(
                    (
                        arg,
                        _SAMPLE.get(
                            str(properties.get(arg, {}).get("type")), "example"
                        ),
                    )
                    for arg in required
                ),
            )
        )
    return records
