"""What describes a connector is served whatever a tool list or a filter hides."""

from __future__ import annotations

import contextlib
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build
from fastmcp import Client
from release_support import EVIDENCE, PINNED

from scion_sdk.artifacts.served_pack import build_served_pack
from scion_sdk.connector import build_server
from scion_sdk.mcp.content import ConnectorContent, register_release_resource
from scion_sdk.pack_place import (
    PACK_SCHEMES,
    PACK_URI,
    SERVER_URIS,
    describes_connector,
)
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.runner.provisioning import verify_release
from scion_sdk.transports.mcp import McpTransport

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R650.1.7")

#: Content of the connector itself, also under a scheme that describes a connector.
_OWN = ("demo://rows", "data://demo-mcp/live", "ui://demo-mcp/view.html")
_LISTS = [
    {"MCP_ENABLED_TOOLS": "demo_list_items"},
    {"MCP_ENABLED_TAGS": "chosen"},
    {"MCP_DISABLED_TOOLS": "connector-resources,connector://release"},
]


@pytest.fixture(autouse=True)
def democonn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    build(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    yield
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


def _server(own: tuple[str, ...] = _OWN[:1]) -> Any:
    """The demo connector with a release, a second tool and content of its system."""
    mcp = build_server("democonn", command_args=["--transport", "stdio"])[1]
    root = Path(sys.modules["democonn"].__file__ or "").parent
    content = ConnectorContent("demo-mcp", root, "1.0.0")
    assert register_release_resource(mcp, content, evidence=lambda _: EVIDENCE)

    def rows() -> str:
        return "a row of the external system"

    def row(number: str) -> str:
        return number

    for address in own:
        mcp.resource(address)(rows)
    mcp.resource("demo://row/{number}")(row)
    mcp.tool(rows, name="demo_other", annotations={"readOnlyHint": True})
    return mcp


@contextlib.asynccontextmanager
async def _session(server: Any) -> AsyncIterator[Any]:
    endpoint = TransportEndpoint(in_process=server)
    async with McpTransport().session(endpoint) as session:
        yield session


def _described(uris: set[str]) -> set[str]:
    return {uri for uri in uris if describes_connector(uri)}


@pytest.mark.parametrize("lists", _LISTS)
async def test_a_connector_with_a_tool_list_can_be_onboarded(
    lists: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    async with _session(_server()) as session:
        whole = {str(r.uri) for r in await session.list_resources()}
        full = await build_served_pack(session, connector="demo-mcp")
    for name, value in lists.items():
        monkeypatch.setenv(name, value)
    async with _session(_server()) as session:
        shown = {str(r.uri) for r in await session.list_resources()}
        assert _described(shown) == _described(whole)
        await verify_release(session, "demo-mcp", PINNED)
        pack = await build_served_pack(session, connector="demo-mcp")
        tools = {tool.name for tool in await session.list_tools()}
    assert _described(set(pack.resource_uris)) == _described(set(full.resource_uris))
    if "MCP_ENABLED_TOOLS" in lists:
        assert tools == {"demo_list_items"}


async def test_a_tool_list_hides_what_carries_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MCP_ENABLED_TOOLS", "demo_list_items")
    async with Client(_server(_OWN)) as client:
        shown = {str(r.uri) for r in await client.list_resources()}
        assert shown == _described(shown)
        assert "connector://release" in shown and not shown & set(_OWN)
        assert await client.list_resource_templates() == []
        assert await client.list_prompts() == []
        for hidden in (*_OWN, "demo://row/1"):
            with pytest.raises(Exception, match=r"(?i)not found|unknown"):
                await client.read_resource(hidden)


async def test_a_filter_of_a_request_does_not_hide_the_description(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from scion_sdk.mcp import visibility_policy

    # A search is a filter that this server cannot answer, so it shows no content.
    request = SimpleNamespace(query_params={"q": "rows"}, headers={})
    monkeypatch.setattr(visibility_policy, "current_request", lambda: request)
    async with Client(_server()) as client:
        shown = {str(r.uri) for r in await client.list_resources()}
        assert await client.list_tools() == []
    assert {"connector://release", "connector://resources"} <= shown
    assert shown == _described(shown)


def test_only_a_closed_list_describes_the_connector() -> None:
    assert PACK_URI in SERVER_URIS and all(map(describes_connector, SERVER_URIS))
    assert all(describes_connector(f"{scheme}://a/b") for scheme in PACK_SCHEMES)
    for other in (
        "connector://upstreams",
        "skill://a/SKILL.md",
        "ontology",
        "demo://a",
    ):
        assert not describes_connector(other)
