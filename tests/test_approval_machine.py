"""An approval redeems once, for exactly one call, through the verifier port (SCION-CONNECTOR-CONTROL-R944)."""

from __future__ import annotations

import itertools
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.middleware import Middleware
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.identity import ActorContext, ActorType
from scion_sdk.mcp.approval import (
    APPROVAL_CODES,
    DIGEST_EXCLUDED,
    ApprovalProof,
    ApprovalRefused,
    ApprovalState,
    ApprovalVerifier,
    Redemption,
    approval_verifier,
    call_digest,
    gate_admitted,
    gate_scope,
    redeem,
    set_approval_verifier,
    transition,
)
from scion_sdk.mcp.call_context import (
    APPROVAL_META_KEY,
    REFUSAL_CODES,
    ToolContextMiddleware,
)
from scion_sdk.mcp.tool_surface import register_tool_surface
from scion_sdk.testing.approval import (
    DEFAULT_APPROVER,
    ApprovalTestVerifier,
    issue_approval,
)
from tests.approval_support import TestVerifier, issue, verifier_installed

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
EVENTS = ("verify", "reject", "lapse", "spend", "refuse_spend")
LEGAL = {
    (ApprovalState.REQUESTED, "verify"): ApprovalState.APPROVED,
    (ApprovalState.REQUESTED, "reject"): ApprovalState.REFUSED,
    (ApprovalState.REQUESTED, "lapse"): ApprovalState.EXPIRED,
    (ApprovalState.APPROVED, "spend"): ApprovalState.SPENT,
    (ApprovalState.APPROVED, "refuse_spend"): ApprovalState.REFUSED,
    (ApprovalState.APPROVED, "lapse"): ApprovalState.EXPIRED,
}
ALICE = ActorContext("alice", ActorType.HUMAN, tenant_id="t1", authenticated=True)


@pytest.mark.parametrize(("edge", "target"), list(LEGAL.items()))
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
def test_every_legal_edge_is_taken(
    edge: tuple[ApprovalState, str], target: ApprovalState
) -> None:
    assert transition(*edge) is target


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
def test_every_other_pair_is_refused_with_approval_transition_refused() -> None:
    others = [
        (state, event)
        for state, event in itertools.product(ApprovalState, (*EVENTS, "bogus"))
        if (state, event) not in LEGAL
    ]
    assert len(others) == len(ApprovalState) * (len(EVENTS) + 1) - len(LEGAL)
    for state, event in others:
        with pytest.raises(ApprovalRefused) as refused:
            transition(state, event)
        assert refused.value.code == "approval_transition_refused"
        assert refused.value.state is state


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.1")
def test_no_execution_without_a_bound_approval() -> None:
    """Bounded exhaustive check of the machine table for `effects/approval_required_bound`.

    Over every event sequence up to length 6 from REQUESTED: SPENT (the only state a
    call may execute from) is reached only by `spend` out of APPROVED, APPROVED only by
    `verify` out of REQUESTED, and SPENT, REFUSED and EXPIRED have no way out.
    """
    frontier = {(ApprovalState.REQUESTED, ())}
    for _ in range(6):
        grown = set()
        for state, path in frontier:
            for event in EVENTS:
                try:
                    after = transition(state, event)
                except ApprovalRefused:
                    continue
                grown.add((after, (*path, event)))
        for after, path in grown:
            if after is ApprovalState.SPENT:
                assert path[-2:] == ("verify", "spend")
            if after is ApprovalState.APPROVED:
                assert path == ("verify",)
        frontier = grown
    for terminal in (ApprovalState.SPENT, ApprovalState.REFUSED, ApprovalState.EXPIRED):
        assert not [e for e in EVENTS if (terminal, e) in LEGAL]
    assert set(ApprovalState) == {
        ApprovalState.REQUESTED,
        *LEGAL.values(),
    }


async def _redeem(
    reference: Any,
    *,
    tool: str = "wipe",
    arguments: dict[str, Any] | None = None,
    caller: str = "alice",
    now: datetime = NOW,
) -> ApprovalState:
    redemption = await redeem(
        reference, tool=tool, arguments=arguments or {}, caller=caller, now=now
    )
    assert isinstance(redemption, Redemption)
    assert redemption.approver == DEFAULT_APPROVER
    return redemption.state


