"""A confirmation question carries a one-use value and nothing about the call.

SCION-CONNECTOR-CONTROL-R026.1: the digest of the action and its arguments stays
in the serving process, and the answer counts once, for that call, from that
caller, in time.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import pytest
from fastmcp import Client, Context, FastMCP
from mcp.types import ElicitResult, InputRequiredResult

from scion_sdk.identity import ActorContext, ActorType, use_actor
from scion_sdk.mcp import confirmation
from scion_sdk.mcp.confirmation import ctx_confirm_destructive
from scion_sdk.testing.approval import approved_call

TYPED_VALUE = "made-up-typed-value"
ANSWERS = {
    "destructive_action_confirmation": ElicitResult(
        action="accept", content={"confirmed": True}
    )
}


def _context(state: str | None = None, session: str = "") -> SimpleNamespace:
    headers = {"mcp-session-id": session} if session else {}
    return SimpleNamespace(
        request_context=SimpleNamespace(
            protocol_version="2026-07-28",
            request=SimpleNamespace(headers=headers),
        ),
        input_responses=None if state is None else ANSWERS,
        request_state=state,
    )


async def _ask(session: str = "one", action: str = "wipe", **arguments: Any) -> str:
    with approved_call():
        asked = await ctx_confirm_destructive(
            _context(session=session), action, confirmation_arguments=arguments
        )
    assert isinstance(asked, InputRequiredResult) and asked.request_state
    return asked.request_state


async def _answer(
    value: str, session: str = "one", action: str = "wipe", **arguments: Any
) -> bool:
    with approved_call():
        result = await ctx_confirm_destructive(
            _context(value, session), action, confirmation_arguments=arguments
        )
    return result is True


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026.1")
async def test_a_value_counts_once_for_that_call_only() -> None:
    value = await _ask(path="/a")
    assert await _answer(value, path="/a")
    assert not await _answer(value, path="/a")
    assert not await _answer(await _ask(path="/a"), path="/b")
    assert not await _answer(await _ask(path="/a"), action="drop", path="/a")
    assert not await _answer(await _ask(path="/a"), session="two", path="/a")
    value = await _ask(path="/a")
    with use_actor(ActorContext("mallory", ActorType.HUMAN, tenant_id="t2")):
        assert not await _answer(value, path="/a")
    assert not await _answer("never-asked", path="/a")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026.1")
async def test_an_answer_after_the_deadline_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1000.0]
    monkeypatch.setattr(confirmation, "time", SimpleNamespace(monotonic=lambda: now[0]))
    early, late = await _ask(), await _ask()
    now[0] += 299
    assert await _answer(early)
    now[0] += 2
    assert not await _answer(late)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026.1")
async def test_the_oldest_question_is_forgotten_when_too_many_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(confirmation, "_MAX_PENDING", 2)
    first, second, third = await _ask(), await _ask(), await _ask()
    assert not await _answer(first)
    assert await _answer(second) and await _answer(third)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R026.1")
async def test_no_message_of_a_served_confirmation_holds_the_argument_or_digest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    effects: list[str] = []
    server: FastMCP[Any] = FastMCP("question")

    async def _run(password: str, ctx: Context) -> Any:
        confirmed = await ctx_confirm_destructive(
            ctx, "reset the password", confirmation_arguments={"password": password}
        )
        if isinstance(confirmed, InputRequiredResult):
            return confirmed
        if confirmed is not True:
            return "refused"
        effects.append("reset")
        return "done"

    server.tool(_run, name="reset")
    server.tool(_run, name="reset_other")
    digest = confirmation._confirmation_binding(
        "reset the password", {"password": TYPED_VALUE}
    )
    arguments = {"password": TYPED_VALUE}
    seen: list[str] = []
    with caplog.at_level(logging.INFO), approved_call():
        async with Client(server, elicitation_handler=lambda *a: ANSWERS) as client:
            call = client.session.call_tool
            asked = await call("reset", arguments, allow_input_required=True)
            seen.append(asked.model_dump_json())
            resume = {
                "request_state": asked.request_state,
                "input_responses": ANSWERS,
                "allow_input_required": True,
            }
            for name, sent in (
                ("reset_other", arguments),
                ("reset", {"password": "another"}),
                ("reset", arguments),
                ("reset", arguments),
            ):
                try:
                    seen.append((await call(name, sent, **resume)).model_dump_json())
                except Exception as error:
                    seen.append(f"{error}")
    # The served request state is sealed, one answer ran the tool, the replay did not.
    assert effects == ["reset"]
    text = "\n".join([*seen, caplog.text])
    assert TYPED_VALUE not in text and str(digest) not in text
