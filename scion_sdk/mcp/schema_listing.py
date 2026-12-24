"""List the schemas of a tool without letting one grow to many times its size.

FastMCP writes every ``$ref`` out in ``tools/list``, because some clients cannot
follow one in the schema of the arguments. An output schema that names a large object
in each of its variants then holds it again and again. One connector listed 8.3 MB of
output schemas for 2.4 MB of definitions, and its pack was over the size that the
engine takes (SCION-CONNECTOR-CONTROL-R999.17).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from fastmcp.server.middleware.middleware import Middleware
from fastmcp.utilities.json_schema import dereference_refs, resolve_root_ref

__all__ = ["MAX_INLINED_OUTPUT_BYTES", "BoundedSchemas", "listed_output_schema"]

#: An output schema that is larger with its references written out keeps them.
MAX_INLINED_OUTPUT_BYTES = 64 << 10


def listed_output_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """``schema`` with its references written out, or with them when that is large."""
    inlined = dereference_refs(schema)
    if len(json.dumps(inlined, separators=(",", ":"))) <= MAX_INLINED_OUTPUT_BYTES:
        return inlined
    return resolve_root_ref(schema)


class BoundedSchemas(Middleware):
    """What FastMCP's own middleware does, with a bound for output schemas."""

    async def on_list_tools(self, context: Any, call_next: Any) -> Sequence[Any]:
        """The tools with their references written out, within the bound."""
        return [_listed(tool) for tool in await call_next(context)]

    async def on_list_resource_templates(
        self, context: Any, call_next: Any
    ) -> Sequence[Any]:
        """The templates with their references written out."""
        return [
            template.model_copy(
                update={"parameters": dereference_refs(template.parameters)}
            )
            if _refers(template.parameters)
            else template
            for template in await call_next(context)
        ]


def _listed(tool: Any) -> Any:
    update = {}
    if _refers(tool.parameters):
        update["parameters"] = dereference_refs(tool.parameters)
    if tool.output_schema is not None and _refers(tool.output_schema):
        update["output_schema"] = listed_output_schema(tool.output_schema)
    return tool.model_copy(update=update) if update else tool


def _refers(node: Any) -> bool:
    if isinstance(node, dict):
        return "$ref" in node or "$defs" in node or any(map(_refers, node.values()))
    return isinstance(node, list) and any(map(_refers, node))
