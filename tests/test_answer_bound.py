"""An answer is cut between records and says that it is a part (R984.3)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict

from scion_sdk.mcp.answer_bound import (
    ANSWER_CHARACTERS,
    ANSWER_PART,
    OfferAnswerParts,
    Wish,
    answer_characters,
    chooses_a_part,
    own_page,
    part_of,
    text_part,
    wish_of,
)
from scion_sdk.mcp.secret_redaction import install

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984.3")
_READ = ToolAnnotations(readOnlyHint=True)
_COUNT = 5_000


def _records(count: int = _COUNT) -> list[dict[str, Any]]:
    return [{"id": n, "name": f"name {n}", "text": "x" * 80} for n in range(count)]


class _Row(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    text: str


class _Rows(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[_Row]


def _server() -> FastMCP[Any]:
    server: FastMCP[Any] = FastMCP("long")

    @server.tool(annotations=_READ)
    def listed() -> list[dict[str, Any]]:
        return _records()

    @server.tool(annotations=_READ)
    def nested() -> dict[str, Any]:
        return {"data": {"items": _records()}, "meta": {"total_count": 291_657}}

    @server.tool(annotations=_READ)
    def typed() -> _Rows:
        return _Rows(rows=[_Row(id=n, text="x" * 80) for n in range(_COUNT)])

    @server.tool(annotations=_READ)
    def one_long(page: int = 1) -> dict[str, Any]:
        return {"items": [{"text": "x" * 200_000}], "page": page}

    @server.tool(annotations=_READ)
    def a_log() -> str:
        return "\n".join(f"line {n} {'x' * 80}" for n in range(1, _COUNT))

    @server.tool(annotations=_READ)
    def short() -> dict[str, Any]:
        return {"items": _records(3)}

    @server.tool(annotations=_READ)
    def takes_its_own(answer_from: int = 7) -> dict[str, Any]:
        return {"items": [answer_from]}

    install(server)
    return server


async def _call(tool: str, **arguments: Any) -> tuple[Any, str]:
    async with Client(_server()) as client:
        answer = await client.call_tool(tool, arguments)
    return answer.structured_content, answer.content[0].text


@pytest.mark.parametrize("tool", ["listed", "nested", "typed"])
async def test_a_long_answer_is_cut_between_records_and_says_so(tool: str) -> None:
    held, text = await _call(tool)
    assert len(text) <= ANSWER_CHARACTERS
    # The model reads the same in both forms, and both are whole documents.
    assert json.loads(text) == held
    part = held[ANSWER_PART]
    records = {
        "listed": lambda: held["result"],
        "nested": lambda: held["data"]["items"],
        "typed": lambda: held["rows"],
    }[tool]()
    shown = len(records)
    assert 100 < shown < _COUNT and records[-1]["id"] == shown - 1
    assert part["shown"] == f"records 1 to {shown}"
    assert part["received_from_the_system"] == _COUNT
    assert f"{shown} of {_COUNT} records; the rest is not in it" in part["note"]
    assert f"answer_from={shown + 1}" in part["note"]
    if tool == "nested":
        assert part["total"] == 291_657 and "The system has 291657" in part["note"]
    else:
        assert part["total"] == "more may exist, number unknown"


async def test_every_record_can_be_read_by_going_on() -> None:
    seen: list[int] = []
    while len(seen) < _COUNT:
        held, _ = await _call("listed", answer_from=len(seen) + 1)
        seen += [each["id"] for each in held["result"]]
    assert seen == list(range(_COUNT))
    held, _ = await _call("listed", answer_from=_COUNT + 1)
    assert held["result"] == [] and held[ANSWER_PART]["shown"] == "none"


async def test_a_caller_chooses_the_fields() -> None:
    held, _ = await _call("listed", answer_fields=["id"])
    assert held["result"][0] == {"id": 0}
    whole = await _call("short", answer_fields=["name"])
    assert whole[0]["items"] == [{"name": f"name {n}"} for n in range(3)]
    assert "with fewer fields" in whole[0][ANSWER_PART]["note"]


async def test_what_cannot_be_cut_is_refused_with_its_size() -> None:
    with pytest.raises(
        ToolError, match=r"answer of 2000\d\d characters .*less with page"
    ):
        await _call("one_long")


async def test_a_text_is_cut_between_lines() -> None:
    async with Client(_server()) as client:
        answer = await client.call_tool("a_log", {})
        (text,) = [block.text for block in answer.content]
        assert len(text) <= ANSWER_CHARACTERS + 1000
        assert "line 1 x" in text and f"of {_COUNT - 1} lines" in text


async def test_a_short_answer_stays_as_it_is() -> None:
    held, _ = await _call("short")
    assert held == {"items": _records(3)}


async def test_the_list_offers_the_arguments_where_they_help() -> None:
    async with Client(_server()) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        with pytest.raises(ToolError, match="answer_from is a number from 1"):
            await client.call_tool("listed", {"answer_from": 0})
        with pytest.raises(ToolError, match="answer_fields is a list"):
            await client.call_tool("listed", {"answer_fields": "id"})
        own = await client.call_tool("takes_its_own", {"answer_from": 9})
    assert own.structured_content == {"items": [9]}

    def offered(name: str) -> set[str]:
        return set(tools[name].input_schema["properties"])

    assert offered("listed") == {"answer_from", "answer_fields"}
    # A record with fields that its schema demands cannot leave one out.
    assert offered("typed") == {"answer_from"}
    assert ANSWER_PART in tools["typed"].output_schema["properties"]


async def test_a_page_of_the_sdk_itself_is_never_cut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scion_sdk.adapters import paper_ingest_tool as module

    source = "def page() -> dict[str, Any]:\n    return _made_page()\n"
    space = vars(module)
    monkeypatch.setitem(
        space, "_made_page", lambda: {"items": _records(), "cursor": "next"}
    )
    monkeypatch.setitem(space, "page", None)
    exec(compile(source, str(module.__file__), "exec"), space)
    page = space["page"]
    server: FastMCP[Any] = FastMCP("own")
    made = server.tool(page, annotations=_READ)
    install(server)
    del made
    async with Client(server) as client:
        answer = await client.call_tool("page", {})
        (tool,) = await client.list_tools()
    assert len(answer.structured_content["items"]) == _COUNT
    assert "answer_from" not in tool.input_schema.get("properties", {})
    (served,) = await server.list_tools()
    assert own_page(served)


def test_the_bound_is_a_setting_within_limits(monkeypatch) -> None:
    assert answer_characters() == ANSWER_CHARACTERS
    monkeypatch.setenv("CONNECTOR_ANSWER_CHARACTERS", "20000")
    assert answer_characters() == 20_000
    monkeypatch.setenv("CONNECTOR_ANSWER_CHARACTERS", "5")
    with pytest.raises(ValueError, match="10000 to 3000000"):
        answer_characters()


async def test_a_wrong_setting_stops_the_start_and_never_a_finished_call(
    monkeypatch,
) -> None:
    ran: list[int] = []
    server: FastMCP[Any] = FastMCP("writes")

    @server.tool
    def write() -> str:
        ran.append(1)
        monkeypatch.setenv("CONNECTOR_ANSWER_CHARACTERS", "3000")
        return "done"

    install(server)
    async with Client(server) as client:
        assert (await client.call_tool("write", {})).data == "done"
    assert ran == [1]
    with pytest.raises(ValueError, match="10000 to 3000000"):
        install(FastMCP("next"))


async def test_the_parts_of_the_rule() -> None:
    assert part_of({"a": 1}, 10_000) == {"a": 1}
    assert part_of({"a": "x" * 20_000}, 10_000) is None
    assert text_part("x" * 20_000, 10_000) is None
    assert text_part("a\nb", 10_000, Wish(first=2)).endswith("\nb")  # type: ignore[union-attr]
    assert chooses_a_part("answer_from", {}) is False
    assert Wish(first=2).stated and not Wish().stated
    server = _server()
    tool = await server.get_tool("listed")
    assert wish_of(tool, {"answer_from": 3, "id": 1}) == (Wish(3), {"id": 1})
    assert any(isinstance(each, OfferAnswerParts) for each in server.transforms)
