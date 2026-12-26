"""An entry of a tool table that names no served tool stops the start (R960.21)."""

from __future__ import annotations

import logging
import sys
import types
from collections.abc import Iterator
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.providers.aggregate import AggregateProvider
from fastmcp.server.providers.fastmcp_provider import FastMCPProvider
from fastmcp.server.transforms import ToolTransform
from fastmcp.tools.tool_transform import ToolTransformConfig
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.installed_packages import distributions_of
from scion_sdk.mcp.call_context import ToolContextMiddleware
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.declared_names import (
    ENTRY_NAMES_NO_TOOL,
    check_declared_names,
    own_tools,
    unserved_entries,
)
from scion_sdk.mcp.tool_surface import (
    register_action_tools,
    register_tool_surface,
    switched_off_registrars,
)
from scion_sdk.mcp.upstreams.declared import (
    open_prefixes,
    state_upstreams,
    upstream_provider,
)
from scion_sdk.mcp.visibility import VisibilityTransform
from scion_sdk.mcp.visibility_policy import VisibilityPolicy
from tests.test_effect_by_call import ALICE
from tests.test_tool_context_served import _As

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.21")
_HARMLESS = ToolAnnotations(readOnlyHint=False, destructiveHint=False)
_RAN: list[str] = []


@pytest.fixture
def tables() -> Iterator[types.ModuleType]:
    """The declarations of a package ``namedconn``."""
    package = types.ModuleType("namedconn")
    package.__path__ = []
    contracts = types.ModuleType("namedconn.connector_contracts")
    sys.modules |= {"namedconn": package, "namedconn.connector_contracts": contracts}
    _RAN.clear()
    yield contracts
    for name in ("namedconn", "namedconn.connector_contracts"):
        del sys.modules[name]


def _tool(server: FastMCP[Any], name: str) -> None:
    def tool() -> str:
        _RAN.append(name)
        return "ran"

    server.tool(tool, name=name, annotations=_HARMLESS, meta={"effect": "write"})


def _server() -> tuple[FastMCP[Any], DeclareToolEffects]:
    server: FastMCP[Any] = FastMCP("fixture")
    server.add_middleware(_As(ALICE))
    server.add_middleware(ToolContextMiddleware("fixture"))
    marks = DeclareToolEffects(package="namedconn")
    marks.serve(server)
    server.add_transform(marks)
    _tool(server, "n_tidy")
    return server, marks


@pytest.mark.parametrize(
    ("table", "entry"),
    [
        ("EFFECTS", "destructive"),
        ("EFFECTS", "not stated"),
        ("CONSEQUENCES", ["money"]),
        ("PLAIN_WRITES", "nothing is lost here"),
        ("SENSITIVE", ["logs"]),
        ("VERB_ARGUMENTS", {"verb": "part of the question"}),
    ],
)
def test_an_entry_with_a_typing_error_stops_the_start(tables, table, entry) -> None:
    setattr(tables, table, {"n_tydi": entry})
    server, _ = _server()
    with pytest.raises(
        ValueError, match=rf"{ENTRY_NAMES_NO_TOOL}: {table}\['n_tydi'\]"
    ):
        check_declared_names(server)
    setattr(tables, table, {"n_tidy": entry})
    check_declared_names(_server()[0])


async def test_a_served_start_is_refused_inside_a_running_loop(tables) -> None:
    from scion_sdk.mcp.server import create_mcp_server

    _, server, _ = create_mcp_server("fixture", version="1", command_args=[])
    marks = DeclareToolEffects({"gone": "destructive"})
    server.add_transform(marks)
    with pytest.raises(Exception, match="gone"):
        async with Client(server):
            pass


def test_a_mounted_tool_has_its_served_name(tables) -> None:
    inner: FastMCP[Any] = FastMCP("inner")
    _tool(inner, "wipe")
    server, _ = _server()
    server.mount(inner, namespace="sub")
    tables.EFFECTS = {"wipe": "destructive"}
    assert unserved_entries(server) == ["EFFECTS['wipe']"]
    tables.EFFECTS = {"sub_wipe": "destructive"}
    server, _ = _server()
    server.mount(inner, namespace="sub")
    assert unserved_entries(server) == []
    assert {tool.name for tool in own_tools(server)} == {"n_tidy", "sub_wipe"}


