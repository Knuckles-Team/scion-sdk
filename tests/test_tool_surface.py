"""The condensed, intent-gated tool surface entry point.

SCION-CONNECTOR-CONTROL-R941.6: the verbose 1:1 mode is retired. The
``Connector`` declaration and ``register_tool_surface`` hold no verbose
field, the per-operation registration module and the action splitter are
gone, and no environment mode selects the surface.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
from pathlib import Path
from typing import Any, Literal

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.connector import Connector
from scion_sdk.mcp.tool_surface import (
    GATED_TAG,
    GATED_TOOLS_ATTRIBUTE,
    GRANULAR_TAG,
    CondensedEntry,
    gated_tool_names,
    register_tool_surface,
    registered_tools,
)
from tests.demo_api_fixture import DemoApiUsers, get_client


def register_items_tools(mcp: FastMCP[Any]) -> None:
    @mcp.tool()
    def demo_items(
        action: Literal["get_item", "list_users"], params_json: str = "{}"
    ) -> str:
        """Condensed items tool."""
        return action


def register_free_tools(mcp: FastMCP[Any]) -> None:
    @mcp.tool()
    def demo_free(action: str, params_json: str = "{}") -> str:
        """Free-form action tool."""
        return action


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.6")
def test_the_retired_verbose_fields_are_gone() -> None:
    """The declaration and the surface hold no verbose field; the retired
    modules are gone; a declaration passing one fails at construction."""
    fields = set(Connector.__dataclass_fields__)
    retired_fields = {
        "verbose_targets",
        "verbose_register",
        "action_dispatch",
        "action_prefixes",
    }
    assert not fields & retired_fields
    params = inspect.signature(register_tool_surface).parameters
    assert not set(params) & retired_fields
    assert "action_providers" not in params
    for module in (
        "scion_sdk.mcp.method_tools",
        "scion_sdk.mcp.action_split",
        "scion_sdk.mcp._tool_surface_actions",
        "scion_sdk.certify.successor_parity",
    ):
        assert importlib.util.find_spec(module) is None, f"{module} still exists"
    with pytest.raises(TypeError):
        Connector(verbose_targets=())
    with pytest.raises(TypeError):
        Connector(action_dispatch=True)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941")
def test_the_condensed_surface_replaces_the_per_operation_surface() -> None:
    """``client_cls``/``get_client`` register one condensed tool per resource;
    the hand-written registrar tool is preserved exactly as registered."""

    def register_router_tools(mcp: FastMCP[Any]) -> None:
        @mcp.tool()
        def demo_router(action: Literal["get_item", "list_users"]) -> str:
            """Hand-written action-routed tool."""
            return action

    mcp: FastMCP[Any] = FastMCP("demo")
    register_tool_surface(
        mcp,
        service="demo-api",
        client_cls=DemoApiUsers,
        get_client=get_client,
        registrars=[register_router_tools],
        tool_prefix="demo",
    )
    names = set(registered_tools(mcp))
    # One tool per resource (items, users), not one per client method.
    assert names == {"demo_items", "demo_users", "demo_router"}
    router = registered_tools(mcp)["demo_router"]
    assert "action" in router.parameters["properties"]  # preserved whole
    assert gated_tool_names(mcp) == {"demo_items", "demo_users", "demo_router"}


def test_condensed_tools_always_register_gated() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    tags = register_tool_surface(
        mcp,
        service="demo-api",
        registrars=[register_items_tools],
    )
    assert tags == ["items"]
    assert gated_tool_names(mcp) == {"demo_items"}
    assert getattr(mcp, GATED_TOOLS_ATTRIBUTE) == {"demo_items"}
    tool = registered_tools(mcp)["demo_items"]
    assert {GRANULAR_TAG, GATED_TAG, "items"} <= tool.tags


def test_tools_module_auto_discovery_and_toggle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    module = SimpleNamespace(
        register_items_tools=register_items_tools,
        register_tool_surface=register_tool_surface,
    )
    mcp: FastMCP[Any] = FastMCP("demo")
    assert register_tool_surface(mcp, service="demo-api", tools_module=module) == [
        "items"
    ]

    monkeypatch.setenv("ITEMSTOOL", "false")
    other: FastMCP[Any] = FastMCP("demo")
    assert register_tool_surface(other, service="demo-api", tools_module=module) == []


def test_tool_registry_wins_over_registrars() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    registry: list[CondensedEntry] = [("items", "ITEMSTOOL", register_items_tools)]
    register_tool_surface(
        mcp,
        service="demo-api",
        tool_registry=registry,
        registrars=[register_free_tools],
    )
    names = set(registered_tools(mcp))
    assert "demo_items" in names
    assert "demo_free" not in names  # tool_registry wins over registrars


async def test_condensed_tool_is_callable() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    register_tool_surface(mcp, service="demo-api", registrars=[register_items_tools])
    async with Client(mcp) as client:
        result = await client.call_tool("demo_items", {"action": "get_item"})
    assert result.content[0].text == "get_item"


def test_invalid_surface_declarations() -> None:
    mcp: FastMCP[Any] = FastMCP("demo")
    with pytest.raises(ValueError):
        register_tool_surface(mcp, service="demo", registrars=[("items", "ITEMSTOOL")])
    with pytest.raises(ValueError):
        register_tool_surface(mcp, service="demo", registrars=["not callable"])


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.6")
def test_no_mode_parameter_or_environment_toggle() -> None:
    """No ``MCP_TOOL_MODE``/mode parameter or environment branch selects the surface.

    Registrar tools register gated; a repository-wide scan confirms no live
    reference to a mode toggle remains outside explanatory prose.
    """
    mcp: FastMCP[Any] = FastMCP("demo")
    tags = register_tool_surface(
        mcp, service="demo-api", registrars=[register_items_tools]
    )
    assert tags == ["items"]
    assert gated_tool_names(mcp) == {"demo_items"}
    assert "mode" not in inspect.signature(register_tool_surface).parameters

    root = Path(__file__).resolve().parents[1] / "scion_sdk"
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(
                node,
                ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
            )
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        for node in ast.walk(tree):
            # Prose may name the retired toggle; code must not read or define it.
            if isinstance(node, ast.Name):
                assert "MCP_TOOL_MODE" not in node.id, f"{path}:{node.lineno}"
                assert "tool_mode" not in node.id.lower() or "retired" in text.lower()
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
            ):
                assert "MCP_TOOL_MODE" not in node.value, f"{path}:{node.lineno}"
