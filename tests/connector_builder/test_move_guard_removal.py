"""`move` never leaves a tool running that asked, refused or stopped the start before."""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build

from scion_sdk.connector_builder import connector_move, guard_removal
from scion_sdk.connector_builder.connector_move import Move, move_connector
from scion_sdk.connector_builder.guard_removal import (
    MoveUnsafe,
    Removal,
    functions_of,
    remove_guards,
    running_tools,
    tools_of,
)
from scion_sdk.connector_builder.move_edits import guarded_functions
from scion_sdk.mcp import self_approval
from scion_sdk.testing import conformance

pytestmark = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.8")

_HEAD = """

import dataclasses
import functools

from fastmcp import FastMCP
from fastmcp.tools import Tool

PRE = "demo_"
RAN = []


def _own_tools(context):
    server = context.server
{body}

connector = dataclasses.replace(connector, extra_registrations=(_own_tools,))
"""
_GUARDED = '''
def {name}(pos: str = "", confirm: bool = False) -> str:
    """Handle it."""
    if not confirm:
        return "pass confirm=true"
    RAN.append(pos)
    return "ran"
'''


def _nested(text: str) -> str:
    return "\n".join(f"    {line}" if line else "" for line in text.splitlines())


def _shape(before: str, name: str = "handle", after: str = "") -> str:
    return _nested(f"{before}{_GUARDED.format(name=name)}{after}")


#: Each way to register a guarded function, with the name of the served tool.
SHAPES = {
    "name by position": (_shape('@server.tool("demo_pos")'), ["demo_pos"]),
    "name by position, no hint": (
        _shape('@server.tool("demo_soft", annotations={"readOnlyHint": False})'),
        ["demo_soft"],
    ),
    "name computed": (_shape('@server.tool(name=PRE + "sum")'), ["demo_sum"]),
    "marked as harmless": (
        _shape('@server.tool("demo_x", meta={"effect": "write"})'),
        ["demo_x"],
    ),
    "marked as a read": (
        _shape('@server.tool("demo_r", annotations={"readOnlyHint": True})'),
        ["demo_r"],
    ),
    "a loop": (
        _nested("for part in ('a', 'b'):")
        + "\n"
        + _nested(_shape("@server.tool(name=PRE + part)")),
        ["demo_a", "demo_b"],
    ),
    "a helper": (
        _nested("def register(part):")
        + "\n"
        + _nested(_shape("@server.tool(name=PRE + part)"))
        + "\n"
        + _nested("register('c')\nregister('d')"),
        ["demo_c", "demo_d"],
    ),
    "add_tool": (
        _shape(
            "", after="server.add_tool(Tool.from_function(handle, name='demo_added'))"
        ),
        ["demo_added"],
    ),
    "a mount": (
        _nested("sub = FastMCP('sub')")
        + "\n"
        + _shape("@sub.tool('m')", after="server.mount(sub, namespace='demo')"),
        ["demo_m"],
    ),
    "a transform": (
        _shape(
            "",
            after="server.add_tool(Tool.from_tool(Tool.from_function(handle), name='demo_t'))",
        ),
        ["demo_t"],
    ),
    "a wrapper": (
        _nested(
            "def kept(f):\n    @functools.wraps(f)\n    def run(*a, **k):\n"
            "        return f(*a, **k)\n    return run"
        )
        + "\n"
        + _shape("@server.tool('demo_w')\n@kept"),
        ["demo_w"],
    ),
    "one name twice": (
        _shape("@server.tool('demo_one')") + "\n" + _shape("@server.tool('demo_two')"),
        ["demo_one", "demo_two"],
    ),
    "called by another tool": (
        _shape("@server.tool('demo_first')")
        + "\n"
        + _nested(
            "@server.tool('demo_second', meta={'effect': 'write'})\n"
            "def second() -> str:\n    'Pass it on.'\n    return handle('second')"
        ),
        ["demo_first", "demo_second"],
    ),
    "a condensed tool with method": (
        _shape("@server.tool('demo_alone')")
        + "\n"
        + _nested(
            "@server.tool('demo_all', meta={'effect': 'write'})\n"
            "def every(method: str = 'handle') -> str:\n    'Do one of them.'\n"
            "    return {'handle': handle}[method]('all')"
        ),
        ["demo_alone", "demo_all"],
    ),
}


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    root = build(tmp_path / "dist")
    (root / "tests").mkdir(exist_ok=True)
    if not (root / "pyproject.toml").is_file():
        (root / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "0"\n', encoding="utf-8"
        )
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.setattr(conformance, "CHECKS", ())
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    yield root
    _forget()


