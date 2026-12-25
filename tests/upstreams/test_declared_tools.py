"""SCION-CONNECTOR-CONTROL-R914.14: an upstream whose tools the connector declares."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.providers import Provider
from fastmcp.tools import FunctionTool
from fastmcp.tools import Tool as ServedTool
from mcp_types import Tool
from upstream_fixtures import clean_upstream_env, fixture_decl, startup_marker

from scion_sdk.connector_lifecycle import LifecycleState
from scion_sdk.mcp.agent_groups import _served_tools
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.upstreams import (
    StatesTools,
    UpstreamDecl,
    attach_upstreams,
    declared_tools,
)
from scion_sdk.mcp.upstreams.declared import DeclaredProvider, state_tools
from scion_sdk.mcp.upstreams.health import UpstreamRegistry

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R914.14")

_NAMES = ("save", "read", "whoami", "compute")


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    clean_upstream_env(monkeypatch)


async def _listed(decl: UpstreamDecl) -> tuple[Tool, ...]:
    """What the running fixture lists, as a connector records it."""
    server: FastMCP[Any] = FastMCP("record")
    attach_upstreams(server, (decl.model_copy(update={"activation": "active"}),))
    async with Client(server) as client:
        tools = [t for t in await client.list_tools() if t.name.startswith("alpha_")]
    return tuple(
        Tool(
            name=t.name.removeprefix("alpha_"),
            description=t.description,
            input_schema=t.input_schema,
            output_schema=t.output_schema,
        )
        for t in tools
    )


def _dirs(tmp_path: Path) -> dict[str, Path]:
    made = {"data": tmp_path / "data", "out": tmp_path / "out"}
    for path in made.values():
        path.mkdir(exist_ok=True)
    return made


async def _settled(registry: Any) -> Any:
    async with asyncio.timeout(20):
        while registry.status("alpha").state is LifecycleState.UNCONFIGURED:
            await asyncio.sleep(0.02)
    return registry.status("alpha")


async def test_the_declared_list_is_served_at_once_and_calls_reach_the_upstream(
    tmp_path: Path,
) -> None:
    plain = fixture_decl("alpha", **_dirs(tmp_path))
    decl = plain.model_copy(update={"declared_tools": await _listed(plain)})
    server: FastMCP[Any] = FastMCP("declared")
    registry = attach_upstreams(server, (decl,))
    assert registry is not None
    async with Client(server) as client:
        listed = {t.name: t for t in await client.list_tools()}
        assert registry.status("alpha").last_ok_at is None, "the list waited"
        assert set(listed) == {f"alpha_{n}" for n in _NAMES} | {"registry_status"}
        assert listed["alpha_read"].meta["scion/upstream"]["namespace"] == "alpha"
        assert listed["alpha_read"].annotations.destructive_hint is True
        result = await client.call_tool("alpha_read", {"item": "x"})
        assert result.content[0].text == "read:x"
        status = await _settled(registry)
    assert status.state is LifecycleState.READY
    assert status.tool_count == len(_NAMES)


async def test_an_upstream_starts_by_itself(tmp_path: Path) -> None:
    dirs = _dirs(tmp_path)
    decl = fixture_decl(
        "alpha",
        **dirs,
        declared_tools=(Tool(name="read", input_schema={"type": "object"}),),
    )
    server: FastMCP[Any] = FastMCP("declared")
    registry = attach_upstreams(server, (decl,))
    async with Client(server):
        status = await _settled(registry)
    assert startup_marker(dirs["out"], "tools").exists()
    assert status.reason == "drifted", "the live list differs from the declared one"
    drift = registry.drift_report("alpha")
    assert set(drift.added) == {"save", "whoami", "compute"}


async def test_an_absent_upstream_keeps_its_tools_and_names_its_state(
    tmp_path: Path,
) -> None:
    decl = fixture_decl(
        "alpha",
        **_dirs(tmp_path),
        declared_tools=(Tool(name="read", input_schema={"type": "object"}),),
    ).model_copy(update={"command": str(tmp_path / "not-there")})
    server: FastMCP[Any] = FastMCP("declared")
    registry = attach_upstreams(server, (decl,))
    async with Client(server) as client:
        await _settled(registry)
        assert "alpha_read" in {t.name for t in await client.list_tools()}
        with pytest.raises(ToolError, match="UPSTREAM_SPAWN_FAILED"):
            await client.call_tool("alpha_read", {})
        (status,) = (await client.call_tool("registry_status", {})).data
    assert status["state"] == LifecycleState.BACKOFF.value
    assert status["last_error_code"] == "UPSTREAM_SPAWN_FAILED"


async def test_a_call_waits_for_a_starting_upstream_no_longer_than_the_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCION_UPSTREAMS_WARMUP_WAIT_S", "0.2")
    decl = fixture_decl(
        "alpha",
        **_dirs(tmp_path),
        declared_tools=(Tool(name="read", input_schema={"type": "object"}),),
    ).model_copy(
        update={"command": sys.executable, "args": ("-c", "import time; time.sleep(9)")}
    )
    server: FastMCP[Any] = FastMCP("declared")
    attach_upstreams(server, (decl,))
    async with Client(server) as client:
        async with asyncio.timeout(5):
            with pytest.raises(ToolError, match=r"UPSTREAM_WARMING.*was not sent"):
                await client.call_tool("alpha_read", {})


async def test_a_lazy_upstream_beside_it_keeps_its_activation(tmp_path: Path) -> None:
    dirs = _dirs(tmp_path)
    declared = fixture_decl(
        "alpha",
        **dirs,
        declared_tools=(Tool(name="read", input_schema={"type": "object"}),),
    )
    server: FastMCP[Any] = FastMCP("declared")
    attach_upstreams(server, (declared, fixture_decl("beta", **dirs)))
    async with Client(server) as client:
        names = {t.name for t in await client.list_tools()}
        assert "registry_activate" in names
        assert not any(n.startswith("beta_") for n in names)
        await client.call_tool("registry_activate", {"namespace": "beta"})
        assert "beta_read" in {t.name for t in await client.list_tools()}


async def test_a_tool_that_the_running_upstream_serves_otherwise_is_not_called(
    tmp_path: Path,
) -> None:
    dirs = _dirs(tmp_path)
    known = await _listed(fixture_decl("alpha", **dirs))
    other = {"type": "object", "properties": {"item": {"type": "integer"}}}
    declared = (
        *(
            t.model_copy(update={"input_schema": other}) if t.name == "read" else t
            for t in known
        ),
        Tool(name="gone", input_schema={"type": "object"}),
    )
    server: FastMCP[Any] = FastMCP("declared")
    registry = attach_upstreams(
        server, (fixture_decl("alpha", **dirs, declared_tools=declared),)
    )
    async with Client(server) as client:
        with pytest.raises(ToolError, match=r"UPSTREAM_TOOL_REMOVED.*gone.*not sent"):
            await client.call_tool("alpha_gone", {})
        with pytest.raises(ToolError, match=r"UPSTREAM_DRIFT_REFUSED.*read.*not sent"):
            await client.call_tool("alpha_read", {"item": 1})
        # The others are as declared, so they still run.
        assert await client.call_tool("alpha_whoami", {})
        assert {"alpha_gone", "alpha_read"} <= {
            t.name for t in await client.list_tools()
        }
    assert registry.status("alpha").reason == "drifted"
    report = registry.drift_report("alpha")
    assert (report.removed, report.changed) == (("gone",), ("read",))


async def test_a_changed_tool_of_an_upstream_for_each_principal_is_not_called(
    tmp_path: Path,
) -> None:
    dirs = _dirs(tmp_path)
    known = await _listed(fixture_decl("alpha", **dirs))
    other = {"type": "object", "properties": {"item": {"type": "integer"}}}
    declared = (
        *(
            t.model_copy(update={"input_schema": other}) if t.name == "read" else t
            for t in known
        ),
        Tool(name="gone", input_schema={"type": "object"}),
    )
    decl = fixture_decl(
        "alpha", **dirs, declared_tools=declared, pool_scope="principal"
    )
    server: FastMCP[Any] = FastMCP("declared")
    attach_upstreams(server, (decl,))
    async with Client(server) as client:
        with pytest.raises(ToolError, match=r"UPSTREAM_TOOL_REMOVED.*gone.*not sent"):
            await client.call_tool("alpha_gone", {})
        with pytest.raises(ToolError, match=r"UPSTREAM_DRIFT_REFUSED.*read.*not sent"):
            await client.call_tool("alpha_read", {"item": 1})
        assert await client.call_tool("alpha_whoami", {})


async def test_a_difference_beyond_the_reported_names_is_refused_too(
    tmp_path: Path,
) -> None:
    gone = [
        Tool(name=f"gone{n:03}", input_schema={"type": "object"}) for n in range(80)
    ]
    server: FastMCP[Any] = FastMCP("declared")
    registry = attach_upstreams(
        server, (fixture_decl("alpha", **_dirs(tmp_path), declared_tools=gone),)
    )
    async with Client(server) as client:
        with pytest.raises(ToolError, match="UPSTREAM_TOOL_REMOVED"):
            await client.call_tool("alpha_gone079", {})
    assert "gone079" not in registry.drift_report("alpha").removed


async def test_calls_at_once_start_the_upstream_once(tmp_path: Path) -> None:
    dirs = _dirs(tmp_path)
    known = await _listed(fixture_decl("alpha", **dirs))
    starts = tmp_path / "starts"
    decl = fixture_decl("alpha", **dirs, declared_tools=known)
    counted = (
        f"import runpy, sys; open({str(starts)!r}, 'a').write('x'); "
        f"sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    decl = decl.model_copy(update={"args": ("-c", counted, *decl.args)})
    server: FastMCP[Any] = FastMCP("declared")
    attach_upstreams(server, (decl,))
    async with Client(server) as client:
        await asyncio.gather(
            *(client.call_tool("alpha_read", {"item": str(n)}) for n in range(6))
        )
    assert starts.read_text() == "x"


def test_the_declared_tools_are_known_without_a_session(tmp_path: Path) -> None:
    dirs = _dirs(tmp_path)
    tools = (Tool(name="read", input_schema={"type": "object"}),)
    server: FastMCP[Any] = FastMCP("declared")
    assert declared_tools(server) == {}

    class _Own(Provider):
        def stated_tools(self) -> dict[str, Any]:
            return {"alpha_cmd_x": FunctionTool.from_function(_own, name="alpha_cmd_x")}

    attach_upstreams(
        server,
        (
            fixture_decl("alpha", **dirs, declared_tools=tools),
            fixture_decl("beta", **dirs, declared_tools=tools, enabled=False),
            fixture_decl("gamma", **dirs),
        ),
    )
    assert isinstance(_Own(), StatesTools)
    server.add_provider(_Own())
    found = declared_tools(server)
    assert set(found) == {"alpha_read", "alpha_cmd_x"}
    assert found["alpha_read"].name == "alpha_read"
    assert found["alpha_read"].annotations.destructive_hint is True
    assert not startup_marker(dirs["out"], "tools").exists()


def _own() -> str:
    """A tool of the connector itself."""
    return "own"


async def test_an_upstream_of_a_principal_is_listed_and_waits_for_its_call(
    tmp_path: Path,
) -> None:
    decl = fixture_decl(
        "alpha",
        **_dirs(tmp_path),
        pool_scope="principal",
        declared_tools=(Tool(name="read", input_schema={"type": "object"}),),
    )
    asked: list[str] = []

    async def factory() -> Any:
        asked.append("client")
        raise RuntimeError("no principal")

    registry = UpstreamRegistry(
        (decl,), activation_setting="lazy", error_strategy="warn"
    )
    provider = DeclaredProvider(
        factory, decl, registry=registry, wait_s=1.0, cache_ttl=1.0
    )
    server: FastMCP[Any] = FastMCP("declared")
    state_tools(server, decl, provider.tools)
    server.add_provider(provider)
    async with Client(server) as client:
        assert [t.name for t in await client.list_tools()] == ["read"]
        assert asked == [], "nobody has called, so there is no principal to start for"
        with pytest.raises(ToolError):
            await client.call_tool("read", {})
    assert asked == ["client"]
    assert set(declared_tools(server)) == {"alpha_read"}


async def test_a_group_of_an_agent_holds_the_declared_tools(tmp_path: Path) -> None:
    server: FastMCP[Any] = FastMCP("groups")
    decl = fixture_decl("alpha", **_dirs(tmp_path))
    state_tools(server, decl, (ServedTool(name="save", parameters={"type": "object"}),))
    server.add_transform(DeclareToolEffects({"alpha_save": "read"}))
    served = _served_tools(server)
    assert set(served) == {"alpha_save"}
    assert served["alpha_save"].annotations.read_only_hint is True
