"""An approval redeems once, for exactly one call, through the verifier port (SCION-CONNECTOR-CONTROL-R944)."""

from __future__ import annotations

import itertools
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
    return await redeem(
        reference, tool=tool, arguments=arguments or {}, caller=caller, now=now
    )


async def _refusal(reference: Any, **call: Any) -> ApprovalRefused:
    with pytest.raises(ApprovalRefused) as refused:
        await _redeem(reference, **call)
    return refused.value


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_proof_bound_to_this_call_redeems_once_and_is_spent() -> None:
    reference = issue("wipe", {"path": "/a"}, "alice", now=NOW)
    with verifier_installed() as verifier:
        state = await _redeem(reference, arguments={"path": "/a"})
        assert state is ApprovalState.SPENT and verifier.spent == {"approval-1"}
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
    reference = issue("wipe", {"path": "/a"}, "alice", now=NOW)
    with verifier_installed() as verifier:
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
    reference = issue("wipe", {}, "alice", now=NOW, lifetime=timedelta(minutes=1))
    with verifier_installed() as verifier:
        refused = await _refusal(reference, now=NOW + timedelta(minutes=1, seconds=1))
        assert (refused.code, refused.state) == (
            "approval_expired",
            ApprovalState.EXPIRED,
        )
        assert verifier.verified == [] and verifier.spent == set()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_evidence_the_verifier_rejects_is_refused_and_not_spent() -> None:
    reference = issue("wipe", {}, "alice", now=NOW).replace(
        '"evidence": "', '"evidence": "0'
    )
    with verifier_installed() as verifier:
        refused = await _refusal(reference)
        assert (refused.code, refused.state) == (
            "approval_unbound",
            ApprovalState.REFUSED,
        )
        assert verifier.verified == ["approval-1"] and verifier.spent == set()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_with_no_verifier_every_call_is_refused_approval_verifier_unconfigured() -> (
    None
):
    set_approval_verifier(None)
    assert approval_verifier() is None
    reference = issue("wipe", {}, "alice", now=NOW)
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
    with gate_scope():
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
    good = issue("wipe", {"path": "/a"}, "alice")
    with verifier_installed():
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
    set_approval_verifier(None)
    async with Client(mcp) as client:
        reference = issue("wipe", {}, "alice")
        assert "approval_verifier_unconfigured" in await _call(client, {}, reference)
    assert effects == []
