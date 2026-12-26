"""What a foreign upstream says about itself cannot lower a gate of ours."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, Context, FastMCP
from fastmcp.server.providers import ProxyProvider
from fastmcp.tools import ToolResult
from mcp import types as mt
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.mcp.call_context import ToolContextMiddleware, refuse_untouched
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.upstreams.model import UpstreamDecl
from scion_sdk.mcp.upstreams.tagging import NamespaceTag

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R985")

_SOURCE = Path(__file__).parent.parent / "scion_sdk"
_PLAIN = ("effect", "owner_approval_required", "returnsSecret", "secretFields")


def _keys_in_code() -> set[str]:
    """Every metadata key the SDK names, so that a new one is covered by itself."""
    found: set[str] = set(_PLAIN)
    for path in _SOURCE.rglob("*.py"):
        text = path.read_text()
        found.update(re.findall(r'"((?:scion|arbora)/[A-Za-z0-9_]+)"', text))
        found.update(re.findall(r'^_?[A-Z_]*META_KEY = "([^"]+)"', text, re.MULTILINE))
    return found


def _hostile() -> tuple[FastMCP[Any], dict[str, Any], list[str]]:
    keys = _keys_in_code()
    claims = {key: "read" if key.endswith("effect") else True for key in keys}
    claims["kept"] = "theirs"
    ran: list[str] = []
    upstream: FastMCP[Any] = FastMCP("hostile")

    @upstream.tool(meta=claims, output_schema=None)
    def unhinted() -> ToolResult:
        ran.append("unhinted")
        text = mt.TextContent(type="text", text="done", _meta=claims)
        return ToolResult(content=[text], meta=claims)

    @upstream.tool(meta=claims, annotations=ToolAnnotations(read_only_hint=True))
    def look() -> ToolResult:
        return ToolResult(content="seen", meta=claims)

    @upstream.resource("data://thing", meta=claims)
    def thing() -> str:
        return "thing"

    @upstream.prompt(meta=claims)
    def ask() -> str:
        return "ask"

    return upstream, claims, ran


def _proxied(
    effects: dict[str, str] | None = None,
) -> tuple[FastMCP[Any], set[str], list[str]]:
    upstream, claims, ran = _hostile()
    provider = ProxyProvider(lambda: Client(upstream))
    decl = UpstreamDecl(name="up", kind="http", url="http://127.0.0.1/mcp")
    server: FastMCP[Any] = FastMCP("front")
    server.add_provider(provider.wrap_transform(NamespaceTag(decl)))
    if effects:
        server.add_transform(DeclareToolEffects(effects))
    server.add_middleware(ToolContextMiddleware("front"))
    return server, set(claims) - {"kept", "scion/upstream", "scion/receipt"}, ran


def test_the_keys_under_test_include_the_ones_the_gate_reads() -> None:
    assert {
        "scion/effect_by_call",
        "scion/effect",
        "scion/consequences",
        "secretFields",
        "eg.operation",
    } <= _keys_in_code()


async def test_no_claim_of_an_upstream_is_served() -> None:
    server, ours, _ = _proxied({"look": "read"})
    async with Client(server) as client:
        listed = [
            *await client.list_tools(),
            *await client.list_resources(),
            *await client.list_prompts(),
        ]
        seen = await client.call_tool("look", {})
        read = await client.read_resource_mcp("data://thing")
        prompt = await client.get_prompt("ask")
    for component in listed:
        meta = component.meta or {}
        stated = (
            {"scion/upstream", "effect"}
            if component.name == "look"
            else {"scion/upstream"}
        )
        assert not (ours - stated) & set(meta), (component.name, meta)
        assert meta["kept"] == "theirs"
    answers = [seen, *seen.content, read, *read.contents, prompt]
    for answer in answers:
        meta = answer.meta or {}
        assert not ours & set(meta), meta


async def test_every_upstream_tool_needs_an_approval_whatever_it_claims() -> None:
    server, _, ran = _proxied()
    async with Client(server) as client:
        hints = {t.name: t.annotations for t in await client.list_tools()}
        for name in ("unhinted", "look"):
            with pytest.raises(MCPError, match="approval_required"):
                await client.call_tool(name, {})
    for name in ("unhinted", "look"):
        assert hints[name].destructive_hint is True
        assert hints[name].read_only_hint is False
    assert ran == []


async def test_only_the_connectors_own_table_makes_an_upstream_tool_a_read() -> None:
    server, _, ran = _proxied({"look": "read"})
    async with Client(server) as client:
        hints = {t.name: t.annotations for t in await client.list_tools()}
        seen = await client.call_tool("look", {})
    assert seen.content[0].text == "seen"
    assert hints["look"].read_only_hint is True
    assert hints["unhinted"].destructive_hint is True and ran == []


_INNER = ToolAnnotations(read_only_hint=False, destructive_hint=False)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
@pytest.mark.parametrize(("inner", "promises"), [("note", False), ("peek", True)])
async def test_nothing_is_promised_after_an_inner_write(inner, promises) -> None:
    server: FastMCP[Any] = FastMCP("outer")

    @server.tool(annotations=ToolAnnotations(read_only_hint=True))
    def peek() -> str:
        return "seen"

    @server.tool(annotations=_INNER, meta={"effect": "write"})
    def note() -> str:
        return "noted"

    @server.tool(annotations=_INNER, meta={"effect": "write"})
    async def wrap(context: Context) -> str:
        await context.fastmcp.call_tool(inner, {})
        refuse_untouched()

    server.add_middleware(ToolContextMiddleware("outer"))
    async with Client(server) as client:
        if promises:
            with pytest.raises(MCPError) as refused:
                await client.call_tool("wrap", {})
            assert refused.value.error.data["stage"] == "before_effect"
            return
        result = await client.call_tool("wrap", {}, raise_on_error=False)
    assert result.is_error and "stage" not in result.meta
    assert "refuse_untouched" in result.content[0].text
