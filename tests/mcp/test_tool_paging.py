"""A large connector serves each of its lists in bounded pages (R915)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.middleware import Middleware
from fastmcp.tools import FunctionTool
from mcp.shared.exceptions import MCPError
from mcp_types import Implementation, Prompt, Resource, Tool

from scion_sdk.mcp.listing_memo import ListingMemo
from scion_sdk.mcp.server import create_mcp_server
from scion_sdk.mcp.tool_paging import (
    MAX_PAGE_BYTES,
    decode_cursor,
    encode_cursor,
    install_list_paging,
    page_entries,
)

ROW = "SCION-CONNECTOR-CONTROL-R915"


def _connector() -> FastMCP[Any]:
    return create_mcp_server(
        "big", version="0.0.0", command_args=["--transport", "stdio"]
    )[1]


def _same(key: str) -> str:
    return key


def _add_tools(mcp: FastMCP[Any], count: int, text: int = 1000) -> None:
    for n in range(count):

        def op(value: str = "") -> str:
            return value

        mcp.tool(name=f"op_{n:05d}", description="d" * text)(op)


async def _pages(ask: Callable[..., Awaitable[Any]]) -> list[Any]:
    pages, cursor = [], None
    while True:
        pages.append(await ask(cursor=cursor))
        cursor = pages[-1].next_cursor
        if cursor is None:
            return pages


def _bytes(entries: list[Any]) -> int:
    return sum(
        len(e.model_dump_json(by_alias=True, exclude_none=True).encode())
        for e in entries
    )


def _walk(entries: list[Any]) -> list[list[Any]]:
    pages, cursor = [], None
    while True:
        page, cursor = page_entries(entries, cursor)
        pages.append(page)
        if cursor is None:
            return pages


@pytest.mark.spec(ROW)
def test_ten_thousand_entries_arrive_once_and_in_order() -> None:
    schema = {"type": "object", "description": "s" * 2700}
    tools = [Tool(name=f"op_{n:05d}", input_schema=schema) for n in range(10_000)]
    assert _bytes(tools) > 27_000_000
    pages = _walk(tools)
    assert [t.name for page in pages for t in page] == [t.name for t in tools]
    assert len(pages) == 7
    assert all(_bytes(p) <= MAX_PAGE_BYTES for p in pages)


@pytest.mark.spec(ROW)
def test_an_entry_over_the_bound_is_a_page_of_its_own() -> None:
    sizes = (10, MAX_PAGE_BYTES + 1, 10)
    entries = [Prompt(name=f"p{n}", description="d" * s) for n, s in enumerate(sizes)]
    assert [[e.name for e in page] for page in _walk(entries)] == [
        ["p0"],
        ["p1"],
        ["p2"],
    ]


@pytest.mark.spec(ROW)
async def test_a_large_catalog_is_served_in_bounded_pages() -> None:
    mcp = _connector()
    _add_tools(mcp, 2_500, text=4_000)
    async with Client(mcp) as client:
        pages = await _pages(client.list_tools_mcp)
        # The library's client follows the pages by itself.
        followed = [t.name for t in await client.list_tools()]
    names = [t.name for page in pages for t in page.tools]
    assert len(pages) == 3 and names == followed
    assert len(names) == len(set(names))
    assert {f"op_{n:05d}" for n in range(2_500)} <= set(names)


@pytest.mark.spec(ROW)
async def test_prompts_resources_and_templates_are_paged_too() -> None:
    mcp = _connector()
    long = "d" * 4_000
    for n in range(1_050):
        mcp.prompt(name=f"p_{n:05d}", description=long)(lambda: "text")
        mcp.resource(f"data://r/{n:05d}", description=long)(lambda: "text")
        mcp.resource(f"data://t{n:05d}/{{key}}", description=long)(_same)
    async with Client(mcp) as client:
        prompts = await _pages(client.list_prompts_mcp)
        resources = await _pages(client.list_resources_mcp)
        templates = await _pages(client.list_resource_templates_mcp)
    listed = {
        "p_": [p.name for page in prompts for p in page.prompts],
        "data://r/": [str(r.uri) for page in resources for r in page.resources],
        "data://t": [t.uri_template for g in templates for t in g.resource_templates],
    }
    for mark, names in listed.items():
        assert len(names) == len(set(names))
        assert sum(name.startswith(mark) for name in names) == 1_050
    for pages in (prompts, resources, templates):
        assert len(pages) == 2


@pytest.mark.spec(ROW)
async def test_a_stale_cursor_restarts_the_listing() -> None:
    mcp = _connector()
    _add_tools(mcp, 1_500, text=4_000)
    async with Client(mcp) as client:
        first = await client.list_tools_mcp()
        assert first.next_cursor
        mcp.tool(name="late_tool")(lambda: "x")
        with pytest.raises(MCPError) as caught:
            await client.list_tools_mcp(cursor=first.next_cursor)
        assert caught.value.code == -32602
        assert "late_tool" in {t.name for t in await client.list_tools()}


@pytest.mark.spec(ROW)
def test_a_change_of_the_same_length_makes_a_cursor_stale() -> None:
    entries = [
        Resource(name="a", uri=f"data://{n:05d}", description="d" * 4_000)
        for n in range(1_500)
    ]
    cursor = page_entries(entries, None)[1]
    entries[0] = Resource(name="b", uri="data://00000")
    with pytest.raises(MCPError):
        page_entries(entries, cursor)


class _OwnTools(Middleware):
    """Each caller sees the tools of its own name only."""

    async def on_list_tools(self, context: Any, call_next: Any) -> Any:
        me = context.fastmcp_context.session.client_params.client_info.name
        return [t for t in await call_next(context) if t.name.startswith(me)]


@pytest.mark.spec(ROW)
async def test_no_page_shows_a_caller_the_tools_of_another() -> None:
    mcp = _connector()
    for me in ("ann", "bob"):
        for n in range(1_500):
            mcp.tool(name=f"{me}_{n:05d}", description="d" * 4_000)(lambda: "x")
    mcp.add_middleware(_OwnTools())

    def caller(name: str) -> Client[Any]:
        return Client(mcp, client_info=Implementation(name=name, version="1"))

    async with caller("ann") as ann, caller("bob") as bob:
        first = {"ann": await ann.list_tools_mcp(), "bob": await bob.list_tools_mcp()}
        for me, client, other in (("ann", ann, "bob"), ("bob", bob, "ann")):
            rest = await client.list_tools_mcp(cursor=first[me].next_cursor)
            names = [t.name for t in (*first[me].tools, *rest.tools)]
            assert names == [f"{me}_{n:05d}" for n in range(1_500)]
            with pytest.raises(MCPError):
                await client.list_tools_mcp(cursor=first[other].next_cursor)


@pytest.mark.spec(ROW)
def test_cursor_codec() -> None:
    assert decode_cursor(encode_cursor("rev", 5), "rev") == 5
    for bad in (encode_cursor("old", 5), encode_cursor("rev", -1), "not-a-cursor"):
        with pytest.raises(MCPError):
            decode_cursor(bad, "rev")
    assert page_entries([], None) == ([], None)
    entries = [Prompt(name="p")]
    revision = "0" * 16
    with pytest.raises(MCPError):
        page_entries(entries, encode_cursor(revision, 0))


@pytest.mark.spec(ROW)
def test_the_four_lists_get_a_pager() -> None:
    methods: list[str] = []
    low = SimpleNamespace(add_request_handler=lambda m, *_: methods.append(m))
    whole = dict.fromkeys(
        ("_on_list_prompts", "_on_list_resources", "_on_list_resource_templates")
    )
    install_list_paging(SimpleNamespace(_mcp_server=low, **whole))
    assert methods == [
        "tools/list",
        "prompts/list",
        "resources/list",
        "resources/templates/list",
    ]


class _OwnText(Middleware):
    """Each caller reads its own name in the text of every tool."""

    async def on_list_tools(self, context: Any, call_next: Any) -> Any:
        me = context.fastmcp_context.session.client_params.client_info.name
        return [
            t.model_copy(update={"description": f"for {me}"})
            for t in await call_next(context)
        ]


@pytest.mark.spec(ROW)
async def test_a_kept_form_never_reaches_a_caller_who_sees_other_values() -> None:
    mcp = _connector()
    _add_tools(mcp, 3, text=10)
    mcp.add_middleware(_OwnText())
    for me in ("ann", "bob", "ann"):
        identity = Implementation(name=me, version="1")
        async with Client(mcp, client_info=identity) as client:
            assert {t.description for t in await client.list_tools()} == {f"for {me}"}


@pytest.mark.spec(ROW)
async def test_a_full_reading_makes_the_form_of_each_tool_once() -> None:
    mcp = _connector()
    _add_tools(mcp, 2_500, text=4_000)
    made: list[str] = []
    convert = FunctionTool.to_mcp_tool

    def counted(self: FunctionTool, **overrides: Any) -> Tool:
        made.append(self.name)
        return convert(self, **overrides)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(FunctionTool, "to_mcp_tool", counted)
        async with Client(mcp) as client:
            assert len(await _pages(client.list_tools_mcp)) == 3
            await client.list_tools()
    assert len(made) == len(set(made)) >= 2_500


@pytest.mark.spec(ROW)
def test_a_memo_makes_a_changed_component_again() -> None:
    made: list[str | None] = []
    memo = ListingMemo(lambda tool: made.append(tool.description) or tool.description)

    def op(value: str = "") -> str:
        return value

    tool = FunctionTool.from_function(op, name="op", description="one")
    assert [memo(tool), memo(tool.model_copy())] == ["one", "one"]
    tool.description = "two"
    assert memo(tool) == "two"
    schema = tool.model_copy(update={"parameters": dict(tool.parameters)})
    assert memo(schema) == "two"
    assert made == ["one", "two", "two"]
