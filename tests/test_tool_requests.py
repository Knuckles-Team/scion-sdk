"""A check follows the code of a hand-written tool wherever its client lives (R960.22)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from scion_sdk.connector import build_server
from scion_sdk.connector_builder.tool_requests import (
    NOT_SEEN,
    ToolRequests,
    declared_sign_in,
    tool_requests,
)
from scion_sdk.connector_builder.verb_trace import followed_tool
from scion_sdk.mcp.declared_names import own_tools

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.22")

_TOOLS = """

import json

import httpx
from fastmcp import FastMCP
from fastmcp.dependencies import Depends
from fastmcp.tools.base import Tool, ToolResult

from democonn.tracker import Tracker, tracker


def _hand_on(tracker, ident):
    return tracker.drop(ident)


def _own_tools(context):
    server = context.server
    look = {"readOnlyHint": True}

    @server.tool(annotations=look)
    def demo_elsewhere(ident: str, tracker: Tracker = Depends(tracker)) -> str:
        return tracker.drop(ident)

    @server.tool(annotations=look)
    def demo_helper(ident: str, tracker: Tracker = Depends(tracker)) -> str:
        return _hand_on(tracker, ident)

    @server.tool(annotations=look)
    def demo_direct(ident: str) -> str:
        return httpx.get("https://a.example/items/" + ident).text

    @server.tool(annotations=look)
    def demo_nothing(ident: str) -> str:
        return json.dumps({"ident": ident})

    @server.tool(annotations=look)
    def demo_open(ident: str) -> str:
        return globals()["_hand" + "_on"](None, ident)

    class Facade(Tool):
        async def run(self, arguments):
            return ToolResult(Tracker().drop(arguments["ident"]))

    server.add_tool(
        Facade(name="demo_class", parameters={"type": "object"}, annotations=look)
    )
    inner = FastMCP("inner")

    @inner.tool(annotations=look)
    def demo_mounted(ident: str, tracker: Tracker = Depends(tracker)) -> str:
        return tracker.drop(ident)

    server.mount(inner, namespace="sub")


import dataclasses

connector = dataclasses.replace(connector, extra_registrations=(_own_tools,))
"""
_TRACKER = '''"""A client that lives beside the api package."""

import httpx


class Tracker:
    def __init__(self):
        self.http = httpx.Client(base_url="https://a.example")

    def drop(self, ident):
        return self.http.delete(f"/items/{ident}").text


def tracker():
    return Tracker()
'''


@pytest.fixture
def look(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from connector_dist import build

    root = build(tmp_path / "dist")
    package = root / "democonn"
    (package / "tracker.py").write_text(_TRACKER, "utf-8")
    init = package / "__init__.py"
    init.write_text(init.read_text("utf-8") + _TOOLS, "utf-8")
    monkeypatch.syspath_prepend(str(root))

    def requests(more: str = "") -> dict[str, ToolRequests]:
        contracts = package / "connector_contracts.py"
        contracts.write_text(contracts.read_text("utf-8") + more, "utf-8")
        for name in [each for each in sys.modules if each.startswith("democonn")]:
            monkeypatch.delitem(sys.modules, name)
        server: Any = build_server("democonn", command_args=[])[1]
        return tool_requests(own_tools(server), "democonn")

    return requests


@pytest.fixture
def seen(look: Any) -> dict[str, ToolRequests]:
    return look()


def test_a_request_is_seen_wherever_the_client_lives(seen) -> None:
    for name in ("demo_elsewhere", "demo_helper", "demo_class", "sub_demo_mounted"):
        assert seen[name].sends == ("DELETE",), name
    assert seen["demo_direct"].sends == ("GET",)


def test_a_tool_that_sends_nothing_is_told_from_one_nobody_can_read(seen) -> None:
    assert seen["demo_nothing"] == ToolRequests()
    assert seen["demo_open"].not_seen
    assert NOT_SEEN == "REQUEST_NOT_SEEN"
    assert "demo_list_items" not in seen, "the server weighs its own operations"


def test_only_a_review_of_this_code_answers_for_what_nobody_could_follow(look) -> None:
    before = look()["demo_open"]
    entry = f'("search", {before.digest!r})'
    assert look(f'\nREVIEWED_READS = {{"demo_open": {entry}}}\n')["demo_open"] == (
        (),
        "",
        before.digest,
        "search",
    )
    stale = look('\nREVIEWED_READS = {"demo_open": ("search", "000000000000")}\n')
    assert stale["demo_open"].not_seen == before.not_seen


def test_a_parameter_that_the_server_fills_holds_what_its_factory_makes() -> None:
    def drop(client: Any, ident: str) -> Any:
        return client.delete(f"/items/{ident}")

    trace = followed_tool(drop, __name__, {"client": (httpx.Client, httpx.Client)})
    assert [call.verb for call in trace.reached] == ["DELETE"]

    def look(client: Any) -> Any:
        return client.anything()

    assert followed_tool(look, __name__, {"client": (dict, None)}).unresolved


def test_the_sign_in_addresses_come_from_the_project_file(tmp_path: Path) -> None:
    assert declared_sign_in(tmp_path) == []
    project = tmp_path / "pyproject.toml"
    project.write_text('[tool.scion-connector]\nsign_in = [["POST", "/token"]]\n')
    assert declared_sign_in(tmp_path) == [("POST", "/token")]
    project.write_text('[tool.scion-connector]\nsign_in = ["POST"]\n')
    with pytest.raises(ValueError, match="SIGN_IN_ADDRESS_INVALID"):
        declared_sign_in(tmp_path)
