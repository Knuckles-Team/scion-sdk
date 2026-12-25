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

from scion_sdk.mcp.listing_memo import ListingMemo

__all__ = ["MAX_INLINED_OUTPUT_BYTES", "BoundedSchemas", "listed_output_schema"]

#: An output schema that is larger with its references written out keeps them.
MAX_INLINED_OUTPUT_BYTES = 64 << 10


def listed_output_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """``schema`` with its references written out, or with them when that is large.

    In both forms a reference to another document is taken out: the schema can come
    from an upstream, and a client that follows it would fetch what the upstream says.
    """
    schema = _without_remote(schema)
    inlined = dereference_refs(schema)
    if len(json.dumps(inlined, separators=(",", ":"))) <= MAX_INLINED_OUTPUT_BYTES:
        return inlined
    return resolve_root_ref(schema)


class BoundedSchemas(Middleware):
    """What FastMCP's own middleware does, with a bound for output schemas."""

    def __init__(self) -> None:
        self._listed = ListingMemo(_listed)

    async def on_list_tools(self, context: Any, call_next: Any) -> Sequence[Any]:
        """The tools with their references written out, within the bound."""
        return [self._listed(tool) for tool in await call_next(context)]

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


_REFERENCES = frozenset({"$ref", "$dynamicRef", "$recursiveRef"})
#: Keywords that hold data, and keywords that hold schemas under free names.
_DATA = frozenset({"const", "default", "enum", "example", "examples"})
_NAMED = frozenset(
    {
        "$defs",
        "definitions",
        "dependencies",
        "dependentSchemas",
        "patternProperties",
        "properties",
    }
)


def _without_remote(node: Any) -> Any:
    """A copy of a schema without its references to other documents."""
    if isinstance(node, list):
        return [_without_remote(each) for each in node]
    if not isinstance(node, dict):
        return node
    kept = {}
    for key, value in node.items():
        if key in _REFERENCES and isinstance(value, str) and value[:1] != "#":
            continue
        if key in _DATA:
            kept[key] = value
        elif key in _NAMED and isinstance(value, dict):
            kept[key] = {name: _without_remote(each) for name, each in value.items()}
        else:
            kept[key] = _without_remote(value)
    return kept


def _refers(node: Any) -> bool:
    if isinstance(node, dict):
        return "$ref" in node or "$defs" in node or any(map(_refers, node.values()))
    return isinstance(node, list) and any(map(_refers, node))
