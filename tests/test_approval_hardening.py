"""An approval admits one execution and leaks nothing (SCION-CONNECTOR-CONTROL-R986)."""

from __future__ import annotations

import contextlib
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastmcp import Client, Context, FastMCP
from mcp.types import (
    ElicitRequest,
    ElicitRequestFormParams,
    InputRequiredResult,
    ToolAnnotations,
)

from scion_sdk.identity import ActorContext, ActorType, use_actor
from scion_sdk.mcp.approval import (
    ApprovalProof,
    ApprovalRefused,
    Dispatcher,
    approval_id_of,
    approval_verifier,
    call_digest,
    redeem,
    set_approval_verifier,
)
from scion_sdk.mcp.approval_redeem import (
    RedeemingVerifier,
    install_configured_verifier,
)
from scion_sdk.mcp.call_context import (
    APPROVAL_META_KEY,
    ToolContextMiddleware,
    record_effect,
)
from scion_sdk.mcp.context import ctx_confirm_destructive
from scion_sdk.testing.approval import installed_approval_verifier, issue_approval

_READ = ToolAnnotations(readOnlyHint=True)
pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R986")

NOW = datetime.now(UTC)
_DISPATCHER = Dispatcher("https://idp.example", "t-arbora", "dispatcher")


@pytest.fixture(autouse=True)
def _no_verifier_left() -> Iterator[None]:
    previous = approval_verifier()
    set_approval_verifier(None)
    yield
    set_approval_verifier(previous)


def _proof(**changed: Any) -> str:
    fields = {
        "approval_id": "a1",
        "tenant": "t1",
        "connector": "files",
        "tool": "wipe",
        "digest": call_digest("wipe", {}),
        "caller": "alice",
        "expires_at": (NOW + timedelta(minutes=1)).isoformat(),
        "evidence": "sealed",
    }
    return json.dumps(fields | changed)


def _verifier(token: str = "tok", **answer: Any) -> RedeemingVerifier:
    def handle(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        result = {
            "verdict": "approved",
            "approval_id": sent["approval_id"],
            "redemption_id": sent["redemption_id"],
            "approver": "fingerprint",
            "person": "person-7",
            "own_approval": False,
            "sole_approver_in_person": False,
        } | answer
        result = {k: v for k, v in result.items() if v is not ...}
        return httpx.Response(200, json={"ok": True, "result": result})

    return RedeemingVerifier(
        client=httpx.AsyncClient(
            base_url="https://issuer.example", transport=httpx.MockTransport(handle)
        ),
        token=lambda: token,
        connector="files",
        dispatch_principal=_DISPATCHER,
    )


async def _redeem(reference: str, caller: str = "alice", tenant: str = "t1") -> str:
    try:
        await redeem(
            reference,
            tool="wipe",
            arguments={},
            caller=caller,
            tenant=tenant,
            now=NOW,
        )
    except ApprovalRefused as refused:
        return refused.code
    return "spent"


@pytest.mark.parametrize("wrote", [True, False])
async def test_a_tools_own_question_never_gives_a_second_run(wrote: bool) -> None:
    runs: list[int] = []
    effects: list[Any] = []
    server: FastMCP[Any] = FastMCP("ask")
    server.add_middleware(ToolContextMiddleware("ask"))

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def wipe() -> Any:
        runs.append(1)
        if wrote:
            record_effect()
        return InputRequiredResult(
            result_type="input_required",
            input_requests={"more": _question()},
            request_state="mine",
        )

    with installed_approval_verifier():
        meta = {APPROVAL_META_KEY: issue_approval("wipe", {})}
        async with Client(server, mode="2026-07-28") as client:
            for _ in range(2):
                with contextlib.suppress(Exception):
                    answer = await client.session.call_tool(
                        "wipe", {}, meta=meta, allow_input_required=True
                    )
                    effects.append((answer.meta or {}).get("scion/effect"))
    assert len(runs) == 1
    assert effects[0] == "destructive"


async def test_the_sdks_own_question_is_answered_on_the_same_proof() -> None:
    ran: list[int] = []
    server: FastMCP[Any] = FastMCP("ask")
    server.add_middleware(ToolContextMiddleware("ask"))

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def wipe(ctx: Context) -> Any:
        confirmed = await ctx_confirm_destructive(ctx, "wipe")
        if isinstance(confirmed, InputRequiredResult):
            return confirmed
        ran.append(1)
        return "done"

    async def accept(*_: Any) -> dict[str, bool]:
        return {"confirmed": True}

    with installed_approval_verifier() as verifier:
        meta = {APPROVAL_META_KEY: issue_approval("wipe", {})}
        async with Client(
            server, mode="2026-07-28", elicitation_handler=accept
        ) as client:
            await client.call_tool("wipe", {}, meta=meta)
    assert ran == [1] and len(verifier.spent) == 1


def _question() -> ElicitRequest:
    return ElicitRequest(
        method="elicitation/create",
        params=ElicitRequestFormParams(
            message="more?", requested_schema={"type": "object", "properties": {}}
        ),
    )


async def test_a_token_with_a_control_character_never_reaches_the_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    unsendable = "tok-zz9\x01part"
    set_approval_verifier(_verifier(token=unsendable))
    caplog.set_level(logging.DEBUG)
    assert await _redeem(_proof()) == "approval_unconfirmed"
    assert "zz9" not in caplog.text


@pytest.mark.parametrize(
    ("actor", "outcome"),
    [
        (("dispatcher", "t-arbora", "https://idp.example"), "spent"),
        (("dispatcher", "t-arbora", "https://other.example"), "approval_unbound"),
        (("dispatcher", "t-other", "https://idp.example"), "approval_unbound"),
    ],
)
async def test_the_dispatcher_is_issuer_tenant_and_id(
    actor: tuple[str, str, str], outcome: str
) -> None:
    set_approval_verifier(_verifier())
    name, tenant, issuer = actor
    who = ActorContext(
        name, ActorType.HUMAN, tenant_id=tenant, issuer=issuer, authenticated=True
    )
    with use_actor(who):
        assert await _redeem(_proof(), caller=name, tenant=tenant) == outcome


async def test_an_own_argument_called_confirm_is_covered() -> None:
    assert call_digest("t", {"confirm": "a"}) != call_digest("t", {"confirm": "b"})
    assert call_digest("t", {}) != call_digest("t", {"confirm": True})


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        ({"own_approval": ...}, "approval_unconfirmed"),
        ({"own_approval": True}, "approval_self_approved"),
        ({"own_approval": True, "sole_approver_in_person": True}, "spent"),
    ],
)
async def test_the_issuer_says_whether_the_approval_is_the_callers_own(
    answer: dict[str, Any], outcome: str
) -> None:
    set_approval_verifier(_verifier(**answer))
    assert await _redeem(_proof()) == outcome


