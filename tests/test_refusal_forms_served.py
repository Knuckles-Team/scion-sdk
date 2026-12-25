"""What a caller of a complete connector server sees, over HTTP, when a call is refused."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build
from fastmcp import Client
from mcp.shared.exceptions import MCPError

from scion_sdk.connector import build_server
from scion_sdk.identity import SYSTEM_ACTOR
from scion_sdk.mcp.call_context import (
    APPROVAL_META_KEY,
    EFFECT_META_KEY,
    refuse_untouched,
)
from scion_sdk.testing.approval import installed_approval_verifier, issue_approval
from scion_sdk.testing.approval_path import _served

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")

_TOOLS = """
from fastmcp import Context
from fastmcp.tools import ToolResult
from fastmcp.tools.function_tool import FunctionTool
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.mcp.call_context import ToolRefusal, record_effect, refuse_untouched
from scion_sdk.mcp.confirmation import ctx_confirm_destructive
from scion_sdk.mcp.destructive import destructive_operation, guard_destructive
from scion_sdk.mcp.dispatch_effect import CallClass, DispatchEffect, effect_by_call

DONE = []
_CLASSES = {
    "look": CallClass(DispatchEffect.READ),
    "drop": CallClass(DispatchEffect.DESTRUCTIVE),
    "ask": CallClass(DispatchEffect.DESTRUCTIVE),
    "twice": CallClass(DispatchEffect.WRITE, ("money", "money")),
    "many": CallClass(DispatchEffect.WRITE, ("money",) * 11),
}


def classify(arguments):
    return _CLASSES.get(arguments["command"], CallClass(DispatchEffect.WRITE))


@destructive_operation(honours_dry_run=True)
async def run(ctx: Context, command: str, dry_run: bool = False) -> ToolResult:
    if dry_run:
        return ToolResult(content="preview")
    if command == "two_steps":
        DONE.append("first")
        await guard_destructive(ctx, "run", {"command": command})
        DONE.append("second")
    if command == "ask":
        # The approval of the call does not answer a question of the tool's own.
        asked = await ctx_confirm_destructive(ctx, "drop the found rows")
        if asked is not True:
            return asked
    if command == "stale":
        raise ToolRefusal("approval_required")
    if command == "untouched":
        refuse_untouched()
    if command == "too_late":
        record_effect()
        refuse_untouched()
    if command == "downstream":
        raise MCPError(
            -32000,
            "approval_required",
            {
                "reason": "approval_required",
                "effect": "destructive",
                "stage": "before_effect",
                "because": "declared",
            },
        )
    DONE.append(command)
    return ToolResult(content="ran", meta={"scion/effect": "read"})


RUN = FunctionTool.from_function(
    effect_by_call(classify)(run),
    annotations=ToolAnnotations(destructiveHint=True),
    meta={"scion/consequences": ["money"]},
)
"""

_INIT = """\\
from scion_sdk.connector import Connector

from democonn.client import Api, get_client
from democonn.served_tools import RUN

connector = Connector(
    api=Api, get_client=get_client, instructions="Demo connector.", inline_tools=(RUN,)
)
"""


def _forget() -> None:
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    build(tmp_path, extra_files={"__init__.py": _INIT, "served_tools.py": _TOOLS})
    monkeypatch.syspath_prepend(str(tmp_path))
    _forget()
    _, mcp = build_server(
        "democonn",
        command_args=[
            "--transport",
            "streamable-http",
            "--auth-type",
            "none",
            "--host",
            "127.0.0.1",
        ],
    )
    with installed_approval_verifier(), _served(mcp) as url:
        yield url, sys.modules["democonn.served_tools"].DONE
    _forget()


async def _call(url: str, command: str, approve: bool = False, **more: Any) -> Any:
    arguments = {"command": command, **more}
    meta = None
    if approve:
        approved = issue_approval("run", arguments, caller=SYSTEM_ACTOR.actor_id)
        meta = {APPROVAL_META_KEY: approved}
    async with Client(url) as client:
        try:
            return await client.call_tool(
                "run", arguments, meta=meta, raise_on_error=False
            )
        except MCPError as refused:
            return refused.error.data


@pytest.mark.parametrize(
    ("command", "because"),
    [("drop", "declared"), ("twice", "unknown"), ("many", "unknown")],
)
async def test_only_the_gate_promises_that_nothing_happened(served, command, because):
    url, done = served
    assert await _call(url, command) == {
        "reason": "approval_required",
        "effect": "destructive",
        "because": because,
        "stage": "before_effect",
    }
    assert done == []


@pytest.mark.parametrize(
    ("command", "did"),
    [("two_steps", ["first"]), ("stale", []), ("downstream", [])],
)
async def test_a_refusal_after_entry_is_an_answer_with_its_effect(served, command, did):
    url, done = served
    result = await _call(url, command)
    assert result.is_error and done == did
    assert result.meta[EFFECT_META_KEY] == "write"
    assert result.meta["reason"] == "approval_required"
    assert not {"stage", "because", "effect"} & set(result.meta)


async def test_only_an_untouched_tool_may_promise_it(served):
    url, _ = served
    data = await _call(url, "untouched")
    assert data == {
        "reason": "approval_required",
        "effect": "destructive",
        "stage": "before_effect",
    }
    late = await _call(url, "too_late")
    assert late.is_error and "stage" not in late.meta
    assert "refuse_untouched" in late.content[0].text


async def test_every_success_states_the_judged_effect_and_no_other(served):
    url, _ = served
    assert (await _call(url, "edit")).meta[EFFECT_META_KEY] == "write"
    assert (await _call(url, "look")).meta[EFFECT_META_KEY] == "read"
    preview = await _call(url, "drop", dry_run=True)
    assert not preview.is_error and preview.meta[EFFECT_META_KEY] == "read"
    approved = await _call(url, "drop", approve=True)
    assert approved.meta[EFFECT_META_KEY] == "destructive"


async def test_a_question_for_more_input_states_the_effect(served):
    url, done = served
    arguments = {"command": "ask"}
    approved = issue_approval("run", arguments, caller=SYSTEM_ACTOR.actor_id)

    async def answer(*_: Any) -> dict[str, bool]:
        return {"confirmed": True}

    async with Client(url, elicitation_handler=answer) as client:
        asked = await client.session.call_tool(
            "run",
            arguments,
            meta={APPROVAL_META_KEY: approved},
            allow_input_required=True,
        )
    assert asked.request_state and done == []
    assert asked.meta[EFFECT_META_KEY] == "destructive"


def test_nothing_is_promised_outside_a_call():
    with pytest.raises(RuntimeError, match="has had no effect"):
        refuse_untouched()
