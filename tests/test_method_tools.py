"""Per-client-method MCP tool derivation (SCION-CONNECTOR-CONTROL-R026)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.mcp.tool_surface import GRANULAR_TAG, registered_tools
from tests.demo_api_fixture import DemoApiUsers, get_client, get_client_async


class _ElicitationContext:
    def __init__(self, action: str) -> None:
        data = SimpleNamespace(confirmed=True) if action == "accept" else None
        self.request_context = SimpleNamespace(protocol_version="2025-11-25")
        self._result = SimpleNamespace(action=action, data=data)

    async def elicit(self, _message: str, response_type: Any) -> Any:
        return self._result


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026")
def test_registers_one_tool_per_public_method_with_domain_tags() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    names = register_method_tools(mcp, DemoApiUsers, get_client, prefix="demo")
    assert set(names) == {"demo_get_item", "demo_delete_item", "demo_list_users"}
    tools = registered_tools(mcp)
    assert {GRANULAR_TAG, "items"} <= tools["demo_get_item"].tags
    assert {GRANULAR_TAG, "users"} <= tools["demo_list_users"].tags


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026")
def test_base_infrastructure_method_is_excluded() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_method_tools(mcp, DemoApiUsers, get_client, prefix="demo")
    assert "demo_authenticate" not in registered_tools(mcp)


def test_no_doubled_prefix_when_method_already_carries_it() -> None:
    class PrefixedApi:
        def postiz_create_post(self) -> str:
            """Create a post."""
            return "ok"

    mcp: FastMCP[Any] = FastMCP("demo")
    names = register_method_tools(
        mcp, PrefixedApi, lambda: PrefixedApi(), prefix="postiz"
    )
    assert names == ["postiz_create_post"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026")
async def test_non_destructive_tool_dispatches_to_the_client() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_method_tools(mcp, DemoApiUsers, get_client, prefix="demo")
    async with Client(mcp) as client:
        result = await client.call_tool("demo_get_item", {"item_id": "abc"})
    assert json.loads(result.content[0].text) == {"id": "abc"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026")
async def test_destructive_tool_requires_confirmation() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_method_tools(mcp, DemoApiUsers, get_client, prefix="demo")
    tool = registered_tools(mcp)["demo_delete_item"]
    accepted = await tool.fn(item_id="x", ctx=_ElicitationContext("accept"))
    assert accepted == "x"
    declined = await tool.fn(item_id="x", ctx=_ElicitationContext("decline"))
    assert declined == {"cancelled": True, "operation": "delete_item"}
    unattended = await tool.fn(item_id="x", ctx=None)
    assert unattended == {"cancelled": True, "operation": "delete_item"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026")
async def test_async_get_client_is_awaited() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_method_tools(mcp, DemoApiUsers, get_client_async, prefix="demo")
    async with Client(mcp) as client:
        result = await client.call_tool("demo_list_users", {})
    assert json.loads(result.content[0].text) == ["u1"]


@pytest.mark.parametrize("prefix", ["demo"])
def test_returns_names_for_every_public_method(prefix: str) -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    names = register_method_tools(mcp, DemoApiUsers, get_client, prefix=prefix)
    assert len(names) == 3


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R988")
async def test_a_post_that_only_reads_is_declared_with_its_vendor_source() -> None:
    class Search:
        def delete_history_search(self, query: str) -> dict[str, str]:
            """Search the deletion history.

            POST /history/search
            """
            return {"found": query}

    def build(**entry: Any) -> FastMCP[Any]:
        server: FastMCP[Any] = FastMCP("reads")
        manifest = [{"method": "delete_history_search", "http": "POST", **entry}]
        register_method_tools(
            server, Search, Search, prefix="x", manifest=[manifest[0]]
        )
        return server

    server = build(read_operation="https://vendor.example/api#search")
    async with Client(server) as client:
        (tool,) = await client.list_tools()
        answer = await client.call_tool(tool.name, {"query": "a"})
    assert tool.annotations is not None and tool.annotations.read_only_hint
    assert not tool.annotations.destructive_hint
    assert answer.data == {"found": "a"}
    for wrong in (
        {"read_operation": " "},
        {"read_operation": "doc", "owner_approval_required": True},
        {"read_operation": "doc", "destructive": True},
        {"read_operation": "doc", "http": "PUT"},
    ):
        with pytest.raises(ValueError, match="read_operation"):
            build(**wrong)
