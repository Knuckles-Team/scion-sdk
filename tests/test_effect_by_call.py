"""A tool whose class depends on the call: the gate decides before the tool runs."""

import asyncio
import json
from collections.abc import Mapping
from typing import Any

import pytest
from fastmcp import Client, Context, FastMCP
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.artifacts.tools import ToolArtifactKind
from scion_sdk.identity import ActorContext, ActorType
from scion_sdk.mcp import dispatch_effect
from scion_sdk.mcp.call_context import (
    APPROVAL_META_KEY,
    APPROVAL_STATE_META_KEY,
    EFFECT_META_KEY,
    ToolContextMiddleware,
    ToolRefusal,
)
from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY
from scion_sdk.mcp.dispatch_effect import (
    CallClass,
    DispatchEffect,
    effect_by_call,
    guard_dispatch,
    judged_state,
    table_classifier,
)
from scion_sdk.mcp.secret_redaction import install as install_redaction
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport
from tests.approval_support import issue, verifier_installed
from tests.test_tool_context_served import _As

_FAKE_TOKEN = "ghp_" + "a1B2" * 9
ALICE = ActorContext("alice", ActorType.HUMAN, tenant_id="t1", authenticated=True)
_DESTRUCTIVE = ToolAnnotations(destructiveHint=True)
_DECLARED = {CONSEQUENCES_META_KEY: ["outsiders"]}
_TABLE = {
    "look": CallClass(DispatchEffect.READ),
    "edit": CallClass(DispatchEffect.WRITE),
    "drop": CallClass(DispatchEffect.DESTRUCTIVE),
    "send": CallClass(DispatchEffect.WRITE, ("outsiders",)),
    "pay": CallClass(DispatchEffect.READ, ("money",)),
    "odd": CallClass(DispatchEffect.READ, ("teleport",)),
    "fail": CallClass(DispatchEffect.WRITE),
    "leak": CallClass(DispatchEffect.WRITE),
    "changed": CallClass(DispatchEffect.WRITE),
    # The class function is wrong here: the body dispatches a destructive step.
    "sneaky": CallClass(DispatchEffect.WRITE),
    "nest": CallClass(DispatchEffect.WRITE),
}
_STEPS = table_classifier(
    {"delete": DispatchEffect.DESTRUCTIVE, "read": DispatchEffect.READ}
)


async def _classify(arguments: Mapping[str, Any]) -> CallClass | None:
    if arguments.get("command") == "broken":
        raise KeyError("broken")
    return _TABLE.get(str(arguments.get("command")))


