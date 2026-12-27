"""Nothing the caller writes into a call is a person's approval (SCION-CONNECTOR-CONTROL-R994).

Every test calls a server with the serving gate through a real MCP client. The tests of the
guard behind the gate leave the gate out, because each guard has to hold alone.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastmcp import Client, Context, FastMCP
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations
from pydantic import BaseModel

from scion_sdk.mcp.approval import approval_gated_tools, gate_scope
from scion_sdk.mcp.call_context import APPROVAL_META_KEY, ToolContextMiddleware
from scion_sdk.mcp.confirmation import confirm_this_call
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.destructive import (
    destructive_actions,
    destructive_operation,
    guard_destructive,
)
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.mcp.self_approval import (
    APPROVER_NAMED_BY_CALLER,
    SELF_CONFIRMED,
    check_self_approvals,
    self_approvals,
)
from scion_sdk.testing.approval import installed_approval_verifier, issue_approval
from scion_sdk.testing.money_tools import MONEY_NOT_DECLARED, undeclared_payments
from scion_sdk.tool_labels import (
    CALLER_ANSWERS,
    declares_destructive,
    needs_approval,
    stated_effect,
)
from tests.test_effect_by_call import ALICE
from tests.test_tool_context_served import _As

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R994")


class _Options(BaseModel):
    """What a caller can say about the call."""

    confirm: bool = False


_RAN: list[str] = []


class _Api:
    def remove_item(self, item: str) -> str:
        """DELETE /items/{item}"""
        _RAN.append(item)
        return "gone"


def _server(gate: bool = True) -> FastMCP[Any]:
    _RAN.clear()
    mcp: FastMCP[Any] = FastMCP("fixture")
    if gate:
        mcp.add_middleware(_As(ALICE))
        mcp.add_middleware(ToolContextMiddleware("fixture"))
    register_method_tools(mcp, _Api, _Api, prefix="t")

    @mcp.tool
    def run_statement(sql: str) -> str:
        _RAN.append(sql)
        return "ran"

    @mcp.tool
    @destructive_operation
    def drop_all() -> str:
        _RAN.append("all")
        return "dropped"

    @mcp.tool(
        annotations=ToolAnnotations(destructiveHint=False), meta={"effect": "write"}
    )
    @destructive_actions("purge")
    async def route(action: str, ctx: Context) -> str:
        _RAN.append(action)
        return "routed"

    @mcp.tool(
        annotations=ToolAnnotations(destructiveHint=False), meta={"effect": "write"}
    )
    async def guarded(ctx: Context) -> Any:
        if refused := await guard_destructive(ctx, "guarded", {}):
            return refused
        _RAN.append("guarded")
        return "done"

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def look() -> str:
        return "seen"

    return mcp


async def _refusal(client: Client[Any], tool: str, arguments: dict, **more: Any) -> str:
    try:
        answer = await client.call_tool(tool, arguments, **more)
    except (MCPError, ToolError, RuntimeError) as error:
        return str(error)
    return "ran" if answer.content else "nothing"


@pytest.mark.parametrize(
    "extra", [{"confirm": True}, {"dry_run": True}, {"confirmed_by": "Alice"}]
)
async def test_no_argument_lets_a_destructive_call_run(extra: dict[str, Any]) -> None:
    async with Client(_server()) as client:
        said = await _refusal(client, "t_remove_item", {"item": "x", **extra})
    assert "approval_required" in said and _RAN == []


async def test_only_a_redeemed_reference_admits_the_call() -> None:
    call = {"item": "x"}
    with installed_approval_verifier():
        old = issue_approval(
            "t_remove_item",
            call,
            caller="alice",
            tenant="t1",
            lifetime=timedelta(seconds=-1),
        )
        foreign = issue_approval("t_remove_item", call, caller="bob", tenant="t1")
        other = issue_approval(
            "t_remove_item", {"item": "y"}, caller="alice", tenant="t1"
        )
        good = issue_approval("t_remove_item", call, caller="alice", tenant="t1")
        async with Client(_server()) as client:
            for reference, code in (
                ("any text", "approval_unbound"),
                (foreign, "approval_unbound"),
                (other, "approval_unbound"),
                (old, "approval_expired"),
            ):
                meta = {APPROVAL_META_KEY: reference}
                assert code in await _refusal(client, "t_remove_item", call, meta=meta)
            assert _RAN == []
            meta = {APPROVAL_META_KEY: good}
            # The approval of the call answers the question of the SDK as well.
            assert await _refusal(client, "t_remove_item", call, meta=meta) == "ran"
            again = await _refusal(client, "t_remove_item", call, meta=meta)
    assert "approval_spent" in again and _RAN == ["x"]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("run_statement", {"sql": "DROP TABLE t"}),
        ("drop_all", {}),
        ("route", {"action": "purge"}),
    ],
)
async def test_a_hand_registered_tool_asks_when_it_destroys_or_says_nothing(
    tool: str, arguments: dict[str, Any]
) -> None:
    async with Client(_server()) as client:
        said = await _refusal(client, tool, arguments)
        assert await _refusal(client, "look", {}) == "ran"
        assert await _refusal(client, "route", {"action": "list"}) == "ran"
        if tool != "route":
            with pytest.raises(MCPError) as refused:
                await client.call_tool(tool, arguments)
            because = "declared" if tool == "drop_all" else "unstated"
            assert refused.value.data["because"] == because
    assert "approval_required" in said and _RAN == ["list"]


async def test_the_list_says_which_tools_ask() -> None:
    server = _server()
    async with Client(server) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    for name, effect in (("run_statement", None), ("drop_all", "destructive")):
        assert tools[name].annotations.destructive_hint is True
        assert (tools[name].meta or {}).get("effect") == effect
    assert tools["run_statement"].meta["effect_unresolved"] is True
    assert tools["look"].annotations.destructive_hint is None
    asked = await approval_gated_tools(server)
    assert {"run_statement", "drop_all", "t_remove_item"} <= set(asked)
    assert "look" not in asked


async def test_the_guard_holds_without_the_gate() -> None:
    async with Client(_server(gate=False)) as client:
        for tool, arguments in (
            ("guarded", {}),
            ("t_remove_item", {"item": "x"}),
            ("route", {"action": "purge"}),
        ):
            assert "approval_required" in await _refusal(client, tool, arguments)
    assert _RAN == []


def _tool(name: str, properties: dict[str, Any], read: bool | None) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        parameters={"properties": properties},
        annotations=ToolAnnotations(readOnlyHint=read),
        meta=None,
    )


@pytest.mark.parametrize("word", sorted(CALLER_ANSWERS))
def test_each_word_that_confirms_its_own_call_is_named(word: str) -> None:
    found = self_approvals([_tool("wipe", {word: {"type": "boolean"}}, None)])
    assert found == [f"{SELF_CONFIRMED} wipe.{word}"]


def test_the_release_check_names_an_argument_that_stands_for_a_person() -> None:
    nested = {"evidence": {"type": "object", "properties": {"confirmed_by": {}}}}
    found = self_approvals(
        [
            _tool("wipe", {"confirm": {"type": "boolean"}}, None),
            _tool("retire", nested, None),
            _tool("list_reviews", {"approved_by": {}, "only_confirmed": {}}, True),
        ]
    )
    assert found == [
        f"{APPROVER_NAMED_BY_CALLER} retire.confirmed_by",
        f"{SELF_CONFIRMED} wipe.confirm",
    ]


def test_the_release_check_names_a_payment_that_does_not_say_so() -> None:
    declared = _tool("shop_pay_invoice", {}, None)
    declared.meta = {"scion/consequences": ["money"]}
    harmless = _tool("shop_sort_orders", {}, None)
    harmless.meta = {"scion/consequences": []}
    assert undeclared_payments(
        [
            _tool("shop_send_payment", {}, None),
            _tool("shop_list_payments", {}, True),
            _tool("shop_payable_note", {}, None),
            declared,
            harmless,
        ]
    ) == [f"{MONEY_NOT_DECLARED} shop_send_payment"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.27")
def test_a_write_without_a_list_of_consequences_is_named() -> None:
    from scion_sdk.testing.asking_tools import tool_classes
    from scion_sdk.testing.money_tools import (
        CONSEQUENCES_NOT_STATED,
        writes_without_consequences,
    )

    tools = []
    for name, meta in (
        ("shop_note", {"effect": "write"}),
        ("shop_tag", {"effect": "write", "scion/consequences": []}),
        ("shop_wipe", {"effect": "destructive"}),
        ("shop_list", {"effect": "read"}),
    ):
        tool = _tool(name, {}, meta["effect"] == "read")
        tool.meta = meta
        hints = tool.annotations
        assert hints is not None
        hints.destructive_hint = meta["effect"] == "destructive"
        hints.read_only_hint = meta["effect"] == "read"
        tools.append(tool)
    assert writes_without_consequences(tools) == [
        f"{CONSEQUENCES_NOT_STATED} shop_note"
    ]
    assert tool_classes(tools) == {
        "read": 1,
        "change": 1,
        "other write": 1,
        "single": 1,
    }


async def test_an_approval_of_the_call_is_its_answer_and_nothing_else_is() -> None:
    with pytest.raises(MCPError, match="approval_required"):
        await confirm_this_call(None, "wipe", {"confirm": True})
    with gate_scope("person:kim"):
        assert await confirm_this_call(None, "wipe") is True


@pytest.mark.parametrize(
    ("hints", "meta", "asks", "label"),
    [
        ({"destructiveHint": True}, {"effect": "read"}, True, "destructive"),
        ({"destructiveHint": False}, {"effect": "write"}, False, "write"),
        ({"readOnlyHint": True}, None, False, "read"),
        ({}, None, True, None),
        ({}, {"effect_unresolved": True}, True, None),
    ],
)
def test_a_destructive_hint_wins_and_silence_asks(
    hints: dict[str, bool], meta: dict[str, Any] | None, asks: bool, label: str | None
) -> None:
    tool = SimpleNamespace(name="t", annotations=ToolAnnotations(**hints), meta=meta)
    assert needs_approval(tool) is asks
    assert stated_effect(tool) == label


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R994.4")
def test_a_server_with_a_tool_that_confirms_itself_does_not_start() -> None:
    server: FastMCP[Any] = FastMCP("own")

    @server.tool(annotations={"destructiveHint": True})
    def wipe(name: str, confirm: bool = False) -> str:
        """Remove one."""
        return "gone" if confirm else "pass confirm=true"

    with pytest.raises(ValueError, match=f"{SELF_CONFIRMED} wipe.confirm"):
        check_self_approvals(server)
    outer: FastMCP[Any] = FastMCP("outer")
    outer.mount(server, namespace="sub")
    with pytest.raises(ValueError, match=f"{SELF_CONFIRMED} sub_wipe.confirm"):
        check_self_approvals(outer)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R994.4")
def test_a_confirmation_inside_an_object_is_one_too() -> None:
    server: FastMCP[Any] = FastMCP("own")

    @server.tool(annotations={"destructiveHint": True})
    def wipe(options: dict[str, bool] | _Options) -> str:
        """Remove one."""
        return "gone"

    with pytest.raises(ValueError, match=f"{SELF_CONFIRMED} wipe.confirm"):
        check_self_approvals(server)


def _child(**mark: Any) -> tuple[FastMCP[Any], list[str]]:
    ran: list[str] = []
    child: FastMCP[Any] = FastMCP("child")

    @child.tool(annotations={"readOnlyHint": False, "destructiveHint": False})
    @destructive_operation
    async def tidy_up(name: str) -> str:
        """Remove one; the hint of the tool says that it only writes."""
        ran.append(name)
        return "gone"

    @child.tool(annotations={"readOnlyHint": True})
    def delete_item(name: str) -> str:
        """The hint says that it reads."""
        ran.append(name)
        return "gone"

    @child.tool(annotations={"readOnlyHint": True})
    def list_items() -> str:
        """List the items."""
        ran.append("list")
        return "1"

    return child, ran


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R994.4")
@pytest.mark.parametrize("mounts", [0, 1, 2])
async def test_a_mounted_tool_asks_by_what_its_function_declares(mounts: int) -> None:
    served, ran = _child()
    for number in range(mounts):
        above: FastMCP[Any] = FastMCP(f"above{number}")
        above.mount(served, namespace=f"m{number}")
        served = above
    served.add_transform(DeclareToolEffects({}))
    served.add_middleware(ToolContextMiddleware("front"))
    async with Client(served) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        for name, tool in tools.items():
            hints = tool.annotations
            if name.endswith("list_items"):
                assert hints.read_only_hint is True
                continue
            assert (hints.read_only_hint, hints.destructive_hint) == (False, True)
            with pytest.raises(MCPError) as refused:
                await client.call_tool(name, {"name": "a"})
            assert refused.value.data["reason"] == "approval_required"
    assert ran == []
    for name in tools:
        tool = await served.get_tool(name)
        assert declares_destructive(tool) is name.endswith("tidy_up")
    known = {name.removeprefix("m1_").removeprefix("m0_") for name in tools}
    assert known == {"tidy_up", "delete_item", "list_items"}
