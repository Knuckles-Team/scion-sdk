"""The surviving per-operation coverage of the condensed MCP surface.

SCION-CONNECTOR-CONTROL-R026.2 keeps live: a keyword-named parameter keeps
its wire name in the tool schema while the client method receives the
Python-safe name. The rest of this file covers the parts of the per-operation
surface the condensed surface (R941) still owns: the manifest schema path,
the untyped ``params_json`` fallback, result coercion, verb inference and the
name-collision refusal of the served surface.
"""

from __future__ import annotations

import inspect
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel

from scion_sdk.mcp._condensed_group import CondensedTool
from scion_sdk.mcp._method_introspect import operation_verb
from scion_sdk.mcp._method_invoke import jsonable_result
from scion_sdk.mcp.condensed_surface import (
    GATED_TAG,
    GRANULAR_TAG,
    UNTYPED_TOOLS_ATTRIBUTE,
    register_condensed_surface,
    surface_annotations,
)
from scion_sdk.mcp.tool_surface import (
    gated_tool_names,
    operation_prefix,
    register_tool_surface,
    registered_tools,
)


class SampleBase:
    def request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """Transport machinery, never a tool."""
        return {"method": method, "path": path, **kwargs}


class SampleApi(SampleBase):
    def get_widget(self, widget_id: str, expand: bool | None = None) -> Any:
        """Fetch one widget."""
        return self.request("GET", f"/widgets/{widget_id}", expand=expand)

    def create_widget(self, name: str, body: dict[str, Any] | None = None) -> Any:
        """Create a widget."""
        return self.request("POST", "/widgets", name=name, body=body)

    def replace_widget(self, widget_id: str, body: dict[str, Any]) -> Any:
        """Replace a widget."""
        return self.request("PUT", f"/widgets/{widget_id}", body=body)

    def delete_widget(self, widget_id: str) -> Any:
        """Delete a widget."""
        return self.request("DELETE", f"/widgets/{widget_id}")


class SearchModel(BaseModel):
    query: str
    limit: int = 10


class ModelledApi:
    def search_widgets(self, **kwargs: Any) -> Any:
        """Search widgets.

        GET /widgets/search
        """
        model = SearchModel(**kwargs)
        return model.model_dump()

    def patch_widget(self, **kwargs: Any) -> Any:
        """Patch a widget."""
        return dict(kwargs)


WIDGET_MANIFEST = [
    {"method": "get_widget", "http": "GET", "path": "/widgets/{widget_id}"},
    {"method": "create_widget", "http": "POST", "path": "/widgets"},
    {"method": "replace_widget", "http": "PUT", "path": "/widgets/{widget_id}"},
    {"method": "delete_widget", "http": "DELETE", "path": "/widgets/{widget_id}"},
]


def register_sample_tools(mcp: FastMCP[Any]) -> None:
    @mcp.tool()
    def sample_ingest(limit: int = 5) -> int:
        """Not a client-method wrapper."""
        return limit


async def _listed(mcp: FastMCP[Any]) -> dict[str, Any]:
    async with Client(mcp) as client:
        return {tool.name: tool for tool in await client.list_tools()}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026.2")
