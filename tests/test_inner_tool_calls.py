"""A tool that calls tools of its own server: inner calls belong to the client's call."""

import asyncio
import re
from types import SimpleNamespace
from typing import Any

import pytest
from fastmcp import Client, Context, FastMCP
from fastmcp.client.elicitation import ElicitResult
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.exceptions import RefusalError
from scion_sdk.identity import ActorContext, ActorType
from scion_sdk.mcp.call_context import (
    APPROVAL_META_KEY,
    RECEIPT_META_KEY,
    ToolContextMiddleware,
    record_effect,
)
from scion_sdk.mcp.confirmation import (
    covered_by_client_call,
    ctx_confirm_destructive,
    ctx_payment_approver,
    is_covered,
)
from scion_sdk.mcp.destructive import guard_destructive
from scion_sdk.mcp.tool_surface import register_tool_surface
from scion_sdk.testing.approval import approved_call
from tests.approval_support import issue, verifier_installed
from tests.test_tool_context_served import _As

_READ = ToolAnnotations(readOnlyHint=True)
_WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False)
ALICE = ActorContext("alice", ActorType.HUMAN, tenant_id="t1", authenticated=True)
_DESTRUCTIVE = ToolAnnotations(destructiveHint=True)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R969")


def _server(ran: list[str], later: list[asyncio.Task[Any]]) -> FastMCP[Any]:
    mcp: FastMCP[Any] = FastMCP("inner")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("inner"))

    @mcp.tool(annotations=_READ)
    async def read() -> str:
        ran.append("read")
        return "read"

    @mcp.tool(annotations=_WRITE, meta={"effect": "write"})
    async def mark() -> str:
        record_effect("effect:inner")
        return "marked"

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def wipe() -> str:
        ran.append("wipe")
        return "wiped"

    async def thrice(ctx: Context, name: str) -> str:
        for _ in range(3):
            await ctx.fastmcp.call_tool(name, {})
        return "done"

    @mcp.tool(annotations=_READ)
    async def poll(ctx: Context) -> str:
        return await thrice(ctx, "read")

    @mcp.tool(annotations=_WRITE, meta={"effect": "write"})
    async def look_then_call(ctx: Context) -> str:
        await ctx.fastmcp.call_tool("read", {})
        await ctx.fastmcp.call_tool("wipe", {})
        return "done"

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def clean(ctx: Context) -> str:
        return await thrice(ctx, "wipe")

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def nested(ctx: Context) -> str:
        await ctx.fastmcp.call_tool("poll", {})
        await ctx.fastmcp.call_tool("clean", {})
        return "done"

    @mcp.tool(annotations=_WRITE, meta={"effect": "write"})
    async def mark_then_fail(ctx: Context) -> str:
        await ctx.fastmcp.call_tool("mark", {})
        raise RuntimeError("late")

    @mcp.tool(annotations=_WRITE, meta={"effect": "write"})
    async def start(ctx: Context) -> str:
        async def after() -> None:
            await asyncio.sleep(0.05)
            await ctx.fastmcp.call_tool("read", {})

        later.append(asyncio.create_task(after()))
        return "started"

    return mcp


async def test_a_tool_may_call_its_own_server_any_number_of_times():
    ran: list[str] = []
    async with Client(_server(ran, [])) as client:
        for _ in range(2):
            assert (await client.call_tool("poll", {})).data == "done"
        both = await asyncio.gather(
            client.call_tool("poll", {}), client.call_tool("poll", {})
        )
    assert [result.data for result in both] == ["done", "done"]
    assert ran == ["read"] * 12


async def test_an_inner_destructive_call_needs_the_outer_approval():
    ran: list[str] = []
    with verifier_installed():
        async with Client(_server(ran, [])) as client:
            # The outer tool is not destructive: nothing approves the inner wipe,
            # not even an approval of the outer call.
            for meta in ({}, {APPROVAL_META_KEY: issue("look_then_call", {}, "alice")}):
                result = await client.call_tool(
                    "look_then_call", {}, meta=meta, raise_on_error=False
                )
                assert result.is_error
            assert ran == ["read", "read"]
            ran.clear()
            # Without its own approval the destructive outer tool does not start.
            with pytest.raises(MCPError, match="approval_required"):
                await client.call_tool("clean", {})
            assert ran == []
            approval = {APPROVAL_META_KEY: issue("clean", {}, "alice")}
            assert (await client.call_tool("clean", {}, meta=approval)).data == "done"
            assert ran == ["wipe"] * 3
            ran.clear()
            # The approval is spent: the client cannot use it again.
            with pytest.raises(MCPError, match="approval_spent"):
                await client.call_tool("clean", {}, meta=approval)
            # An approval of one call covers no parallel call beside it.
            covered, bare = await asyncio.gather(
                client.call_tool(
                    "clean",
                    {},
                    meta={APPROVAL_META_KEY: issue("clean", {}, "alice")},
                ),
                client.call_tool("wipe", {}),
                return_exceptions=True,
            )
            assert covered.data == "done" and "approval_required" in str(bare)
            assert ran == ["wipe"] * 3
            ran.clear()
            # Coverage reaches calls made by covered calls.
            deep = {APPROVAL_META_KEY: issue("nested", {}, "alice")}
            assert (await client.call_tool("nested", {}, meta=deep)).data == "done"
    assert ran == ["read"] * 3 + ["wipe"] * 3


async def test_an_inner_effect_is_on_the_receipt_of_the_client_call():
    ran: list[str] = []
    mcp = _server(ran, [])
    logged: list[str] = []

    async def on_log(message: Any) -> None:
        logged.append(str(message.data))

    async with Client(mcp, log_handler=on_log) as client:
        result = await client.call_tool("poll", {})
        assert (result.meta or {})[RECEIPT_META_KEY]["operation"] == "poll"
        await client.call_tool("mark_then_fail", {}, raise_on_error=False)
    outer = [line for line in logged if '"operation": "mark_then_fail"' in line]
    assert len(outer) == 1
    assert "uncertain" in outer[0] and "effect:inner" in outer[0]


