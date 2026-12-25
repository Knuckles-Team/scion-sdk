"""The voucher of a host for one approved call (SCION-CONNECTOR-CONTROL-R986.1)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from mcp.shared.exceptions import MCPError

from scion_sdk.mcp import approval_voucher
from scion_sdk.mcp.approval import ApprovalProof, ApprovalRefused, ApprovalVerdict
from scion_sdk.mcp.approval_voucher import (
    MAX_VOUCHER_SECONDS,
    VOUCHER_KEY_INVALID,
    VOUCHER_KEY_SETTING,
    VOUCHER_META_KEY,
    ApprovalVoucher,
    VoucherActor,
    check_voucher,
    issue_voucher,
)
from scion_sdk.mcp.call_context import APPROVAL_META_KEY
from scion_sdk.mcp.listener_key import LISTENER_KEY_SETTING

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R986.1")

KEY = "v" * 40
LISTENER = "k" * 40
SERVER = """
import os, sys
from pathlib import Path
from fastmcp import Context
from scion_sdk.mcp.confirmation import ctx_confirm_destructive
from scion_sdk.mcp.server import create_mcp_server
done = Path(sys.argv[1])
args, mcp, middlewares = create_mcp_server("demo", version="1", command_args=sys.argv[2:])
for middleware in middlewares:
    mcp.add_middleware(middleware)
def note(text):
    with done.open("a") as file:
        file.write(text + "\\n")
@mcp.tool(annotations={"destructiveHint": True})
def drop(name: str, ctx: Context, force: bool = False) -> str:
    "Drop one."
    note(f"drop {name}")
    return repr((ctx.request_context.meta, "CONNECTOR_APPROVAL_VOUCHER_KEY" in os.environ))
@mcp.tool(annotations={"readOnlyHint": True})
def look() -> str:
    "Look."
    return "seen"
@mcp.tool(annotations={"destructiveHint": True})
def wipe(name: str) -> str:
    "Wipe one."
    note(f"wipe {name}")
    return "wiped"
@mcp.tool(annotations={"destructiveHint": True})
async def ask(name: str, ctx: Context):
    "Ask the person again."
    answer = await ctx_confirm_destructive(ctx, "ask", confirmation_arguments={"n": name})
    if answer is True:
        note(f"ask {name}")
        return "asked"
    return answer