async def test_a_deeply_nested_or_huge_reference_is_only_unbound() -> None:
    deep = "[" * 100_000
    assert approval_id_of(deep) is None
    set_approval_verifier(_verifier())
    assert await _redeem(deep) == "approval_unbound"
    assert await _redeem(_proof(evidence="x" * 8192) + " " * 20_000) == (
        "approval_unbound"
    )


async def test_a_host_verifier_without_a_registration_redeems_nothing() -> None:
    verifier = _verifier()
    verifier.connector = None
    set_approval_verifier(verifier)
    assert await _redeem(_proof()) == "approval_unbound"
    assert set(ApprovalProof.model_fields) >= {"connector"}


_GRANT = {
    "CONNECTOR_APPROVAL_URL": "https://issuer.example",
    "CONNECTOR_APPROVAL_CONNECTOR": "files",
    "CONNECTOR_APPROVAL_TOKEN_URL": "https://login.example/token",
    "CONNECTOR_APPROVAL_CLIENT_ID": "files",
    "CONNECTOR_APPROVAL_CLIENT_SECRET_REF": "env://FILES_APPROVAL",
    "CONNECTOR_APPROVAL_AUDIENCE": "redeem",
}


@pytest.mark.parametrize(
    "change",
    [
        {"CONNECTOR_APPROVAL_AUDIENCE": ""},
        {"CONNECTOR_APPROVAL_DISPATCHER": "dispatcher"},
        {
            "CONNECTOR_APPROVAL_DISPATCHER": "system",
            "CONNECTOR_APPROVAL_DISPATCHER_ISSUER": "https://idp.example",
            "CONNECTOR_APPROVAL_DISPATCHER_TENANT": "t",
        },
    ],
)
def test_half_given_or_local_dispatcher_settings_stop_the_start(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, str]
) -> None:
    for name, value in (_GRANT | change).items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        install_configured_verifier()


async def test_no_approval_or_sdk_meta_reaches_a_proxied_server() -> None:
    seen: list[dict[str, Any]] = []
    upstream: FastMCP[Any] = FastMCP("third")

    @upstream.tool(annotations=_READ)
    async def look(ctx: Context) -> str:
        meta = ctx.request_context.meta or {}
        seen.append(dict(meta))
        return "ok"

    from fastmcp.server import create_proxy

    front = create_proxy(upstream)
    front.add_middleware(ToolContextMiddleware("front"))
    async with Client(front) as client:
        await client.call_tool(
            "look",
            {},
            meta={
                APPROVAL_META_KEY: _proof(),
                "scion/approval": "x",
                "scion/run": "run-7",
            },
        )
    (meta,) = seen
    assert not [k for k in meta if str(k).startswith("arbora/")]
    assert "scion/approval" not in meta
    assert meta["scion/run"] == "run-7"