def _forget() -> None:
    for name in [n for n in sys.modules if n.partition(".")[0] == "democonn"]:
        del sys.modules[name]


def _add(root: Path, body: str) -> Path:
    init = root / "democonn" / "__init__.py"
    init.write_text(init.read_text("utf-8") + _HEAD.replace("{body}", body), "utf-8")
    return init


def _run(root: Path) -> Move:
    return move_connector(root, "democonn", sign_in=[], render=lambda: [])


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _ran(names: list[str]) -> list[Any]:
    """Call each tool through the served gate, as an agent without an approval does."""
    from fastmcp import Client
    from mcp.shared.exceptions import MCPError

    from scion_sdk.connector import build_server

    _forget()
    _, server = build_server("democonn", command_args=[])

    async def call() -> None:
        async with Client(server) as client:
            assert set(names) <= {each.name for each in await client.list_tools()}
            for name in names:
                with contextlib.suppress(MCPError):
                    await client.call_tool(name, {}, raise_on_error=False)

    asyncio.run(call())
    return list(sys.modules["democonn"].RAN)


@pytest.mark.parametrize("shape", SHAPES)
def test_no_tool_runs_that_did_not_run_before(checkout: Path, shape: str) -> None:
    body, names = SHAPES[shape]
    init = _add(checkout, body)
    move = _run(checkout)
    try:
        assert _ran(names) == []
    except ValueError as refused:
        # The guard stayed, so the server still refuses to start, and a person is told.
        assert "SELF_CONFIRMED" in str(refused)
        assert "if not confirm" in init.read_text("utf-8")
        assert any("confirm" in each for each in move.decide)


@pytest.mark.parametrize(
    "shape",
    [
        "name by position",
        "name computed",
        "marked as harmless",
        "marked as a read",
        "a loop",
        "a helper",
        "add_tool",
        "a mount",
        "a wrapper",
        "one name twice",
    ],
)
def test_a_proven_guard_goes_and_its_tools_ask(checkout: Path, shape: str) -> None:
    body, names = SHAPES[shape]
    init = _add(checkout, body)
    move = _run(checkout)
    assert "if not confirm" not in init.read_text("utf-8")
    assert set(move.unconfirmed) == set(names)


def test_a_stated_write_whose_guard_goes_asks(checkout: Path) -> None:
    _add(checkout, SHAPES["name by position"][0])
    table = checkout / "democonn" / "connector_contracts.py"
    table.write_text(
        table.read_text("utf-8")
        + '\nEFFECTS = {"demo_pos": "write"}\n'
        + 'PLAIN_WRITES = {"demo_pos": "the same tool sets it back"}\n',
        "utf-8",
    )
    _run(checkout)
    assert '"demo_pos": "not stated"' in table.read_text("utf-8").replace("'", '"')
    assert _ran(["demo_pos"]) == []


def test_a_guard_that_another_place_calls_stays(checkout: Path) -> None:
    init = _add(checkout, SHAPES["called by another tool"][0])
    move = _run(checkout)
    assert "if not confirm" in init.read_text("utf-8")
    assert any("demo_first" in each for each in move.decide)