async def test_a_call_made_after_the_client_call_ended_is_not_part_of_it():
    ran: list[str] = []
    later: list[asyncio.Task[Any]] = []
    async with Client(_server(ran, later)) as client:
        await client.call_tool("start", {})
        with pytest.raises(Exception, match="recovery_unavailable"):
            await later[0]
    assert ran == []


def _jobs(calls: list[str], asked: list[str]) -> FastMCP[Any]:
    """An app's run tool is destructive; wrappers call it, one declaring it and one not."""
    mcp: FastMCP[Any] = FastMCP("jobs")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("jobs"))

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def run(ctx: Context, step: str) -> str:
        refused = await guard_destructive(ctx, "run", {"step": step})
        if refused is not None:
            return "not confirmed"
        calls.append(step)
        return step

    async def steps(ctx: Context) -> str:
        for number in range(10):
            result = await ctx.fastmcp.call_tool("run", {"step": str(number)})
            assert result.structured_content == {"result": str(number)}
        return "done"

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def job(ctx: Context) -> str:
        return await steps(ctx)

    @mcp.tool(annotations=_WRITE, meta={"effect": "write"})
    async def quiet_job(ctx: Context) -> str:
        return await steps(ctx)

    @mcp.tool(annotations=_WRITE, meta={"effect": "write"})
    async def helper(ctx: Context) -> str:
        return await steps(ctx)

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def job_through_helper(ctx: Context) -> str:
        await ctx.fastmcp.call_tool("helper", {})
        return "done"

    @mcp.tool(meta={"owner_approval_required": True}, annotations=_DESTRUCTIVE)
    async def merge() -> str:
        calls.append("merge")
        return "merged"

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def job_that_merges(ctx: Context) -> str:
        await ctx.fastmcp.call_tool("merge", {})
        return "done"

    return mcp


def _approved(tool: str) -> dict[str, str]:
    return {APPROVAL_META_KEY: issue(tool, {}, "alice")}


async def test_one_approval_runs_ten_inner_calls_and_asks_nothing_again():
    calls: list[str] = []
    asked: list[str] = []

    async def on_ask(message: str, *_: Any) -> Any:
        asked.append(message)
        return ElicitResult(action="decline")

    with verifier_installed():
        async with Client(_jobs(calls, asked), elicitation_handler=on_ask) as client:
            for tool in ("job", "job_through_helper"):
                result = await client.call_tool(tool, {}, meta=_approved(tool))
                assert result.data == "done"
    assert calls == [str(number) for number in range(10)] * 2
    assert asked == []


async def test_a_wrapper_may_not_hide_a_stronger_tool():
    calls: list[str] = []
    with verifier_installed():
        async with Client(_jobs(calls, [])) as client:
            for tool, told in (
                ("quiet_job", r"quiet_job \(write\) may not call run \(destructive\)"),
                (
                    "job_that_merges",
                    r"job_that_merges \(destructive\) may not call merge "
                    r"\(destructive, owner_approval_required\)",
                ),
            ):
                result = await client.call_tool(
                    tool, {}, meta=_approved(tool), raise_on_error=False
                )
                assert result.is_error
                assert re.search(told, result.content[0].text)
    assert calls == []


async def test_two_clients_at_one_time_share_no_approval():
    calls: list[str] = []
    mcp = _jobs(calls, [])
    with verifier_installed():
        async with Client(mcp) as one, Client(mcp) as two:
            covered, bare = await asyncio.gather(
                one.call_tool("job", {}, meta=_approved("job")),
                two.call_tool("run", {"step": "bare"}),
                return_exceptions=True,
            )
    assert covered.data == "done"
    assert "approval_required" in str(bare)
    assert calls == [str(number) for number in range(10)]


class _Forge:
    def __init__(self) -> None:
        self.merged: list[int] = []

    def merge_pull_request(self, number: int) -> dict[str, Any]:
        """Merge a pull request."""
        self.merged.append(number)
        return {"merged": number}


async def test_an_inner_owner_approved_method_runs_under_the_outer_approval():
    forge = _Forge()
    mcp: FastMCP[Any] = FastMCP("forge")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("forge"))
    register_tool_surface(
        mcp,
        service="forge",
        client_cls=_Forge,
        get_client=lambda: forge,
        manifest=[
            {
                "method": "merge_pull_request",
                "http": "POST /merge",
                "owner_approval_required": True,
            }
        ],
    )

    @mcp.tool(meta={"owner_approval_required": True}, annotations=_DESTRUCTIVE)
    async def release(ctx: Context) -> str:
        names = [tool.name for tool in await ctx.fastmcp.list_tools()]
        merge = next(name for name in names if "merge_pull_request" in name)
        await ctx.fastmcp.call_tool(merge, {"number": 7})
        return "released"

    with verifier_installed():
        async with Client(mcp) as client:
            meta = _approved("release")
            assert (await client.call_tool("release", {}, meta=meta)).data == "released"
    assert forge.merged == [7]


async def test_a_payment_needs_more_than_an_approved_call():
    challenge = SimpleNamespace(amount="1", currency="EUR", payee="shop")
    assert not is_covered()
    with covered_by_client_call():
        assert is_covered()
        assert await ctx_confirm_destructive(None, "wipe") is True
        with pytest.raises(RefusalError):
            await ctx_payment_approver(None)(challenge)
        with approved_call(moves_money=True):
            # The amount is still shown, and nobody is there to see it.
            assert await ctx_payment_approver(None)(challenge) is False
