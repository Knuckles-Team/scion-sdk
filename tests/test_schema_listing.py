"""An output schema keeps its references when it is large without them.

SCION-CONNECTOR-CONTROL-R999.17.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.tools.base import Tool

from scion_sdk.connector_builder.openapi_schema_budget import wire_tool
from scion_sdk.mcp.schema_listing import (
    MAX_INLINED_OUTPUT_BYTES,
    BoundedSchemas,
    listed_output_schema,
)
from scion_sdk.mcp.server import create_mcp_server

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.17")


def _schema(uses: int) -> dict[str, Any]:
    person = {"type": "object", "properties": {"mail": {"pattern": "x" * 2000}}}
    return {
        "type": "object",
        "properties": {f"p{n}": {"$ref": "#/$defs/Person"} for n in range(uses)},
        "$defs": {"Person": person},
    }


def test_the_bound_decides_and_a_small_schema_is_written_out() -> None:
    small, large = listed_output_schema(_schema(3)), listed_output_schema(_schema(60))
    assert "$ref" not in json.dumps(small) and "$defs" not in small
    assert large == _schema(60)
    assert len(json.dumps(large)) < MAX_INLINED_OUTPUT_BYTES


@pytest.mark.parametrize("uses", [1, 60])
def test_no_form_refers_to_another_document(uses: int) -> None:
    far = "http://upstream.example/schema.json"
    schema = _schema(uses)
    schema["$defs"]["Person"]["properties"]["far"] = {"$ref": far, "title": "Far"}
    schema["properties"]["default"] = {"anyOf": [{"$dynamicRef": f"{far}#a"}]}
    schema["properties"]["near"] = {"$ref": "file.json"}
    schema["properties"]["data"] = {"const": {"$ref": "a value"}}
    listed = listed_output_schema(schema)
    text = json.dumps(listed)
    assert ("#/$defs/Person" in text) is (uses == 60)
    assert far not in text and "file.json" not in text
    assert "Far" in text and listed["properties"]["data"] == {
        "const": {"$ref": "a value"}
    }


class _Listed(Tool):
    async def run(self, arguments: dict[str, Any]) -> Any:
        raise AssertionError("a listing calls no tool")


async def test_a_connector_server_lists_large_outputs_with_references() -> None:
    _, mcp, _ = create_mcp_server("demo", version="1.0.0", command_args=[])
    assert any(isinstance(each, BoundedSchemas) for each in mcp.middleware)
    tool = _Listed(name="big", parameters=_schema(60), output_schema=_schema(60))
    mcp.add_tool(tool)

    @mcp.resource("demo://{name}")
    def one(name: str) -> str:
        return name

    async with Client(mcp) as client:
        (listed,) = [t for t in await client.list_tools() if t.name == "big"]
        templates = await client.list_resource_templates()
    assert "$ref" not in json.dumps(listed.input_schema)
    assert listed.output_schema == _schema(60)
    assert wire_tool(tool.to_mcp_tool())["outputSchema"] == _schema(60)
    assert "demo://{name}" in [t.uri_template for t in templates]
