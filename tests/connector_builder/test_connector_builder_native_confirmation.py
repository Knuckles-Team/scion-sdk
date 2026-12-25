"""A generated write runs with a redeemed approval, whatever the client answers."""

import asyncio

import httpx
import pytest
from test_connector_builder_openapi import document as document
from test_connector_builder_openapi import runtime as runtime

from scion_sdk.testing.approval import approved_call


@pytest.mark.parametrize("approved", [True, False])
@pytest.mark.parametrize("surface", ["direct", "search-proxy"])
def test_a_generated_write_needs_an_approval_and_not_an_answer(
    runtime, approved, surface
):
    from fastmcp import Client, FastMCP
    from fastmcp.exceptions import ToolError
    from mcp.shared.exceptions import MCPError

    requests, elicitations = [], []
    client = runtime.OpenApiClientBase(
        "https://provider.example",
        auth=httpx.Auth(),
        write_mode="read-write",
        transport=httpx.MockTransport(
            lambda request: (
                requests.append(request) or httpx.Response(200, json={"ok": True})
            )
        ),
    )
    server = FastMCP("Actual SDK confirmation")
    runtime.register_domain(server, "items", lambda: client)
    if surface == "search-proxy":
        runtime.configure_discovery(
            server,
            {
                "version": 1,
                "client": "confirmation-fixture",
                "discovery": "regex-search",
                **{
                    name: 64_000
                    for name in (
                        "max_input_schema_bytes",
                        "max_output_schema_bytes",
                        "max_tool_bytes",
                        "max_listing_bytes",
                        "max_search_result_bytes",
                    )
                },
            },
        )

    async def consent(message, response_type, params, context):
        elicitations.append(message)
        return {"confirmed": True}

    async def run():
        async with Client(server, elicitation_handler=consent, timeout=10) as native:
            assert native.protocol_version == "2026-07-28"
            arguments = {"path": {"id": "one"}}
            name = "delete_item"
            if surface == "search-proxy":
                name, arguments = "call_tool", {"name": name, "arguments": arguments}
            tools = {tool.name: tool for tool in await server.list_tools()}
            if surface == "direct":
                assert tools["delete_item"].annotations.destructive_hint is True
            if approved:
                with approved_call():
                    done = await native.call_tool(name, arguments)
                assert done.structured_content["data"] == {"ok": True}
            else:
                with pytest.raises((MCPError, ToolError), match="approval_required"):
                    await native.call_tool(name, arguments)
            assert elicitations == []
            assert len(requests) == int(approved)

    try:
        asyncio.run(run())
    finally:
        client.close()