async def _refusal(reference: Any, **call: Any) -> ApprovalRefused:
    with pytest.raises(ApprovalRefused) as refused:
        await _redeem(reference, **call)
    return refused.value


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_proof_bound_to_this_call_redeems_once_and_is_spent() -> None:
    with verifier_installed() as verifier:
        reference = issue("wipe", {"path": "/a"}, "alice", now=NOW, approval_id="a1")
        state = await _redeem(reference, arguments={"path": "/a"})
        assert state is ApprovalState.SPENT and verifier.spent == {"a1"}
        again = await _refusal(reference, arguments={"path": "/a"})
        assert (again.code, again.state) == ("approval_spent", ApprovalState.REFUSED)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_the_reference_flag_and_preview_arguments_are_not_bound() -> None:
    assert {"approval_ref", "confirm", "dry_run", "dryRun"} == DIGEST_EXCLUDED
    assert issubclass(TestVerifier, ApprovalVerifier) or isinstance(
        TestVerifier(), ApprovalVerifier
    )
    assert set(ApprovalProof.model_fields) == {
        "approval_id",
        "tool",
        "digest",
        "caller",
        "expires_at",
        "evidence",
    }
    assert call_digest("t", {"a": 1}) == call_digest(
        "t", {"a": 1, "approval_ref": "x", "confirm": True, "dry_run": False}
    )
    assert call_digest("t", {"a": 1}) != call_digest("t", {"a": 2})
    assert call_digest("t", {"a": 1}) != call_digest("u", {"a": 1})


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_proof_for_another_call_or_caller_is_refused_approval_unbound() -> None:
    with verifier_installed() as verifier:
        reference = issue("wipe", {"path": "/a"}, "alice", now=NOW)
        for call in (
            {"arguments": {"path": "/b"}},
            {"arguments": {"path": "/a", "extra": 1}},
            {"arguments": {"path": "/a"}, "tool": "prune"},
            {"arguments": {"path": "/a"}, "caller": "bob"},
            {"arguments": {"path": "/a"}, "caller": ""},
        ):
            refused = await _refusal(reference, **call)
            assert (refused.code, refused.state) == (
                "approval_unbound",
                ApprovalState.REFUSED,
            )
        assert verifier.verified == [] and verifier.spent == set()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_bare_string_or_malformed_proof_is_refused_approval_unbound() -> None:
    with verifier_installed() as verifier:
        for reference in ("approval:1", "{}", "[1]", '{"approval_id": "x"}'):
            assert (await _refusal(reference)).code == "approval_unbound"
        assert verifier.verified == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_missing_reference_is_refused_approval_required() -> None:
    with verifier_installed():
        for reference in (None, "", 7):
            assert (await _refusal(reference)).code == "approval_required"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_an_expired_proof_is_refused_and_never_reaches_the_verifier() -> None:
    with verifier_installed() as verifier:
        reference = issue("wipe", {}, "alice", now=NOW, lifetime=timedelta(minutes=1))
        refused = await _refusal(reference, now=NOW + timedelta(minutes=1, seconds=1))
        assert (refused.code, refused.state) == (
            "approval_expired",
            ApprovalState.EXPIRED,
        )
        assert verifier.verified == [] and verifier.spent == set()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_evidence_the_verifier_rejects_is_refused_and_not_spent() -> None:
    with verifier_installed() as verifier:
        reference = issue("wipe", {}, "alice", now=NOW, approval_id="a1").replace(
            '"evidence": "', '"evidence": "0'
        )
        refused = await _refusal(reference)
        assert (refused.code, refused.state) == (
            "approval_unbound",
            ApprovalState.REFUSED,
        )
        assert verifier.verified == ["a1"] and verifier.spent == set()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_with_no_verifier_every_call_is_refused_approval_verifier_unconfigured() -> (
    None
):
    with verifier_installed():
        reference = issue("wipe", {}, "alice", now=NOW)
    set_approval_verifier(None)
    assert approval_verifier() is None
    refused = await _refusal(reference)
    assert (refused.code, refused.state) == (
        "approval_verifier_unconfigured",
        ApprovalState.REFUSED,
    )
    verifier = TestVerifier()
    set_approval_verifier(verifier)
    try:
        assert approval_verifier() is verifier
    finally:
        set_approval_verifier(None)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