def _server(ran: list[str]) -> FastMCP[Any]:
    mcp: FastMCP[Any] = FastMCP("commands")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("commands"))

    @mcp.tool(annotations=_DESTRUCTIVE, meta=_DECLARED)
    @effect_by_call(_classify)
    async def run(ctx: Context, command: str) -> str:
        arguments = {"command": command}
        step = "delete" if command in ("drop", "sneaky") else "read"
        refused = await guard_dispatch(ctx, "run", [step], _STEPS, arguments)
        if refused is not None:
            return "not confirmed"
        if command == "changed":
            raise ToolRefusal("approval_required")
        ran.append(command)
        if command == "fail":
            raise RuntimeError("half done")
        if command == "leak":
            raise RuntimeError("half done, token=" + _FAKE_TOKEN + " " + "x" * 9000)
        if command == "nest":
            await ctx.fastmcp.call_tool("wipe", {})
        return "ran"

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def wipe() -> str:
        ran.append("wiped")
        return "gone"

    @mcp.tool(annotations=_DESTRUCTIVE)
    async def approved_job(ctx: Context, command: str) -> str:
        await ctx.fastmcp.call_tool("run", {"command": command})
        return "done"

    @mcp.tool(
        annotations=ToolAnnotations(destructiveHint=False), meta={"effect": "write"}
    )
    async def wrapper(ctx: Context, command: str) -> str:
        await ctx.fastmcp.call_tool("run", {"command": command})
        return "wrapped"

    return mcp


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_a_lower_class_runs_without_approval_and_states_it():
    ran: list[str] = []
    with verifier_installed():
        async with Client(_server(ran)) as client:
            for command, effect in (("look", "read"), ("edit", "write")):
                result = await client.call_tool("run", {"command": command})
                assert result.data == "ran"
                assert result.meta[EFFECT_META_KEY] == effect
            assert (await client.call_tool("wrapper", {"command": "edit"})).data
    assert ran == ["look", "edit", "edit"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
@pytest.mark.parametrize(
    ("command", "because"),
    [
        ("drop", "declared"),
        ("send", "consequence"),
        ("pay", "consequence"),
        ("odd", "unknown"),
        ("nope", "unknown"),
        ("broken", "error"),
    ],
)
async def test_every_other_answer_needs_an_approval_before_any_effect(command, because):
    ran: list[str] = []
    with verifier_installed():
        async with Client(_server(ran)) as client:
            with pytest.raises(MCPError, match="approval_required") as refused:
                await client.call_tool("run", {"command": command})
            data = refused.value.error.data
            assert data["effect"] == "destructive" and data["because"] == because
            inner = await client.call_tool(
                "wrapper", {"command": command}, raise_on_error=False
            )
            assert inner.is_error and ran == []
            approved = {"command": command}
            meta = {APPROVAL_META_KEY: issue("run", approved, "alice")}
            result = await client.call_tool("run", approved, meta=meta)
            assert result.meta[EFFECT_META_KEY] == "destructive"
    assert ran == [command]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_a_stated_absence_of_approval_leaves_no_other_consent():
    ran: list[str] = []
    arguments = {"command": "drop"}
    with verifier_installed():
        async with Client(_server(ran)) as client:
            meta = {
                APPROVAL_STATE_META_KEY: "absent",
                APPROVAL_META_KEY: issue("run", arguments, "alice"),
            }
            with pytest.raises(MCPError, match="approval_required"):
                await client.call_tool("run", arguments, meta=meta)
    assert ran == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_an_error_after_a_possible_write_states_the_effect():
    ran: list[str] = []
    async with Client(_server(ran)) as client:
        result = await client.call_tool(
            "run", {"command": "fail"}, raise_on_error=False
        )
    assert result.is_error and result.meta[EFFECT_META_KEY] == "write"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_the_flag_and_the_consequences_are_served_and_packed():
    mcp = _server([])
    async with McpTransport().session(TransportEndpoint(in_process=mcp)) as session:
        server = await session.server_identity()
        entries = {
            entry.name: json.loads(entry.body)
            for entry in await ToolArtifactKind().list_entries(session, server)
        }
    assert entries["run"]["effect_by_call"] is True
    assert entries["run"]["consequences"] == ["outsiders"]
    assert "consequences" not in entries["wrapper"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
@pytest.mark.parametrize(
    ("annotations", "meta"),
    [
        (_DESTRUCTIVE, None),
        (_DESTRUCTIVE, {CONSEQUENCES_META_KEY: ["teleport"]}),
        (None, {CONSEQUENCES_META_KEY: []}),
        (_DESTRUCTIVE, {CONSEQUENCES_META_KEY: [], "owner_approval_required": True}),
    ],
)
async def test_a_per_call_class_without_its_declarations_does_not_list(
    annotations, meta
):
    mcp: FastMCP[Any] = FastMCP("faulty")
    mcp.add_middleware(ToolContextMiddleware("faulty"))

    @mcp.tool(annotations=annotations, meta=meta)
    @effect_by_call(_classify)
    async def run(command: str) -> str:
        return command

    with pytest.raises(ValueError, match="effect_by_call needs"):
        await mcp.list_tools()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_one_approval_covers_the_inner_call_that_is_judged_destructive():
    ran: list[str] = []
    arguments = {"command": "drop"}
    with verifier_installed():
        async with Client(_server(ran)) as client:
            meta = {APPROVAL_META_KEY: issue("approved_job", arguments, "alice")}
            result = await client.call_tool("approved_job", arguments, meta=meta)
    assert result.data == "done" and ran == ["drop"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_a_change_between_judging_and_the_effect_loses_nothing():
    document = {"unsaved": "", "opened": "old"}

    async def judge(arguments: Mapping[str, Any]) -> CallClass:
        unsaved = document["unsaved"]
        effect = DispatchEffect.DESTRUCTIVE if unsaved else DispatchEffect.WRITE
        # The user types while the gate still decides.
        document["unsaved"] = "typed"
        return CallClass(effect, state=unsaved)

    mcp: FastMCP[Any] = FastMCP("editor")
    mcp.add_middleware(ToolContextMiddleware("editor"))

    @mcp.tool(annotations=_DESTRUCTIVE, meta=_DECLARED)
    @effect_by_call(judge)
    async def open_file(name: str) -> str:
        if document["unsaved"] != judged_state():
            return "refused: the document changed"
        document.update(opened=name, unsaved="")
        return "opened"

    async with Client(mcp) as client:
        result = await client.call_tool("open_file", {"name": "new"})
    assert result.data == "refused: the document changed"
    assert document == {"unsaved": "typed", "opened": "old"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_a_class_function_that_does_not_answer_in_time_is_destructive(
    monkeypatch,
):
    monkeypatch.setattr(dispatch_effect, "_JUDGE_SECONDS", 0.01)

    async def never(arguments: Mapping[str, Any]) -> CallClass:
        await asyncio.sleep(10)
        return CallClass(DispatchEffect.READ)

    mcp: FastMCP[Any] = FastMCP("slow")
    mcp.add_middleware(ToolContextMiddleware("slow"))

    @mcp.tool(annotations=_DESTRUCTIVE, meta=_DECLARED)
    @effect_by_call(never)
    async def look() -> str:
        return "looked"

    async with Client(mcp) as client:
        with pytest.raises(MCPError, match="approval_required") as refused:
            await client.call_tool("look", {})
    assert refused.value.error.data["because"] == "error"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
@pytest.mark.parametrize("redacting", [False, True])
@pytest.mark.parametrize("command", ["changed", "sneaky"])
async def test_a_refusal_from_inside_the_tool_keeps_its_reason(command, redacting):
    ran: list[str] = []
    mcp = _server(ran)
    if redacting:
        install_redaction(mcp)
    async with Client(mcp) as client:
        arguments = {"command": command}
        result = await client.call_tool("run", arguments, raise_on_error=False)
    assert result.is_error and result.meta["reason"] == "approval_required"
    assert result.meta[EFFECT_META_KEY] == "write" and "stage" not in result.meta
    assert ran == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_a_call_judged_as_a_write_cannot_call_a_destructive_tool():
    ran: list[str] = []
    async with Client(_server(ran)) as client:
        result = await client.call_tool(
            "run", {"command": "nest"}, raise_on_error=False
        )
    assert result.is_error and "wipe" in result.content[0].text
    assert "wiped" not in ran


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
@pytest.mark.parametrize("redacting", [False, True])
async def test_the_error_after_a_write_is_redacted_and_bounded(redacting):
    mcp = _server([])
    if redacting:
        install_redaction(mcp)
    async with Client(mcp) as client:
        result = await client.call_tool(
            "run", {"command": "leak"}, raise_on_error=False
        )
    text = result.content[0].text
    assert result.is_error and result.meta[EFFECT_META_KEY] == "write"
    assert "half done" in text and _FAKE_TOKEN not in text
    # An error has no length limit, raised or answered: both keep the whole text.
    assert text.endswith("x" * 9000)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R973")
async def test_only_a_typed_refusal_passes_redaction_and_is_redacted():
    mcp: FastMCP[Any] = FastMCP("refusing")

    @mcp.tool(
        annotations=ToolAnnotations(destructiveHint=False), meta={"effect": "write"}
    )
    async def refuse(reason: str) -> str:
        raise MCPError(
            -32000,
            f"{reason}: token={_FAKE_TOKEN}",
            {"reason": reason, "token": _FAKE_TOKEN, "note": "key " + _FAKE_TOKEN},
        )

    install_redaction(mcp)
    async with Client(mcp) as client:
        with pytest.raises(MCPError) as refused:
            await client.call_tool("refuse", {"reason": "approval_required"})
        other = await client.call_tool(
            "refuse", {"reason": "something_else"}, raise_on_error=False
        )
    error = refused.value.error
    assert error.data["reason"] == "approval_required"
    assert _FAKE_TOKEN not in f"{error.message}{error.data}"
    assert other.is_error and _FAKE_TOKEN not in other.content[0].text