async def test_keyword_field_is_exposed_under_its_wire_name() -> None:
    class LogsApi:
        def search_logs(self, **kwargs: Any) -> dict[str, Any]:
            """Search logs."""
            return dict(kwargs)

    manifest = [
        {
            "method": "search_logs",
            "http": "POST",
            "path": "/logs/search",
            "summary": "Search logs.",
            "parameters": [
                {
                    "name": "from",
                    "python_name": "from_",
                    "in": "query",
                    "schema": {"type": "integer"},
                },
                {
                    "name": "in",
                    "python_name": "in_",
                    "in": "query",
                    "required": True,
                    "schema": {"type": "string"},
                },
            ],
        }
    ]
    mcp: FastMCP[Any] = FastMCP("logs")
    register_condensed_surface(
        mcp, client_cls=LogsApi, get_client=LogsApi, prefix="logs", manifest=manifest
    )
    tools = await _listed(mcp)
    assert set(tools) == {"logs_search"}
    served = registered_tools(mcp)["logs_search"]
    assert {GRANULAR_TAG, GATED_TAG, "search"} <= set(served.tags)
    branch = tools["logs_search"].input_schema["oneOf"][0]
    assert set(branch["properties"]) >= {"method", "from", "in"}
    assert branch["properties"]["from"]["type"] == "integer"
    assert branch["required"] == ["method", "in"]
    async with Client(mcp) as client:
        result = await client.call_tool(
            "logs_search", {"method": "POST", "from": 3, "in": "team", "confirm": True}
        )
    # The client receives the Python-safe names declared as python_name.
    assert result.data == {"from_": 3, "in_": "team"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941")
async def test_manifest_supplies_schema_name_description_and_verb() -> None:
    manifest = [
        {
            "method": "search_widgets",
            "http": "GET",
            "path": "/widgets/search",
            "parameters": [
                {
                    "name": "query",
                    "in": "query",
                    "required": True,
                    "schema": {"type": "string"},
                },
            ],
        },
        {
            "method": "patch_widget",
            "http": "PATCH",
            "path": "/widgets/{widgetId}",
            "summary": "Patch a widget.",
            "parameters": [
                {
                    "name": "widgetId",
                    "in": "path",
                    "required": True,
                    "schema": {"type": "string"},
                },
                {"name": "dryRun", "in": "query", "schema": {"type": "boolean"}},
            ],
            "requestBody": {"schema": {"type": "object"}, "required": True},
        },
    ]
    mcp: FastMCP[Any] = FastMCP("sample")
    names = register_condensed_surface(
        mcp,
        client_cls=ModelledApi,
        get_client=ModelledApi,
        prefix="sample",
        manifest=manifest,
    )
    assert set(names) == {"sample_widgets", "sample_widgets_search"}
    tools = await _listed(mcp)
    patch = tools["sample_widgets"]
    assert "Patch a widget." in patch.description
    patch_branch = patch.input_schema["oneOf"][0]
    # The schema shows the wire names; the dispatch maps them to python names.
    assert patch_branch["required"] == ["method", "widgetId", "body"]
    assert patch_branch["properties"]["widgetId"] == {"type": "string"}
    assert patch_branch["properties"]["dryRun"] == {"type": "boolean"}
    assert patch_branch["properties"]["body"] == {"type": "object"}
    assert patch.annotations.read_only_hint is False
    assert patch.annotations.idempotent_hint is False
    # A write branch advertises the destructive-ops controls.
    assert "confirm" in patch_branch["properties"]
    assert "dry_run" in patch_branch["properties"]
    search = tools["sample_widgets_search"]
    search_branch = search.input_schema["oneOf"][0]
    assert search_branch["required"] == ["method", "query"]
    assert search.annotations.read_only_hint is True
    assert search.annotations.idempotent_hint is True
    assert "confirm" not in search_branch["properties"]
    async with Client(mcp) as client:
        result = await client.call_tool(
            "sample_widgets_search", {"method": "GET", "query": "q"}
        )
    assert result.data == {"query": "q", "limit": 10}


class PingApi:
    def ping(self) -> dict[str, str]:
        """Ping the service.

        GET /health
        """
        return {"status": "ok"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941")
async def test_an_untyped_operation_keeps_only_its_branch_fallback() -> None:
    mcp: FastMCP[Any] = FastMCP("sample")
    register_condensed_surface(
        mcp, client_cls=PingApi, get_client=PingApi, prefix="sample"
    )
    # The operation types nothing: the tool is recorded untyped.
    assert getattr(mcp, UNTYPED_TOOLS_ATTRIBUTE) == {"sample_health"}
    tool = (await _listed(mcp))["sample_health"]
    branch = tool.input_schema["oneOf"][0]
    assert branch["properties"]["params_json"]["type"] == "string"
    async with Client(mcp) as client:
        result = await client.call_tool(
            "sample_health", {"method": "GET", "params_json": "{}"}
        )
    assert result.data == {"status": "ok"}


def test_name_collision_and_malformed_manifest_fail() -> None:
    mcp: FastMCP[Any] = FastMCP("sample")
    register_condensed_surface(
        mcp,
        client_cls=SampleApi,
        get_client=SampleApi,
        prefix="sample",
        manifest=WIDGET_MANIFEST,
    )
    with pytest.raises(ValueError, match="collides"):
        register_condensed_surface(
            mcp,
            client_cls=SampleApi,
            get_client=SampleApi,
            prefix="sample",
            manifest=WIDGET_MANIFEST,
        )
    with pytest.raises(ValueError, match="method"):
        register_condensed_surface(
            FastMCP("x"),
            client_cls=SampleApi,
            get_client=SampleApi,
            prefix="s",
            manifest=[{}],
        )
    with pytest.raises(ValueError, match="duplicate"):
        register_condensed_surface(
            FastMCP("x"),
            client_cls=SampleApi,
            get_client=SampleApi,
            prefix="s",
            manifest=[
                {"method": "get_widget", "http": "GET", "path": "/widgets"},
                {"method": "get_widget"},
            ],
        )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.5")
async def test_registrars_alone_are_the_surface_without_a_client() -> None:
    mcp: FastMCP[Any] = FastMCP("sample")
    register_tool_surface(mcp, service="sample-mcp", registrars=[register_sample_tools])
    assert set(await _listed(mcp)) == {"sample_ingest"}
    assert gated_tool_names(mcp) == {"sample_ingest"}


def test_verb_and_name_classification() -> None:
    # The verb comes from the manifest, an attribute, the docstring or the body.
    assert operation_verb(SampleApi.get_widget) == "GET"
    assert operation_verb(ModelledApi.search_widgets) == "GET"
    assert operation_verb(ModelledApi.patch_widget) is None
    assert operation_verb(ModelledApi.patch_widget, {"http": "delete"}) == "DELETE"
    assert operation_prefix("home-assistant-agent") == "home_assistant"
    assert operation_prefix("jellyfin-mcp") == "jellyfin"
    assert operation_prefix("x", "custom") == "custom"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.2")
def test_annotations_follow_the_method_set() -> None:
    listed = surface_annotations(
        CondensedTool(
            name="sample_things",
            resource="things",
            methods=("GET", "HEAD"),
            actions=(),
            operations=(),
        )
    )
    assert listed.read_only_hint is True
    assert listed.idempotent_hint is True
    removed = surface_annotations(
        CondensedTool(
            name="sample_thing",
            resource="thing",
            methods=("DELETE",),
            actions=(),
            operations=(),
        )
    )
    assert removed.read_only_hint is False
    assert removed.destructive_hint is True
    assert removed.idempotent_hint is True


def test_default_result_coercion_is_json_ready() -> None:
    class Model(BaseModel):
        a: int

    class Raw:
        status_code = 204

    assert jsonable_result(Model(a=1)) == {"a": 1}
    assert jsonable_result(b"\x00\xff") == "AP8="
    assert jsonable_result({"r": Raw()}) == {"r": {"status_code": 204}}
    assert jsonable_result(inspect) == str(inspect)