def test_every_approval_code_is_a_served_refusal_code_and_the_gate_scope_resets() -> (
    None
):
    assert APPROVAL_CODES <= REFUSAL_CODES
    assert not gate_admitted()
    with gate_scope("carol"):
        assert gate_admitted()
    assert not gate_admitted()


class _As(Middleware):
    async def on_request(self, context: Any, call_next: Any) -> Any:
        from scion_sdk.identity import use_actor

        with use_actor(ALICE):
            return await call_next(context)


def _served() -> tuple[FastMCP[Any], list[str]]:
    effects: list[str] = []
    mcp: FastMCP[Any] = FastMCP("gate")
    mcp.add_middleware(_As())
    mcp.add_middleware(ToolContextMiddleware("gate"))

    @mcp.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def wipe(path: str = "") -> str:
        effects.append(path)
        return "wiped"

    return mcp, effects


async def _call(client: Client, arguments: dict[str, Any], reference: str) -> str:
    try:
        await client.call_tool("wipe", arguments, meta={APPROVAL_META_KEY: reference})
    except MCPError as error:
        return str(error)
    return "executed"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_served_destructive_tool_runs_only_on_a_bound_unspent_proof() -> None:
    mcp, effects = _served()
    with verifier_installed():
        good = issue("wipe", {"path": "/a"}, "alice")
        async with Client(mcp) as client:
            # The old gap: any non-empty string used to pass.
            assert "approval_unbound" in await _call(client, {"path": "/a"}, "yes")
            # A real proof for another call, another caller or another tool.
            other = issue("wipe", {"path": "/b"}, "alice")
            assert "approval_unbound" in await _call(client, {"path": "/a"}, other)
            theirs = issue("wipe", {"path": "/a"}, "bob")
            assert "approval_unbound" in await _call(client, {"path": "/a"}, theirs)
            assert effects == []
            assert await _call(client, {"path": "/a"}, good) == "executed"
            # Single use: the same proof does not run the same call again.
            assert "approval_spent" in await _call(client, {"path": "/a"}, good)
            assert effects == ["/a"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_served_destructive_tool_refuses_when_no_verifier_is_configured() -> (
    None
):
    mcp, effects = _served()
    with verifier_installed():
        reference = issue("wipe", {}, "alice")
    set_approval_verifier(None)
    async with Client(mcp) as client:
        assert "approval_verifier_unconfigured" in await _call(client, {}, reference)
    assert effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_the_approval_verifier_fixture_issues_proofs_the_production_port_redeems(
    approval_verifier: ApprovalTestVerifier,
) -> None:
    from scion_sdk.mcp.approval import approval_verifier as installed

    assert installed() is approval_verifier
    reference = approval_verifier.issue("wipe", {"path": "/a"}, caller="alice")
    state = await _redeem(reference, arguments={"path": "/a"})
    assert state is ApprovalState.SPENT
    assert (
        await _refusal(reference, arguments={"path": "/a"})
    ).code == "approval_spent"
    assert issue_approval("wipe", {}, caller="alice")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
def test_the_test_verifier_is_for_tests_only(monkeypatch: pytest.MonkeyPatch) -> None:
    set_approval_verifier(None)
    with pytest.raises(RuntimeError, match="install the test verifier first"):
        issue_approval("wipe", {})
    monkeypatch.delitem(sys.modules, "pytest")
    with pytest.raises(RuntimeError, match="for tests only"):
        ApprovalTestVerifier()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_host_can_ask_which_served_tools_need_an_approval() -> None:
    from scion_sdk.mcp.approval import approval_gated_tools

    mcp, _ = _served()

    @mcp.tool
    async def peek() -> str:
        return "ok"

    assert await approval_gated_tools(mcp) == ["wipe"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_call_that_stopped_for_input_continues_once_on_the_same_proof() -> None:
    from scion_sdk.mcp.approval import hold_continuation, take_continuation

    with verifier_installed():
        reference = issue("wipe", {"path": "/a"}, "alice", now=NOW, approval_id="c1")
        await _redeem(reference, arguments={"path": "/a"})
        hold_continuation(reference, DEFAULT_APPROVER)
        other = issue("wipe", {"path": "/b"}, "alice", now=NOW, approval_id="c1")
        late = NOW + timedelta(minutes=6)
        base = {"tool": "wipe", "caller": "alice", "now": NOW}
        # a proof for another call, another caller or past its expiry never continues it
        assert take_continuation(other, arguments={"path": "/b"}, **base) is None
        bob = {**base, "caller": "bob"}
        assert take_continuation(reference, arguments={"path": "/a"}, **bob) is None
        past = {**base, "now": late}
        assert take_continuation(reference, arguments={"path": "/a"}, **past) is None
        # held once: the first matching continuation runs, the second is refused
        hold_continuation(reference, DEFAULT_APPROVER)
        taken = take_continuation(reference, arguments={"path": "/a"}, **base)
        assert taken == DEFAULT_APPROVER
        assert take_continuation(reference, arguments={"path": "/a"}, **base) is None
        assert take_continuation("yes", arguments=None, **base) is None


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_an_approval_the_caller_gave_themselves_is_refused_and_not_spent() -> (
    None
):
    with verifier_installed() as verifier:
        reference = issue(
            "wipe", {}, "alice", now=NOW, approval_id="s1", approver="alice"
        )
        refused = await _refusal(reference)
        assert (refused.code, refused.state) == (
            "approval_self_approved",
            ApprovalState.REFUSED,
        )
        assert verifier.spent == set()
        assert "approval_self_approved" in APPROVAL_CODES


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_the_approver_is_visible_to_the_tool_it_admitted() -> None:
    from scion_sdk.mcp.approval import current_approver, gate_scope

    assert current_approver() is None
    with gate_scope("carol"):
        assert current_approver() == "carol"
    assert current_approver() is None


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
def test_the_child_process_launcher_installs_the_test_verifier_from_the_shared_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scion_sdk.mcp.approval import approval_verifier as installed_now
    from scion_sdk.testing import approval_launch

    seen: list[object] = []
    monkeypatch.setattr(
        "scion_sdk.testing.approval_launch.importlib.import_module",
        lambda name: type(
            "M", (), {"serve": staticmethod(lambda: seen.append(installed_now()))}
        ),
    )
    with pytest.raises(SystemExit, match="usage"):
        approval_launch.main(["pkg.mod:serve"])
    with pytest.raises(SystemExit, match="usage"):
        approval_launch.main([])
    with pytest.raises(SystemExit, match="usage"):
        approval_launch.main(["not-hex", "pkg.mod:serve"])
    try:
        approval_launch.main(["11" * 32, "pkg.mod:serve"])
        assert isinstance(seen[0], ApprovalTestVerifier)
    finally:
        set_approval_verifier(None)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_an_anonymous_caller_never_redeems_and_the_verifier_is_not_asked() -> (
    None
):
    with verifier_installed() as verifier:
        reference = issue("wipe", {}, "anonymous", now=NOW, approval_id="n1")
        refused = await _refusal(reference, caller="anonymous")
        assert (refused.code, refused.state) == (
            "approval_caller_anonymous",
            ApprovalState.REFUSED,
        )
        assert verifier.verified == [] and verifier.spent == set()
        named = issue("wipe", {}, "system", now=NOW, approval_id="n2")
        assert await _redeem(named, caller="system") is ApprovalState.SPENT


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_proof_for_one_served_tool_never_redeems_on_another_that_shares_its_method() -> (
    None
):
    calls: list[str] = []

    class Backend_:
        def wipe(self) -> str:
            """Wipe.

            DELETE /wipe
            """
            calls.append("wipe")
            return "wiped"

    mcp: FastMCP[Any] = FastMCP("share")
    mcp.add_middleware(_As())
    mcp.add_middleware(ToolContextMiddleware("share"))
    for service in ("first", "second"):
        register_tool_surface(
            mcp,
            service=service,
            client_cls=Backend_,
            get_client=Backend_,
            manifest=[
                {
                    "method": "wipe",
                    "http": "DELETE /wipe",
                    "owner_approval_required": True,
                }
            ],
        )
    with verifier_installed():
        async with Client(mcp) as client:
            proof = issue("first_wipe", {}, "alice")
            with pytest.raises(MCPError, match="approval_unbound"):
                await client.call_tool("second_wipe", {"approval_ref": proof})
            assert calls == []
            await client.call_tool(
                "first_wipe", {"approval_ref": proof, "confirm": True}
            )
            assert calls == ["wipe"]
