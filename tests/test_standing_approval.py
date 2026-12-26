"""Nobody looked at the call; a person approved such calls beforehand (SCION-CONNECTOR-CONTROL-R986.4)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from approval_support import issue, verifier_installed
from fastmcp import Client, Context, FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server import create_proxy
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.identity import ActorContext, ActorType, use_actor
from scion_sdk.mcp import approval_voucher
from scion_sdk.mcp.approval import ApprovalBasis, ApprovalVerdict
from scion_sdk.mcp.approval_voucher import (
    VOUCHER_META_KEY,
    VoucherActor,
    issue_voucher,
)
from scion_sdk.mcp.call_context import APPROVAL_META_KEY, ToolContextMiddleware
from scion_sdk.mcp.confirmation import ctx_confirm_destructive
from scion_sdk.mcp.declared_effects import DeclareToolEffects, check_money_tools
from scion_sdk.mcp.dispatch_effect import CallClass, DispatchEffect, effect_by_call
from scion_sdk.mcp.server import _finishing_start, create_mcp_server

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R986.4")

KEY = "v" * 40
ALICE = ActorContext("alice", ActorType.HUMAN, tenant_id="t1", authenticated=True)
STANDING = {"standing_approval": True}
IN_PERSON = {"sole_approver_in_person": True}
done_tools: list[str] = []


@pytest.fixture(autouse=True)
def _served(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    done_tools.clear()
    own = approval_voucher._Held(KEY.encode(), "", datetime.now(UTC) - timedelta(1))
    monkeypatch.setattr(approval_voucher, "_held", [own])
    monkeypatch.setattr(approval_voucher, "_nonces", {})
    monkeypatch.setattr(approval_voucher, "_forgotten", [])
    with use_actor(ALICE), verifier_installed():
        yield


def _server() -> FastMCP[Any]:
    server: FastMCP[Any] = FastMCP("demo")
    server.add_middleware(ToolContextMiddleware("demo"))

    def serve(name: str, **meta: Any) -> None:
        def act() -> str:
            done_tools.append(name)
            return name

        marks = ToolAnnotations(destructiveHint=True)
        server.tool(act, name=name, annotations=marks, meta=meta)

    serve("drop")
    serve("post", **{"scion/consequences": ["outsiders"]})
    serve("pay", **{"scion/consequences": ["delete", "money"]})
    serve("unclear", **{"scion/consequences": [{"money": {"unless": "x"}}]})

    def classify(arguments: Any) -> Any:
        answers = {
            "pay": CallClass(DispatchEffect.READ, ("money",)),
            "mail": CallClass(DispatchEffect.READ, ("outsiders",)),
            "odd": CallClass(DispatchEffect.READ, ("teleport",)),
        }
        return answers[arguments["command"]]

    @server.tool(
        annotations=ToolAnnotations(destructiveHint=True),
        meta={"scion/consequences": ["outsiders"]},
    )
    @effect_by_call(classify)
    def command(command: str) -> str:
        done_tools.append(command)
        return command

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def job(tool: str, ctx: Context) -> str:
        await ctx.fastmcp.call_tool(tool, {})
        return "job"

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def ask_and_run(tool: str, ctx: Context) -> Any:
        answer = await ctx_confirm_destructive(
            ctx, "ask", confirmation_arguments={"n": tool}
        )
        if answer is not True:
            return answer
        await ctx.fastmcp.call_tool(tool, {})
        return "asked"

    return server


def _proof(tool: str, arguments: dict[str, Any], **facts: Any) -> dict[str, Any]:
    chosen: dict[str, Any] = {"approver": "alice", **facts}
    return {APPROVAL_META_KEY: issue(tool, arguments, "alice", **chosen)}


def _voucher(tool: str, arguments: dict[str, Any], **facts: Any) -> dict[str, Any]:
    person = facts.pop("person", True)
    verdict = ApprovalVerdict(
        approver="alice",
        person="alice" if person else "",
        own_approval=True,
        **{"sole_approver_in_person": False, **facts},
    )
    actor = VoucherActor(id="alice", name="Alice", kind="human", local_person=False)
    text = issue_voucher(
        KEY,
        connector="demo",
        tenant="t1",
        actor=actor,
        tool=tool,
        arguments=arguments,
        approval_id="a1",
        plan_digest="",
        verdict=verdict,
    )
    return {VOUCHER_META_KEY: text}


@pytest.fixture(params=[_proof, _voucher], ids=["proof", "voucher"])
def approve(request: pytest.FixtureRequest) -> Any:
    return request.param


async def _call(tool: str, meta: dict[str, Any], **arguments: Any) -> Any:
    """The receipt of the call, or the code of its refusal."""
    async with Client(_server()) as client:
        try:
            result = await client.call_tool(tool, arguments, meta=meta)
        except MCPError as refused:
            assert refused.error.data["stage"] == "before_effect"
            assert done_tools == []
            return refused.error.data["reason"]
    return result.meta["scion/receipt"]


@pytest.mark.parametrize(
    ("facts", "outcome"),
    [
        ({}, "approval_self_approved"),
        ({"standing_approval": False}, "approval_self_approved"),
        (STANDING, ApprovalBasis.STANDING_APPROVAL),
        (IN_PERSON, ApprovalBasis.SOLE_APPROVER_IN_PERSON),
        (STANDING | IN_PERSON, "approval_contradictory"),
        (STANDING | {"person": False}, "approval_not_a_person"),
    ],
)
async def test_an_own_approval_is_in_person_or_standing_and_never_both(
    approve: Any, facts: dict[str, Any], outcome: str
) -> None:
    answer = await _call("drop", approve("drop", {}, **facts))
    if isinstance(answer, str):
        assert answer == outcome
        return
    assert answer["approval_basis"] == outcome
    assert done_tools == ["drop"]


async def test_the_log_says_which_approval_it_was(
    approve: Any, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    await _call("drop", approve("drop", {}, **STANDING))
    assert '"approval_basis": "standing_approval"' in caplog.text


async def test_the_approval_of_another_person_is_named_as_such() -> None:
    receipt = await _call("drop", _proof("drop", {}, approver="bob"))
    assert receipt["approval_basis"] == ApprovalBasis.ANOTHER_PERSON


@pytest.mark.parametrize("tool", ["pay", "unclear"])
@pytest.mark.parametrize("approver", ["alice", "bob"])
async def test_a_tool_that_declares_money_never_runs_on_a_standing_approval(
    tool: str, approver: str
) -> None:
    """Whatever the issuer says; the approval of a person who looked still counts."""
    standing = _proof(tool, {}, approver=approver, **STANDING)
    assert await _call(tool, standing) == "approval_standing_moves_money"
    assert await _call(tool, _voucher(tool, {}, **STANDING)) == (
        "approval_standing_moves_money"
    )
    await _call(tool, _proof(tool, {}, **IN_PERSON))
    await _call(tool, _voucher(tool, {}, **IN_PERSON))
    assert done_tools == [tool, tool]


async def test_a_tool_with_other_consequences_runs(approve: Any) -> None:
    await _call("post", approve("post", {}, **STANDING))
    assert done_tools == ["post"]


@pytest.mark.parametrize("named", ["pay", "odd", "fails"])
async def test_a_call_that_its_own_class_says_moves_money_needs_a_person(
    approve: Any, named: str
) -> None:
    """The list of the tool does not name money; the class of this call does, or is unclear."""
    call = {"command": named}
    refused = await _call("command", approve("command", call, **STANDING), **call)
    assert refused == "approval_standing_moves_money"
    await _call("command", approve("command", call, **IN_PERSON), **call)
    assert done_tools == [named]


async def test_a_call_with_another_consequence_runs(approve: Any) -> None:
    call = {"command": "mail"}
    await _call("command", approve("command", call, **STANDING), **call)
    assert done_tools == ["mail"]


@pytest.mark.parametrize("marks", [None, {"readOnlyHint": True}, {}])
async def test_a_tool_that_moves_money_and_asks_nobody_is_refused(marks: Any) -> None:
    """At the start and at the call, also inside another tool; the list leaves it out."""
    server = _server()

    def give() -> str:
        done_tools.append("give")
        return "give"

    server.tool(
        give,
        annotations=None if marks is None else ToolAnnotations(**marks),
        meta={"scion/consequences": ["money"]},
    )
    server.add_transform(DeclareToolEffects({}))
    with pytest.raises(ValueError, match="MONEY_WITHOUT_APPROVAL: give"):
        check_money_tools(server)
    with pytest.raises(ValueError, match="MONEY_WITHOUT_APPROVAL: give"):
        async with _finishing_start(None)(server):
            pytest.fail("the server has started")
    async with Client(server) as client:
        listed = {tool.name for tool in await client.list_tools()}
        assert "give" not in listed and "drop" in listed
        for tool, call in (("give", {}), ("job", {"tool": "give"})):
            with pytest.raises((MCPError, ToolError)):
                await client.call_tool(tool, call, meta=_proof(tool, call, **IN_PERSON))
    assert done_tools == []


def _upstream() -> FastMCP[Any]:
    """Another server: a healthy read and write, and two tools that are not served."""
    other: FastMCP[Any] = FastMCP("other")
    word = {"scion/consequences": ["teleport"]}
    for name, marks, meta in (
        ("look", {"readOnlyHint": True}, {}),
        ("note", {"destructiveHint": False}, {"effect": "write"}),
        ("give", {"readOnlyHint": True}, {"scion/consequences": ["money"]}),
        ("odd", {"readOnlyHint": True}, word),
    ):

        def act(name: str = name) -> dict[str, str]:
            done_tools.append(name)
            return {"done": name}

        other.tool(act, name=name, annotations=ToolAnnotations(**marks), meta=meta)
    return other


@pytest.mark.parametrize("proxied", [False, True])
async def test_one_bad_tool_of_another_server_takes_nothing_from_the_others(
    proxied: bool, caplog: pytest.LogCaptureFixture
) -> None:
    """A client lists the tools to check an answer; that must not fail a write that ran."""
    _, server, middlewares = create_mcp_server("demo", version="1.0", command_args=[])
    for middleware in middlewares:
        server.add_middleware(middleware)
    # The server configures logging, so the records do not reach the root any more.
    logging.getLogger("scion_sdk.mcp.declared_effects").addHandler(caplog.handler)
    server.mount(create_proxy(_upstream()) if proxied else _upstream())
    async with Client(server) as client:
        for _ in range(2):
            listed = {tool.name for tool in await client.list_tools()}
            assert {"look", "note"} <= listed
            assert not {"give", "odd"} & listed
    async with Client(server) as client:  # a client that has not listed yet
        for name in ("note", "look"):
            answer = await client.call_tool(name, {}, raise_on_error=False)
            assert (answer.is_error, answer.structured_content) == (
                False,
                {"done": name},
            )
        for name in ("give", "odd"):
            with pytest.raises((MCPError, ToolError)):
                await client.call_tool(name, {})
        status = json.loads((await client.read_resource("connector://status"))[0].text)
    assert done_tools == ["note", "look"]
    assert status["tools_not_served"] == "MONEY_WITHOUT_APPROVAL: give, odd"
    logged = [r.message for r in caplog.records if "is not served" in r.message]
    assert sorted(text.split(": ")[2].split()[0] for text in logged) == ["give", "odd"]


async def _run_inside(
    client: Client[Any], tool: str, arguments: dict[str, Any], meta: dict[str, Any]
) -> Any:
    return await client.call_tool(tool, arguments, meta=meta, raise_on_error=False)


async def test_a_tool_that_calls_a_money_tool_does_not_carry_the_approval_there(
    approve: Any,
) -> None:
    for facts, done in ((STANDING, []), (IN_PERSON, ["pay"])):
        call = {"tool": "pay"}
        async with Client(_server()) as client:
            answer = await _run_inside(
                client, "job", call, approve("job", call, **facts)
            )
        assert answer.is_error is not bool(done)
        assert done_tools == done


async def test_the_answer_to_a_question_keeps_what_the_approval_was(
    approve: Any,
) -> None:
    async def yes(*_: Any) -> dict[str, bool]:
        return {"confirmed": True}

    call = {"tool": "pay"}
    async with Client(_server(), elicitation_handler=yes) as client:
        meta = approve("ask_and_run", call, **STANDING)
        answer = await _run_inside(client, "ask_and_run", call, meta)
    assert answer.is_error
    assert done_tools == []


async def test_a_voucher_changed_to_standing_is_forged() -> None:
    text = _voucher("drop", {})[VOUCHER_META_KEY]
    changed = text.replace('"standing_approval":false', '"standing_approval":true')
    assert changed != text
    assert await _call("drop", {VOUCHER_META_KEY: changed}) == (
        "approval_voucher_forged"
    )


@pytest.mark.parametrize("value", ["false", "no", "perhaps"])
async def test_the_operator_of_a_connector_can_refuse_standing_approvals(
    approve: Any, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONNECTOR_APPROVAL_ACCEPT_STANDING", value)
    refused = await _call("drop", approve("drop", {}, **STANDING))
    assert refused == "approval_standing_not_accepted"
    await _call("drop", approve("drop", {}, **IN_PERSON))
    assert done_tools == ["drop"]


def test_an_issuer_that_does_not_know_the_field_says_no_standing_approval() -> None:
    old = {
        "approver": "a",
        "person": "p",
        "own_approval": True,
        "sole_approver_in_person": False,
    }
    assert ApprovalVerdict.model_validate(old).standing_approval is False
    with pytest.raises(ValueError):
        ApprovalVerdict.model_validate(old | {"standing_approval": "true"})
    assert json.loads(ApprovalVerdict(**old).model_dump_json())["person"] == "p"
