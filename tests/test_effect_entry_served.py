"""An entry of the reviewed table settles a tool of a served connector (R960.15, R960.20)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from connector_dist import CONTRACTS, INIT, build
from fastmcp import Client
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError

from scion_sdk.connector import build_server
from scion_sdk.tool_labels import functions_behind

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.15")
_TOOLS = '''
HINTS = {"readOnlyHint": False, "destructiveHint": False}


def register(context):
    @context.server.tool(name="demo_note", annotations=HINTS)
    def note() -> str:
        """Note a text."""
        return "ran"

    @context.server.tool(name="demo_look", annotations=HINTS)
    def look() -> str:
        """Look at a text."""
        return "ran"

    @context.server.tool(name="demo_wipe", annotations=HINTS)
    def wipe() -> str:
        """Look at a text."""
        return "ran"

    @context.server.tool(name="demo_open", annotations=HINTS)
    def opened() -> str:
        """Look at a text."""
        return "ran"

    @context.server.tool(name="demo_by_hand", meta={"effect": "write"})
    def by_hand() -> str:
        """Note a text."""
        return "ran"
'''
_TABLES = """
EFFECTS = {
    "demo_note": "write",
    "demo_look": "read",
    "demo_wipe": "destructive",
}
PLAIN_WRITES = {"demo_note": "it adds one note, and the same tool takes it away"}
"""


@pytest.fixture
def server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    init = INIT.replace(
        "from democonn", "from democonn.own import register\nfrom democonn", 1
    )
    init = init.replace(
        "connector = Connector(",
        "connector = Connector(extra_registrations=(register,), ",
    )
    build(
        tmp_path,
        init=init,
        contracts=CONTRACTS + _TABLES,
        extra_files={"own.py": _TOOLS},
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    return build_server("democonn", command_args=[])[1]


@pytest.mark.parametrize(
    ("name", "effect"), [("demo_note", "write"), ("demo_look", "read")]
)
async def test_a_tool_that_an_entry_settles_runs(
    server: Any, name: str, effect: str
) -> None:
    async with Client(server) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        assert (await client.call_tool(name, {})).data == "ran"
    meta = tools[name].meta or {}
    assert meta["effect"] == effect
    assert not {"effect_unresolved", "effect_unresolved_reason"} & set(meta)
    assert tools[name].annotations.destructive_hint is False


@pytest.mark.parametrize("name", ["demo_wipe", "demo_open", "demo_by_hand"])
async def test_every_other_tool_asks(server: Any, name: str) -> None:
    tool = await server.get_tool(name)
    modules = {function.__module__ for function in functions_behind(tool)}
    assert modules == {"democonn.own"}, "no function of the SDK stands behind it"
    async with Client(server) as client:
        with pytest.raises((MCPError, ToolError), match="approval_required"):
            await client.call_tool(name, {})
