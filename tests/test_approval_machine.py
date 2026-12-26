"""An approval redeems once, for exactly one call, through the verifier port (SCION-CONNECTOR-CONTROL-R944)."""

from __future__ import annotations

import itertools
import sys
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from fastmcp import Client, FastMCP
from fastmcp.server import create_proxy
from fastmcp.server.middleware import Middleware
from fastmcp.server.providers import LocalProvider
from fastmcp.server.providers.addressing import hash_tool, hashed_backend_name
from fastmcp.server.transforms import Transform
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.identity import ActorContext, ActorType
from scion_sdk.mcp.action_split import split_action_tool
from scion_sdk.mcp.approval import (
    APPROVAL_CODES,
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
from scion_sdk.mcp.destructive import (
    destructive_actions,
    destructive_operation,
    honoured_previews,
)
from scion_sdk.mcp.dispatch_lookup import dispatched_tool, unknown_tool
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
        reference,
        tool=tool,
        arguments=arguments or {},
        caller=caller,
        tenant="t1",
        now=now,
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
async def test_every_argument_of_the_call_is_bound() -> None:
    assert isinstance(TestVerifier(), ApprovalVerifier)
    assert set(ApprovalProof.model_fields) == {
        "approval_id",
        "tenant",
        "connector",
        "tool",
        "digest",
        "caller",
        "expires_at",
        "evidence",
    }
    assert call_digest("t", {"a": 1}) != call_digest("t", {"a": 1, "confirm": True})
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
    reference = approval_verifier.issue(
        "wipe", {"path": "/a"}, caller="alice", tenant="t1"
    )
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

    @mcp.tool(
        annotations=ToolAnnotations(destructiveHint=False), meta={"effect": "write"}
    )
    async def peek() -> str:
        return "ok"

    assert await approval_gated_tools(mcp) == ["wipe"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_call_that_stopped_for_input_continues_once_on_the_same_proof() -> None:
    from scion_sdk.mcp.approval import hold_continuation, take_continuation

    me, bob = ("t1", "alice", ""), ("t1", "bob", "")
    held = {"asker": me, "question": "q1", "now": NOW}
    with verifier_installed():
        reference = issue("wipe", {"path": "/a"}, "alice", now=NOW, approval_id="c1")
        await _redeem(reference, arguments={"path": "/a"})
        hold_continuation(reference, DEFAULT_APPROVER, **held)
        other = issue("wipe", {"path": "/b"}, "alice", now=NOW, approval_id="c1")
        late = NOW + timedelta(minutes=6)
        base: dict[str, Any] = {"tool": "wipe", **held}
        path = {"path": "/a"}
        # another proof, asker, question or a late answer never continues it
        assert take_continuation(other, arguments={"path": "/b"}, **base) is None
        for wrong in ({"asker": bob}, {"question": "q2"}):
            assert take_continuation(reference, arguments=path, **base | wrong) is None
        past = base | {"now": late}
        assert take_continuation(reference, arguments=path, **past) is None
        # held once: the first matching answer runs, the second is refused
        hold_continuation(reference, DEFAULT_APPROVER, **held)
        assert take_continuation(reference, arguments=path, **base) == DEFAULT_APPROVER
        assert take_continuation(reference, arguments=path, **base) is None
        assert take_continuation("yes", arguments=None, **base) is None


@pytest.mark.parametrize(
    ("facts", "code"),
    [
        # the only approver, in person: the own approval passes
        ({"approver": "alice", "sole_approver_in_person": True}, None),
        # a second approver exists
        ({"approver": "alice"}, "approval_self_approved"),
        # an agent or a service approved
        ({"approver": "bot", "person": False}, "approval_not_a_person"),
        (
            {"approver": "alice", "person": False, "sole_approver_in_person": True},
            "approval_not_a_person",
        ),
    ],
)
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R986")
async def test_an_own_approval_counts_only_for_the_sole_person(
    facts: dict[str, Any], code: str | None
) -> None:
    with verifier_installed():
        reference = issue("wipe", {}, "alice", now=NOW, **facts)
        if code is None:
            redemption = await redeem(
                reference,
                tool="wipe",
                arguments={},
                caller="alice",
                tenant="t1",
                now=NOW,
            )
            assert redemption.approver == "alice"
        else:
            assert (await _refusal(reference)).code == code
    assert code is None or code in APPROVAL_CODES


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
                await client.call_tool(
                    "second_wipe", {}, meta={APPROVAL_META_KEY: proof}
                )
            assert calls == []
            await client.call_tool("first_wipe", {}, meta={APPROVAL_META_KEY: proof})
            assert calls == ["wipe"]


class _Fails:
    """Raises on the first lookup and answers the later ones, as a flaky source does."""

    def __init__(self) -> None:
        self.raised = False

    def once(self) -> None:
        if not self.raised:
            self.raised = True
            raise RuntimeError("the lookup is down")


class _FlakyTransform(Transform):
    def __init__(self, fails: _Fails) -> None:
        super().__init__()
        self._fails = fails

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        self._fails.once()
        return await call_next(name, version=version)


class _FlakyProvider(LocalProvider):
    def __init__(self, fails: _Fails) -> None:
        super().__init__()
        self._fails = fails

    async def _get_tool(self, name: str, version: Any = None) -> Any:
        self._fails.once()
        return await super()._get_tool(name, version)


async def _answer(client: Client, name: str, **call: Any) -> str:
    try:
        result = await client.call_tool(name, call.pop("arguments", {}), **call)
    except Exception as error:
        return str(error)
    return str(result.data)


def _tool(effects: list[str], label: str) -> Any:
    async def run() -> str:
        effects.append(label)
        return label

    return run


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_tool_lookup_that_raises_counts_as_destructive() -> None:
    mcp, effects = _served()
    mcp.add_transform(_FlakyTransform(_Fails()))
    async with Client(mcp) as client:
        answer = await _answer(client, "wipe")
    assert "approval_required" in answer and effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_destructive_tool_whose_provider_fails_the_lookup_never_runs() -> None:
    effects: list[str] = []
    provider = _FlakyProvider(_Fails())
    provider.tool(
        _tool(effects, "wiped"),
        name="wipe",
        annotations=ToolAnnotations(destructiveHint=True),
    )
    mcp, _ = _served()
    mcp.local_provider.remove_tool("wipe")
    mcp.add_provider(provider)
    async with Client(mcp) as client:
        answer = await _answer(client, "wipe")
    assert "Unknown tool" in answer and effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_an_unknown_tool_is_answered_as_unknown_not_as_unapproved() -> None:
    mcp, effects = _served()
    plain: FastMCP[Any] = FastMCP("gate")
    async with Client(mcp) as gated, Client(plain) as ungated:
        answer = await _answer(gated, "nothing")
        assert answer == await _answer(ungated, "nothing")
    assert "Unknown tool" in answer and "approval" not in answer and effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_read_tool_needs_no_approval_and_a_destructive_one_does() -> None:
    mcp, effects = _served()
    mcp.tool(
        _tool(effects, "read"),
        name="peek",
        annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False),
    )
    async with Client(mcp) as client:
        assert await _answer(client, "peek") == "read"
        assert "approval_required" in await _answer(client, "wipe")
    assert effects == ["read"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_the_gate_judges_the_version_the_call_runs() -> None:
    effects: list[str] = []
    mcp, _ = _served()
    for version, destructive in (("1", True), ("2", False)):
        mcp.tool(
            _tool(effects, version),
            name="tidy",
            version=version,
            annotations=ToolAnnotations(destructiveHint=destructive),
            meta={} if destructive else {"effect": "write"},
        )
    async with Client(mcp) as client:
        assert "approval_required" in await _answer(client, "tidy", version="1")
        assert await _answer(client, "tidy", version="2") == "2"
    assert effects == ["2"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944")
async def test_a_hashed_backend_name_reaches_the_same_gate() -> None:
    effects: list[str] = []
    mcp, _ = _served()
    mcp.tool(
        _tool(effects, "erased"),
        name="erase",
        annotations=ToolAnnotations(destructiveHint=True),
        meta={
            "ui": {"visibility": ["app"]},
            "fastmcp": {"tool_hash": hash_tool("ops", "erase")},
        },
    )
    async with Client(mcp) as client:
        answer = await _answer(client, hashed_backend_name("ops", "erase"))
    assert "approval_required" in answer and effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_the_lookup_tells_not_found_from_failed() -> None:
    mcp, _ = _served()
    missing = SimpleNamespace(name="nothing", meta=None)
    assert await dispatched_tool(mcp, missing) is None
    assert str(unknown_tool("nothing")) == "Unknown tool: 'nothing'"
    mcp.add_transform(_FlakyTransform(_Fails()))
    with pytest.raises(RuntimeError, match="lookup is down"):
        await dispatched_tool(mcp, missing)


def _guarded(server: FastMCP[Any]) -> FastMCP[Any]:
    server.add_middleware(_As())
    server.add_middleware(ToolContextMiddleware("gate"))
    return server


def _upstream(effects: list[str]) -> FastMCP[Any]:
    upstream: FastMCP[Any] = FastMCP("upstream")

    @upstream.tool(annotations=ToolAnnotations(destructiveHint=True))
    @destructive_operation(honours_dry_run=True)
    async def prune(dry_run: bool = False) -> str:
        effects.append(f"dry_run={dry_run}")
        return "done"

    return upstream


@pytest.mark.parametrize(
    "arguments",
    [{"dryRun": True}, {"dry_run": True, "dryRun": False}, {"dry_run": "true"}],
)
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_only_the_declared_preview_name_skips_approval(
    arguments: dict[str, Any],
) -> None:
    effects: list[str] = []
    with verifier_installed():
        async with Client(_guarded(_upstream(effects))) as client:
            assert "approval_required" in await _answer(
                client, "prune", arguments=arguments
            )
    assert effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_a_tool_that_does_not_declare_the_preview_needs_the_approval() -> None:
    server, effects = _served()
    with verifier_installed():
        async with Client(server) as client:
            for name in ("dry_run", "dryRun"):
                answer = await _answer(client, "wipe", arguments={name: True})
                assert "approval_required" in answer
    assert effects == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_a_tool_that_takes_further_arguments_needs_the_approval() -> None:
    effects: list[str] = []
    server: FastMCP[Any] = FastMCP("gate")

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    @destructive_operation(honours_dry_run=True)
    async def prune(dry_run: bool = False, params_json: str = "{}") -> str:
        effects.append(f"{dry_run}{params_json}")
        return "done"

    with verifier_installed():
        async with Client(_guarded(server)) as client:
            answer = await _answer(client, "prune", arguments={"dry_run": True})
    assert "approval_required" in answer and effects == []


@pytest.mark.parametrize("kind", ["proxied", "mounted"])
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_a_preview_another_server_declares_needs_the_approval(kind: str) -> None:
    effects: list[str] = []
    if kind == "proxied":
        server = create_proxy(_upstream(effects))
    else:
        server = FastMCP("front")
        server.mount(_upstream(effects))
    with verifier_installed():
        async with Client(_guarded(server)) as client:
            refused = await _answer(client, "prune", arguments={"dry_run": True})
            assert "approval_required" in refused and effects == []
            for approved, sent in (({}, {"dry_run": True}), ({"dry_run": True}, {})):
                answer = await _answer(
                    client,
                    "prune",
                    arguments=sent,
                    meta={APPROVAL_META_KEY: issue("prune", approved, "alice")},
                )
                assert "approval_unbound" in answer
            assert effects == []
            await client.call_tool(
                "prune",
                {"dry_run": True},
                meta={APPROVAL_META_KEY: issue("prune", {"dry_run": True}, "alice")},
            )
    assert effects == ["dry_run=True"]


@pytest.mark.parametrize("name", ["dry_run", "dryRun"])
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_an_undeclared_preview_argument_is_part_of_the_digest(name: str) -> None:
    for value in (True, False):
        assert call_digest("t", {"a": 1}) != call_digest("t", {"a": 1, name: value})
    with verifier_installed():
        refused = await _refusal(issue("wipe", {}, "alice"), arguments={name: True})
        assert refused.code == "approval_unbound"
        refused = await _refusal(issue("wipe", {name: True}, "alice"), arguments={})
        assert refused.code == "approval_unbound"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
def test_only_a_declared_false_default_binds_like_no_argument() -> None:
    declared = {"default_false_previews": ("dry_run",)}
    plain = call_digest("t", {}, **declared)
    assert plain == call_digest("t", {"dry_run": False}, **declared)
    assert plain != call_digest("t", {"dry_run": True}, **declared)
    assert plain != call_digest("t", {"dryRun": False}, **declared)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_an_approval_for_the_default_preview_is_refused_for_the_change() -> None:
    effects: list[str] = []
    server: FastMCP[Any] = FastMCP("gate")

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    @destructive_operation(honours_dry_run=True)
    async def prune(dry_run: bool = True) -> str:
        effects.append(f"dry_run={dry_run}")
        return "done"

    with verifier_installed():
        async with Client(_guarded(server)) as client:
            answer = await _answer(
                client,
                "prune",
                arguments={"dry_run": False},
                meta={APPROVAL_META_KEY: issue("prune", {}, "alice")},
            )
    assert "approval_unbound" in answer and effects == []


@pytest.mark.parametrize("approval_flagged", [True, False])
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R944.2")
async def test_a_method_with_further_arguments_is_never_run_as_a_preview(
    approval_flagged: bool,
) -> None:
    calls: list[dict[str, Any]] = []

    class Backend:
        @destructive_operation(honours_dry_run=True)
        def delete_things(
            self, name: str = "", dry_run: bool = False, **extra: Any
        ) -> str:
            """Delete things.

            DELETE /things
            """
            calls.append({**extra, "dry_run": dry_run})
            return "deleted"

    server: FastMCP[Any] = FastMCP("gate")
    register_tool_surface(
        server,
        service="gate",
        client_cls=Backend,
        get_client=Backend,
        manifest=[
            {
                "method": "delete_things",
                "http": "DELETE /things",
                "owner_approval_required": approval_flagged,
            }
        ],
    )
    async with Client(server) as client:
        answer = await _answer(
            client,
            "gate_delete_things",
            arguments={"params_json": '{"dry_run": true}'},
        )
    assert calls == [], answer


@pytest.mark.parametrize("approval_flagged", [True, False])
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R935")
async def test_a_method_that_only_takes_dry_run_is_not_waived(
    approval_flagged: bool,
) -> None:
    calls: list[bool] = []

    class Backend:
        def delete_things(self, dry_run: bool = False) -> str:
            """Delete things.

            DELETE /things
            """
            calls.append(dry_run)
            return "deleted"

    server: FastMCP[Any] = FastMCP("gate")
    register_tool_surface(
        server,
        service="gate",
        client_cls=Backend,
        get_client=Backend,
        manifest=[
            {
                "method": "delete_things",
                "http": "DELETE /things",
                "owner_approval_required": approval_flagged,
            }
        ],
    )
    with verifier_installed():
        async with Client(_guarded(server)) as client:
            answer = await _answer(
                client, "gate_delete_things", arguments={"dry_run": True}
            )
    assert calls == [], answer
    async with Client(server) as client:
        answer = await _answer(
            client, "gate_delete_things", arguments={"dry_run": True}
        )
    assert calls == [], answer


def _routed(effects: list[str]) -> Any:
    @destructive_actions("delete", "apply", honours_dry_run=("apply",))
    async def route(action: str = "", dry_run: bool = False) -> str:
        effects.append(f"{action} dry_run={dry_run}")
        return "done"

    return route


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R935")
async def test_a_routed_tool_is_waived_per_call_only_for_its_honouring_actions() -> (
    None
):
    effects: list[str] = []
    server: FastMCP[Any] = FastMCP("gate")
    server.tool(annotations=ToolAnnotations(destructiveHint=True))(_routed(effects))
    delete = {"action": "delete", "dry_run": True}
    with verifier_installed():
        async with Client(_guarded(server)) as client:
            answer = await _answer(client, "route", arguments=delete)
            assert "approval_required" in answer and effects == []
            answer = await _answer(
                client,
                "route",
                arguments=delete,
                meta={APPROVAL_META_KEY: issue("route", {"action": "delete"}, "alice")},
            )
            assert "approval_unbound" in answer and effects == []
            await _answer(
                client, "route", arguments={"action": "apply", "dry_run": True}
            )
    assert effects == ["apply dry_run=True"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R935")
async def test_a_routed_call_confirms_unless_its_action_honours_the_preview() -> None:
    effects: list[str] = []
    route = _routed(effects)
    await route(action="apply", dry_run=True)
    with pytest.raises(MCPError, match="approval_required"):
        await route(action="delete", dry_run=True)
    assert effects == ["apply dry_run=True"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R935")
def test_the_declaration_names_what_it_honours() -> None:
    route = _routed([])
    parameters = ("action", "dry_run")
    assert honoured_previews(route, parameters, "apply") == {"dry_run"}
    assert not honoured_previews(route, parameters, "delete")
    assert not honoured_previews(route, (*parameters, "params_json"), "apply")

    def plain(dry_run: bool = False) -> bool:
        return dry_run

    assert not honoured_previews(destructive_operation(plain), ("dry_run",))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R935")
def test_a_declaration_that_cannot_be_honoured_is_refused() -> None:
    def absent() -> None:
        return None

    def ignored(dry_run: bool = False) -> None:
        return None

    for target in (absent, ignored):
        with pytest.raises(ValueError, match="honours_dry_run"):
            destructive_operation(honours_dry_run=True)(target)
        with pytest.raises(ValueError, match="honours_dry_run"):
            destructive_actions("wipe", honours_dry_run=("wipe",))(target)
    with pytest.raises(ValueError, match="declared destructive actions"):
        destructive_actions("wipe", honours_dry_run=("read",))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R935")
async def test_a_split_action_tool_carries_the_declaration_of_its_action() -> None:
    effects: list[str] = []

    @destructive_actions("delete", "apply", honours_dry_run=("apply",))
    async def route(
        action: Literal["delete", "apply"] = "apply", dry_run: bool = False
    ) -> str:
        effects.append(f"{action} dry_run={dry_run}")
        return "done"

    server: FastMCP[Any] = FastMCP("gate")
    server.tool(route)
    tool = await server.get_tool("route")
    split_action_tool(server, "route", tool, operations={})
    with verifier_installed():
        async with Client(_guarded(server)) as client:
            answer = await _answer(client, "route_delete", arguments={"dry_run": True})
            assert "approval_required" in answer and effects == []
            await _answer(client, "route_apply", arguments={"dry_run": True})
    assert effects == ["apply dry_run=True"]
