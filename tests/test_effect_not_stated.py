"""A tool that nobody has judged asks like a destructive one and claims nothing (R960.20)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.artifacts.tools import _tool_entry
from scion_sdk.contracts import ServerIdentity
from scion_sdk.mcp.approval import approval_gated_tools
from scion_sdk.mcp.call_context import APPROVAL_META_KEY, ToolContextMiddleware
from scion_sdk.mcp.declared_effects import DeclareToolEffects, declared_effects
from scion_sdk.mcp.destructive import destructive_operation
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.surface_contracts.coverage import asks_a_person
from scion_sdk.testing.approval import installed_approval_verifier, issue_approval
from scion_sdk.testing.asking_tools import asking_tools
from scion_sdk.testing.judged_effect import judged_effect
from scion_sdk.tool_labels import (
    NOT_DECLARED,
    NOT_STATED,
    UNSTATED_SENTENCE,
    needs_approval,
    stated_effect,
    tool_labels,
)
from tests.test_effect_by_call import ALICE
from tests.test_tool_context_served import _As

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.20")
_RAN: list[str] = []
#: Each way in which a tool can look harmless although nobody judged it.
OPEN = ("open_silent", "open_write", "open_read", "t_restart_get")


class _Api:
    def restart_get(self) -> str:
        """GET /restart"""
        _RAN.append("t_restart_get")
        return "ok"


def _server() -> FastMCP[Any]:
    _RAN.clear()
    mcp: FastMCP[Any] = FastMCP("fixture")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("fixture"))
    register_method_tools(mcp, _Api, _Api, prefix="t")
    hints = {
        "open_silent": None,
        "open_write": ToolAnnotations(readOnlyHint=False, destructiveHint=False),
        "open_read": ToolAnnotations(readOnlyHint=True),
        "destroys": ToolAnnotations(destructiveHint=True),
        "marked": None,
    }
    for name, given in hints.items():

        def tool(name: str = name) -> str:
            _RAN.append(name)
            return "ran"

        made = destructive_operation(tool) if name == "marked" else tool
        mcp.tool(made, name=name, annotations=given)
    mcp.add_transform(
        DeclareToolEffects(dict.fromkeys((*OPEN, "marked", "destroys"), NOT_STATED))
    )
    return mcp


async def _refused(client: Client[Any], tool: str) -> dict[str, Any]:
    with pytest.raises((MCPError, ToolError)) as refused:
        await client.call_tool(tool, {})
    return dict(refused.value.data)


@pytest.mark.parametrize("name", OPEN)
async def test_every_place_that_judges_asks_as_for_a_destructive_tool(name) -> None:
    server = _server()
    gated = set(await approval_gated_tools(server))
    async with Client(server) as client:
        listed = {tool.name: tool for tool in await client.list_tools()}
        said, destroys = (
            await _refused(client, name),
            await _refused(client, "destroys"),
        )
    assert _RAN == []
    for tool in (listed[name], listed["destroys"]):
        assert needs_approval(tool) and asks_a_person(tool.annotations)
        assert tool.annotations.destructive_hint is True
        assert not tool.annotations.read_only_hint
        assert tool.name in gated
    assert said["reason"] == destroys["reason"] == "approval_required"
    assert said["effect"] == destroys["effect"] == "destructive"


@pytest.mark.parametrize("name", OPEN)
async def test_it_claims_nothing_and_a_person_reads_that(name) -> None:
    server = _server()
    async with Client(server) as client:
        said = await _refused(client, name)
        (tool,) = [each for each in await client.list_tools() if each.name == name]
    assert (said["because"], said["detail"]) == ("unstated", UNSTATED_SENTENCE)
    assert stated_effect(tool) is None and NOT_DECLARED in tool_labels(tool)
    assert "destructive" not in tool_labels(tool)
    (served,) = [each for each in await server.list_tools() if each.name == name]
    assert judged_effect(served, package="fixture")[:2] == (None, "EFFECT_NOT_STATED")
    assert asking_tools([served]) == {"unstated": [name]}
    entry = _tool_entry(tool, ServerIdentity(name="fixture", version="1"))
    body = json.loads(entry.body)
    assert body["effect_unresolved"] is True and "effect" not in body


@pytest.mark.parametrize("name", ["destroys", "marked"])
async def test_the_entry_never_covers_a_stricter_statement(name) -> None:
    async with Client(_server()) as client:
        said = await _refused(client, name)
        (tool,) = [each for each in await client.list_tools() if each.name == name]
    assert said["because"] == "declared" and "detail" not in said
    assert stated_effect(tool) == "destructive"


async def test_an_approved_call_runs_once() -> None:
    async with Client(_server()) as client:
        with installed_approval_verifier():
            meta = {
                APPROVAL_META_KEY: issue_approval(
                    "open_read", {}, caller="alice", tenant="t1"
                )
            }
            await client.call_tool("open_read", {}, meta=meta)
            with pytest.raises((MCPError, ToolError), match="approval_spent"):
                await client.call_tool("open_read", {}, meta=meta)
    assert _RAN == ["open_read"]


def test_the_entry_is_no_effect_of_the_table(tmp_path, monkeypatch) -> None:
    package = tmp_path / "openconn"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "connector_contracts.py").write_text(
        f'EFFECTS = {{"a": "read", "b": {NOT_STATED!r}}}\n'
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    assert declared_effects("openconn") == {"a": "read"}