place = {} if args.transport == "stdio" else {"host": args.host, "port": args.port}
mcp.run(transport=args.transport, **place)
"""
PERSON = VoucherActor(id="ann", name="Ann", kind="human", local_person=True)
OWN = ApprovalVerdict(
    approver="ann", person="ann", own_approval=True, sole_approver_in_person=True
)
ARGUMENTS = {"name": "a"}


def _voucher(key: str = KEY, **changed: Any) -> str:
    values: dict[str, Any] = {
        "connector": "demo",
        "tenant": "home",
        "actor": PERSON,
        "tool": "drop",
        "arguments": ARGUMENTS,
        "approval_id": "approval-1",
        "plan_digest": "",
        "verdict": OWN,
    }
    return issue_voucher(key, **values | changed)


class Served:
    """The one connector over a transport, and what its tools did."""

    def __init__(self, connect: Callable[[], Any], done: Path) -> None:
        self._connect, self._done = connect, done

    def client(self, **options: Any) -> Client[Any]:
        return Client(self._connect(), **options)

    def done(self) -> list[str]:
        return self._done.read_text("utf-8").split("\n")[:-1]


Start = Callable[..., Served]


@pytest.fixture(params=["stdio", "listener"])
def serve(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Start]:
    running: list[subprocess.Popen[bytes]] = []
    done = tmp_path / "done"
    done.touch()
    base = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR") if k in os.environ}
    command = [sys.executable, "-c", SERVER, str(done)]

    def stdio(env: dict[str, str]) -> Served:
        return Served(
            lambda: StdioTransport(command[0], command[1:], env=env, keep_alive=True),
            done,
        )

    def listener(env: dict[str, str]) -> Served:
        with socket.socket() as found:
            found.bind(("127.0.0.1", 0))
            port = int(found.getsockname()[1])
        options = ["--transport", "streamable-http", "--auth-type", "none"]
        running.append(
            subprocess.Popen([*command, *options, "--port", str(port)], env=env)
        )
        until = time.monotonic() + 60
        while time.monotonic() < until and running[-1].poll() is None:
            with suppress(OSError):
                socket.create_connection(("127.0.0.1", port), 1).close()
                break
            time.sleep(0.05)
        return Served(lambda: f"http://127.0.0.1:{port}/mcp", done)

    def started(key: str | None = KEY, **env: str) -> Served:
        given = {} if key is None else {VOUCHER_KEY_SETTING: key}
        kinds = {"stdio": stdio, "listener": listener}
        all_env = base | {"MCP_FLEET_REGISTRATION": "false"} | given | env
        return kinds[request.param](all_env)

    yield started
    for process in running:
        process.terminate()
        process.wait(30)


async def _refusal(
    client: Client[Any], meta: Mapping[str, Any] | None, **call: Any
) -> Any:
    tool, arguments = call.get("tool", "drop"), call.get("arguments", ARGUMENTS)
    with pytest.raises(MCPError) as refused:
        await client.call_tool(tool, arguments, meta=dict(meta) if meta else None)
    data = refused.value.error.data
    # Said of a call that has not begun, so the host need not call it uncertain.
    assert data["stage"] == "before_effect"
    return data["reason"]


@asynccontextmanager
async def _connected(served: Served) -> AsyncIterator[Client[Any]]:
    async with served.client() as client:
        yield client


async def test_an_approved_call_runs_once_and_its_tool_sees_no_voucher(
    serve: Start,
) -> None:
    served = serve()
    async with _connected(served) as client:
        # A voucher from before the start is refused, so the host signs when it sends.
        voucher = _voucher()
        answer = await client.call_tool(
            "drop", ARGUMENTS, meta={VOUCHER_META_KEY: voucher}
        )
        assert served.done() == ["drop a"]
        shown = str(answer.content)
        assert "False" in shown and "voucher" not in shown and "v1." not in shown
        assert answer.meta is not None
        assert answer.meta["scion/receipt"]["approval_ref"] == "approval-1"
        used = await _refusal(client, {VOUCHER_META_KEY: voucher})
        assert used == "approval_voucher_used"
    assert served.done() == ["drop a"]


async def test_each_reason_for_a_refusal_has_its_code_and_nothing_runs(
    serve: Start,
) -> None:
    served, now = serve(), datetime.now(UTC)
    async with _connected(served) as client:
        # The process has started by now, so only the named cause is left.
        await client.list_tools()
        wrong = {
            "approval_voucher_forged": _voucher("w" * 40),
            "approval_voucher_malformed": "v1.no voucher",
            "approval_voucher_other_tool": _voucher(tool="wipe"),
            "approval_voucher_other_arguments": _voucher(arguments={"name": "b"}),
            "approval_voucher_other_connector": _voucher(connector="other"),
            "approval_voucher_before_start": _voucher(
                now=now - timedelta(seconds=30), lifetime_seconds=60
            ),
            "approval_voucher_not_yet_valid": _voucher(now=now + timedelta(hours=1)),
            "approval_self_approved": _voucher(
                verdict=OWN.model_copy(update={"sole_approver_in_person": False})
            ),
            "approval_not_a_person": _voucher(
                verdict=OWN.model_copy(update={"person": ""})
            ),
            "approval_caller_anonymous": _voucher(
                actor=PERSON.model_copy(
                    update={"id": "anonymous", "local_person": False}
                )
            ),
        }
        for code, voucher in wrong.items():
            assert await _refusal(client, {VOUCHER_META_KEY: voucher}) == code
        assert await _refusal(client, None) == "approval_required"
        # What the tool adds as a default is not what the host has signed.
        added = {VOUCHER_META_KEY: _voucher(arguments={**ARGUMENTS, "force": False})}
        assert await _refusal(client, added) == "approval_voucher_other_arguments"
    assert served.done() == []


async def test_without_a_key_no_voucher_counts_and_an_issuer_is_not_asked_instead(
    serve: Start,
) -> None:
    served = serve(None)
    async with _connected(served) as client:
        meta = {VOUCHER_META_KEY: _voucher(), APPROVAL_META_KEY: "any"}
        assert await _refusal(client, meta) == "approval_voucher_unconfigured"
        reference = await _refusal(client, {APPROVAL_META_KEY: "any"})
        assert reference == "approval_verifier_unconfigured"
    assert served.done() == []


async def test_a_receipt_names_only_an_approval_that_was_accepted(serve: Start) -> None:
    served = serve()
    unproven = ApprovalProof(
        approval_id="mine",
        tenant="home",
        connector="demo",
        tool="look",
        digest="0" * 64,
        caller="mallory",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        evidence="none",
    )
    async with _connected(served) as client:
        for forged in (
            {VOUCHER_META_KEY: _voucher("w" * 40, tool="look")},
            {APPROVAL_META_KEY: unproven.model_dump_json()},
        ):
            answer = await client.call_tool("look", {}, meta=forged)
            assert answer.meta is not None
            assert answer.meta["scion/receipt"]["approval_ref"] is None


async def test_the_host_may_know_the_connector_under_another_name(serve: Start) -> None:
    served = serve(CONNECTOR_APPROVAL_CONNECTOR="demo-two")
    async with _connected(served) as client:
        own = await _refusal(client, {VOUCHER_META_KEY: _voucher()})
        assert own == "approval_voucher_other_connector"
        meta = {VOUCHER_META_KEY: _voucher(connector="demo-two")}
        await client.call_tool("drop", ARGUMENTS, meta=meta)
    assert served.done() == ["drop a"]


async def test_the_answer_to_a_question_continues_the_accepted_call_once(
    serve: Start,
) -> None:
    async def yes(*_: Any) -> dict[str, bool]:
        return {"confirmed": True}

    served = serve()
    async with served.client(elicitation_handler=yes) as client:
        voucher = _voucher(tool="ask")
        call = client.session.call_tool
        meta = {VOUCHER_META_KEY: voucher}
        asked: Any = await call("ask", ARGUMENTS, meta=meta, allow_input_required=True)
        if getattr(asked, "request_state", None) is None:
            # An older protocol asks inside the running call.
            assert served.done() == ["ask a"]
            return
        assert served.done() == []
        answer = {
            "destructive_action_confirmation": {
                "action": "accept",
                "content": {"confirmed": True},
            }
        }
        resume: dict[str, Any] = {
            "request_state": asked.request_state,
            "input_responses": answer,
            "meta": meta,
            "allow_input_required": True,
        }
        with pytest.raises(MCPError):
            await call("ask", {"name": "b"}, **resume)
        await call("ask", ARGUMENTS, **resume)
        assert served.done() == ["ask a"]
        with pytest.raises(MCPError):
            await call("ask", ARGUMENTS, **resume)
    assert served.done() == ["ask a"]


@pytest.mark.parametrize(
    "env",
    [
        {VOUCHER_KEY_SETTING: "short"},
        {VOUCHER_KEY_SETTING: LISTENER, LISTENER_KEY_SETTING: LISTENER},
    ],
)
@pytest.mark.parametrize("transport", ["stdio", "streamable-http"])
def test_an_unusable_key_refuses_the_start_without_showing_it(
    env: dict[str, str], transport: str, tmp_path: Path
) -> None:
    command = [sys.executable, "-c", SERVER, str(tmp_path / "done")]
    ended = subprocess.run(
        [*command, "--transport", transport, "--auth-type", "none", "--port", "0"],
        env={"PATH": os.environ["PATH"], "HOME": str(tmp_path)} | env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert ended.returncode == 1 and VOUCHER_KEY_INVALID in ended.stderr
    assert env[VOUCHER_KEY_SETTING] not in ended.stdout + ended.stderr


# -- the check itself, with a clock of the test ----------------------------------------


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> datetime:
    """A process that started an hour ago with the key."""
    now = datetime.now(UTC)
    since = now - timedelta(hours=1)
    own = approval_voucher._Held(KEY.encode(), "", since)
    monkeypatch.setattr(approval_voucher, "_held", [own])
    monkeypatch.setattr(approval_voucher, "_nonces", {})
    monkeypatch.setattr(approval_voucher, "_forgotten", [])
    return now


def _check(voucher: str, now: datetime) -> str:
    try:
        return check_voucher(
            voucher, connector="demo", tool="drop", arguments=ARGUMENTS, now=now
        ).approver
    except ApprovalRefused as refused:
        return refused.code


def test_a_voucher_counts_for_its_time_and_a_small_difference_of_clocks(
    held: datetime,
) -> None:
    def after(seconds: float) -> str:
        return _check(_voucher(now=held), held + timedelta(seconds=seconds))

    assert after(-4) == after(0) == after(34) == "ann"
    assert after(-6) == "approval_voucher_not_yet_valid"
    assert after(35) == "approval_voucher_expired"
    with pytest.raises(ValueError, match="lifetime"):
        _voucher(lifetime_seconds=MAX_VOUCHER_SECONDS + 1)


def test_the_key_does_not_help_a_voucher_that_lives_too_long(held: datetime) -> None:
    body = ApprovalVoucher.model_validate_json(_voucher(now=held).split(".", 2)[2])
    longer = body.model_copy(update={"expires_at": held + timedelta(seconds=61)})
    text = longer.model_dump_json()
    signed = f"v1.{approval_voucher._signature(KEY.encode(), text)}.{text}"
    assert _check(signed, held) == "approval_voucher_malformed"


def test_a_full_memory_refuses_until_an_entry_is_over(
    held: datetime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(approval_voucher, "_MAX_NONCES", 2)
    first = _voucher(now=held)
    assert _check(first, held) == _check(_voucher(now=held), held) == "ann"
    assert _check(_voucher(now=held), held) == "approval_voucher_memory_full"
    assert _check(first, held) == "approval_voucher_used"
    # A shorter lifetime does not end the memory: an older voucher may still arrive.
    soon = held + timedelta(seconds=64)
    assert _check(_voucher(now=soon), soon) == "approval_voucher_memory_full"
    later = held + timedelta(seconds=65)
    assert _check(_voucher(now=later), later) == "ann"


def test_a_clock_that_is_set_back_does_not_revive_a_used_voucher(
    held: datetime,
) -> None:
    used = _voucher(now=held)
    assert _check(used, held) == "ann"
    later = held + timedelta(minutes=10)
    assert _check(_voucher(now=later), later) == "ann"
    assert used not in approval_voucher._nonces
    assert len(approval_voucher._nonces) == 1
    assert _check(used, held) == "approval_voucher_expired"
    # A new one counts, also while the clock is still behind the last use.
    fresh = held + timedelta(seconds=1)
    assert _check(_voucher(now=fresh), fresh) == "ann"


def test_a_held_call_continues_once_after_the_time_of_its_voucher(
    held: datetime,
) -> None:
    voucher = _voucher(now=held)
    assert _check(voucher, held) == "ann"
    who, late = ("ann", "one"), held + timedelta(minutes=4)
    approval_voucher._hold_voucher(voucher, "ann", asker=who, question="q", now=held)

    def back(text: str = voucher, now: datetime = late, **changed: Any) -> str | None:
        call: dict[str, Any] = {
            "asker": who,
            "question": "q",
            "arguments": ARGUMENTS,
        } | changed
        approval = approval_voucher._continue_voucher(
            text, tool="drop", now=now, default_false_previews=(), **call
        )
        return approval.approver if approval else None

    assert back(_voucher(now=held)) is None
    assert back(asker=("bob", "one")) is None
    assert back(question="other") is None
    assert back(arguments={"name": "b"}) is None
    assert back() == "ann"
    assert back() is None
    assert _check(voucher, held) == "approval_voucher_used"
    approval_voucher._hold_voucher(voucher, "ann", asker=who, question="q", now=held)
    assert back(now=held + timedelta(minutes=5)) is None