def test_the_name_that_a_later_rename_gives_reaches_no_tool(tables) -> None:
    tables.EFFECTS = {"n_wipe": "destructive"}
    server, _ = _server()
    server.add_transform(ToolTransform({"n_tidy": ToolTransformConfig(name="n_wipe")}))
    assert unserved_entries(server) == ["EFFECTS['n_wipe']"]


def test_a_tool_that_a_setting_hides_keeps_its_entry(tables) -> None:
    tables.EFFECTS = {"n_tidy": "destructive"}
    server: FastMCP[Any] = FastMCP("fixture")
    policy = VisibilityPolicy(disabled_names=("n_tidy",))
    server.add_transform(VisibilityTransform(policy))
    server.add_transform(DeclareToolEffects(package="namedconn"))
    _tool(server, "n_tidy")
    assert unserved_entries(server) == []


def _registrar(server: Any) -> None:
    _tool(server, "n_off")

    def n_do(action: str = "list") -> str:
        """Do it. Actions: list, wipe."""
        if action == "wipe":
            return "wiped"
        return "listed" if action == "list" else "unknown"

    server.tool(n_do)


def test_a_registrar_that_a_setting_switches_off_is_known(tables, monkeypatch) -> None:
    monkeypatch.setenv("OFFTOOL", "False")
    tables.EFFECTS = {"n_off": "destructive", "n_do_wipe": "destructive"}
    server, _ = _server()
    register_action_tools(server, [("off", "OFFTOOL", _registrar)])
    assert [name for name, _, _ in switched_off_registrars(server)] == ["OFFTOOL"]
    assert unserved_entries(server) == []
    tables.EFFECTS = {"n_off": "destructive", "n_of": "destructive"}
    server, _ = _server()
    register_tool_surface(
        server, service="n", tool_registry=[("off", "OFFTOOL", _registrar)]
    )
    assert unserved_entries(server) == ["EFFECTS['n_of']"]


def test_a_switched_off_registrar_that_fails_is_named_and_stops_nothing(
    tables, monkeypatch, caplog
) -> None:
    monkeypatch.setenv("OFFTOOL", "False")
    tables.EFFECTS = {"n_off": "destructive"}

    def broken(_: Any) -> None:
        raise ImportError("the extra is not installed")

    server, _ = _server()
    register_action_tools(server, [("off", "OFFTOOL", broken)])
    with caplog.at_level(logging.WARNING):
        assert unserved_entries(server) == []
    assert "OFFTOOL" in caplog.text and "n_off" in caplog.text


class _Decl:
    effective_namespace = "up"
    enabled = True
    declared_tools = None


@pytest.mark.parametrize("listed_first", [True, False])
async def test_a_wrong_entry_for_an_open_upstream_makes_its_tools_ask(
    tables, listed_first, caplog
) -> None:
    upstream: FastMCP[Any] = FastMCP("upstream")
    _tool(upstream, "wipe")

    @upstream.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def tidy() -> str:
        _RAN.append("tidy")
        return "ran"

    def served() -> FastMCP[Any]:
        server, _ = _server()
        aggregate = AggregateProvider()
        aggregate.add_provider(FastMCPProvider(upstream), namespace="up")
        server.add_provider(aggregate)
        state_upstreams(server, aggregate, [_Decl()])  # type: ignore[list-item]
        assert open_prefixes(server) == {"up_": True}
        assert upstream_provider(server) is aggregate
        return server

    async def call(server: FastMCP[Any], name: str) -> None:
        async with Client(server) as client:
            if listed_first:
                await client.list_tools()
            await client.call_tool(name, {})

    tables.EFFECTS = {"up_wipe": "destructive"}
    # Its own entry decides for one tool, and the other one keeps its hint.
    server = served()
    assert unserved_entries(server) == []
    await call(server, "up_tidy")
    with pytest.raises(MCPError, match="approval_required"):
        await call(served(), "up_wipe")
    assert _RAN == ["tidy"]
    tables.EFFECTS = {"up_wip": "destructive"}
    for name in ("up_wipe", "up_tidy"):
        with pytest.raises(MCPError, match="approval_required"):
            await call(served(), name)
    assert _RAN == ["tidy"] and "up_wip" in caplog.text


def test_the_installed_packages_are_read_once() -> None:
    assert distributions_of("fastmcp") == distributions_of("fastmcp") != ()
    assert distributions_of("no_such_package_here") == ()
