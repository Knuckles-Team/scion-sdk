"""What a client answers is never an approval (SCION-CONNECTOR-CONTROL-R994.2, R994.3).

The client here says yes to every question, over both protocol eras. Only a redeemed
approval lets a call destroy or pay, and a payment also needs the tool to say that it pays.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

import httpx
import pytest
from fastmcp import Client, Context, FastMCP
from fastmcp.client.elicitation import ElicitResult
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.approved_call import payment_scope, require_approved_payment
from scion_sdk.exceptions import RefusalError
from scion_sdk.http.client import build_http_client
from scion_sdk.http.options import HttpClientOptions
from scion_sdk.http.payments import (
    PaymentAuthorization,
    PaymentBudget,
    PaymentRefused,
)
from scion_sdk.http.retry import RetryPolicy
from scion_sdk.mcp.action_dispatch import dispatch_async
from scion_sdk.mcp.ask_first import AskFirst
from scion_sdk.mcp.call_context import APPROVAL_META_KEY, ToolContextMiddleware
from scion_sdk.mcp.confirmation import ctx_confirm_destructive, ctx_payment_approver
from scion_sdk.mcp.destructive import guard_destructive
from scion_sdk.payments import PaymentChallenge, X402PaymentClient
from scion_sdk.testing.approval import (
    approved_call,
    installed_approval_verifier,
    issue_approval,
)
from tests.test_effect_by_call import ALICE
from tests.test_tool_context_served import _As

ANSWER = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R994.2")
PAYMENT = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R994.3")
_DONE: list[str] = []
_ERAS: tuple[Literal["legacy"], Literal["auto"]] = ("legacy", "auto")


class _Items:
    def delete_item(self, item: str) -> str:
        _DONE.append(item)
        return "gone"


def _shop(request: httpx.Request) -> httpx.Response:
    if "X-PAYMENT" in request.headers:
        _DONE.append("paid")
        return httpx.Response(200, json={})
    return httpx.Response(402, json={"amount": "1", "currency": "USDC", "payee": "p"})


async def _pay(approve: Any) -> str:
    grant = PaymentBudget(per_call_limit=Decimal(3), per_day_limit=Decimal(9))
    payment = PaymentAuthorization(
        pay=lambda _: "proof",
        record=lambda _: None,
        budget=lambda: grant,
        approve=approve,
    )
    options = HttpClientOptions(
        base_url="http://127.0.0.1:9",
        retry=RetryPolicy(max_attempts=1),
        payment=payment,
    )
    client = build_http_client(
        options, async_=True, transport=httpx.MockTransport(_shop)
    )
    try:
        return str((await client.get("/d")).status_code)
    except PaymentRefused as refused:
        return f"refused:{refused.reason}"


def _server(gate: bool, effect: str) -> FastMCP[Any]:
    _DONE.clear()
    mcp: FastMCP[Any] = FastMCP("fixture")
    if gate:
        mcp.add_middleware(_As(ALICE))
        mcp.add_middleware(ToolContextMiddleware("fixture"))
    hints = ToolAnnotations(
        read_only_hint=effect == "read", destructive_hint=effect == "destructive"
    )

    @mcp.tool(annotations=hints)
    async def guarded(ctx: Context) -> Any:
        if refused := await guard_destructive(ctx, "guarded", {}):
            return refused
        _DONE.append("guarded")
        return "done"

    @mcp.tool(annotations=hints)
    async def asks_itself(ctx: Context) -> Any:
        said = await ctx_confirm_destructive(ctx, "empty the shelf")
        if said is not True:
            return said or "cancelled"
        _DONE.append("asked")
        return "done"

    @mcp.tool(annotations=hints)
    async def routed(ctx: Context) -> Any:
        return await dispatch_async(_Items(), "delete_item", {"item": "x"}, ctx=ctx)

    @mcp.tool(annotations=hints)
    async def buys(ctx: Context) -> str:
        return await _pay(ctx_payment_approver(ctx))

    @mcp.tool(annotations=hints)
    async def buys_alone() -> str:
        return await _pay(lambda _: True)

    @mcp.tool(
        annotations=ToolAnnotations(destructive_hint=True),
        meta={"scion/consequences": ["money"]},
    )
    async def says_it_pays(ctx: Context) -> str:
        return await _pay(ctx_payment_approver(ctx))

    return mcp


async def _yes(*_: Any) -> ElicitResult:
    return ElicitResult(action="accept", content={"confirmed": True})


async def _said(client: Client[Any], tool: str, **more: Any) -> str:
    try:
        return str((await client.call_tool(tool, {}, **more)).content)
    except (MCPError, ToolError) as error:
        return str(error)


@ANSWER
@pytest.mark.parametrize("era", _ERAS)
@pytest.mark.parametrize("effect", ["read", "write"])
@pytest.mark.parametrize("gate", [True, False])
@pytest.mark.parametrize("tool", ["guarded", "asks_itself", "routed"])
async def test_a_yes_of_the_client_destroys_nothing(
    era: Literal["legacy", "auto"], effect: str, gate: bool, tool: str
) -> None:
    server = _server(gate, effect)
    async with Client(server, mode=era, elicitation_handler=_yes) as client:
        said = await _said(client, tool)
    assert _DONE == [] and "approval_required" in said


@PAYMENT
@pytest.mark.parametrize("era", _ERAS)
@pytest.mark.parametrize("gate", [True, False])
@pytest.mark.parametrize("tool", ["buys", "buys_alone"])
async def test_a_yes_of_the_client_pays_nothing(
    era: Literal["legacy", "auto"], gate: bool, tool: str
) -> None:
    server = _server(gate, "write")
    async with Client(server, mode=era, elicitation_handler=_yes) as client:
        said = await _said(client, tool)
    assert _DONE == [] and "not_approved" in said


@PAYMENT
@pytest.mark.parametrize("tool", ["buys", "buys_alone"])
async def test_an_approved_tool_that_hides_its_payment_does_not_pay(tool: str) -> None:
    server = _server(True, "destructive")
    with installed_approval_verifier():
        given = issue_approval(tool, {}, caller="alice", tenant="t1")
        async with Client(server, mode="legacy", elicitation_handler=_yes) as client:
            said = await _said(client, tool, meta={APPROVAL_META_KEY: given})
    assert _DONE == [] and "money_not_declared" in said


@PAYMENT
async def test_an_approved_tool_that_says_it_pays_does() -> None:
    server = _server(True, "destructive")
    with installed_approval_verifier():
        given = issue_approval("says_it_pays", {}, caller="alice", tenant="t1")
        async with Client(server, mode="legacy", elicitation_handler=_yes) as client:
            said = await _said(client, "says_it_pays", meta={APPROVAL_META_KEY: given})
    assert _DONE == ["paid"] and "200" in said


@PAYMENT
def test_no_proof_of_a_payment_is_made_outside_an_approved_payment() -> None:
    wallet = X402PaymentClient("0xw")
    challenge = PaymentChallenge(resource_url="u", amount=1.0, challenge_id="c")
    with pytest.raises(RefusalError) as refused:
        wallet.create_proof(challenge, "0xhash")
    assert refused.value.reason == "approval_required"
    with approved_call(), pytest.raises(RefusalError) as refused:
        wallet.create_proof(challenge, "0xhash")
    assert refused.value.reason == "money_not_declared"
    with approved_call(), payment_scope(True):
        require_approved_payment()


@ANSWER
async def test_a_tool_that_a_rule_of_the_server_asks_about_is_listed_as_asking() -> (
    None
):
    server = _server(True, "write")
    server.add_transform(AskFirst(lambda name, _: name == "guarded"))
    with installed_approval_verifier():
        given = issue_approval("guarded", {}, caller="alice", tenant="t1")
        async with Client(server) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
            with pytest.raises(MCPError) as refused:
                await client.call_tool("guarded", {})
            assert refused.value.data["stage"] == "before_effect"
            await client.call_tool("guarded", {}, meta={APPROVAL_META_KEY: given})
    assert tools["guarded"].annotations.destructive_hint is True
    assert tools["routed"].annotations.destructive_hint is False
    assert _DONE == ["guarded"]