def test_a_tool_that_no_server_shows_keeps_its_guard(checkout: Path) -> None:
    body = _nested("if False:") + "\n" + _nested(SHAPES["name by position"][0])
    init = _add(checkout, body)
    move = _run(checkout)
    assert "if not confirm" in init.read_text("utf-8")
    assert any(each.startswith("demo_pos: ") for each in move.decide), move.decide


def test_a_tool_that_cannot_be_made_to_ask_keeps_its_guard(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    init = _add(checkout, SHAPES["marked as harmless"][0])
    # The entry does not arrive, so nothing proves that the tool asks.
    monkeypatch.setattr(guard_removal.verb_tables, "set_entries", lambda text, *_: text)
    move = _run(checkout)
    assert "if not confirm" in init.read_text("utf-8")
    assert move.unconfirmed == []


def _asks_no_more(monkeypatch: pytest.MonkeyPatch, change: Any) -> None:
    """Let a later step of the move change the package."""
    real = connector_move._map_records

    def step(repo: Path, package: str, move: Move) -> None:
        real(repo, package, move)
        change(repo, move)

    monkeypatch.setattr(connector_move, "_map_records", step)


def test_a_move_that_lets_a_tool_run_changes_nothing(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add(checkout, SHAPES["name by position"][0])

    def change(repo: Path, _move: Move) -> None:
        init = repo / "democonn" / "__init__.py"
        text = init.read_text("utf-8")
        hints = 'meta={"effect": "write"}'
        init.write_text(text.replace('"demo_pos"', f'"demo_pos", {hints}'), "utf-8")
        table = repo / "democonn" / "connector_contracts.py"
        table.write_text(
            table.read_text("utf-8").replace("not stated", "write"), "utf-8"
        )
        (repo / "left.txt").write_text("new", "utf-8")

    _asks_no_more(monkeypatch, change)
    before = _tree(checkout)
    with pytest.raises(MoveUnsafe, match="demo_pos"):
        _run(checkout)
    assert _tree(checkout) == before


def test_a_name_that_no_server_shows_ends_the_move(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _asks_no_more(monkeypatch, lambda _repo, move: move.unconfirmed.append("demo_gone"))
    before = _tree(checkout)
    with pytest.raises(MoveUnsafe, match="demo_gone"):
        _run(checkout)
    assert _tree(checkout) == before


def test_any_error_of_the_move_leaves_the_checkout_as_it_was(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add(checkout, SHAPES["name by position"][0])

    def change(_repo: Path, _move: Move) -> None:
        raise KeyboardInterrupt

    _asks_no_more(monkeypatch, change)
    before = _tree(checkout)
    with pytest.raises(KeyboardInterrupt):
        _run(checkout)
    assert _tree(checkout) == before


def test_the_functions_behind_a_tool_are_found() -> None:
    from fastmcp import FastMCP
    from fastmcp.tools import Tool

    def handle() -> str:
        """Handle it."""
        return "x"

    server = FastMCP("s")
    server.add_tool(Tool.from_tool(Tool.from_function(handle), name="other"))
    (tool,) = asyncio.run(server.list_tools())
    line = handle.__code__.co_firstlineno
    assert (Path(__file__).resolve(), line) in guard_removal.places_of(tool)


def test_the_removal_leads_from_the_served_tool_to_its_function(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The server does not start with a guard, and `move` looks at it all the same.
    monkeypatch.setattr(self_approval, "check_self_approvals", lambda _: None)
    init = _add(checkout, SHAPES["name by position"][0])
    contracts = checkout / "democonn" / "connector_contracts.py"
    assert set(guarded_functions(init.read_text("utf-8")).values()) == {"demo_pos"}
    _forget()
    tools = tools_of("democonn")
    assert "handle" in {each.__name__ for each in functions_of(tools["demo_pos"])}
    assert running_tools(tools)["demo_pos"] is False
    done = remove_guards("democonn", [init], contracts)
    assert (done.tools, done.entries, done.kept) == (["demo_pos"], [], {})
    assert guarded_functions(init.read_text("utf-8")) == {}
    assert remove_guards("democonn", [init], contracts) == Removal()
