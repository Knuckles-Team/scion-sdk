"""A connector process redeems a proof at its issuer (SCION-CONNECTOR-CONTROL-R986)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client, FastMCP
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.identity import ActorContext, ActorType, use_actor
from scion_sdk.mcp.approval import (
    CONFIGURE_HINT,
    ApprovalProof,
    ApprovalRefused,
    ApprovalVerdict,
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
from scion_sdk.mcp.call_context import APPROVAL_META_KEY, ToolContextMiddleware

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R986")

NOW = datetime(2026, 1, 1, tzinfo=UTC)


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


def _yes(sent: dict[str, Any], **changed: Any) -> dict[str, Any]:
    result = {
        "verdict": "approved",
        "approval_id": sent["approval_id"],
        "redemption_id": sent["redemption_id"],
        "approver": "fingerprint",
        "person": "person-7",
        "own_approval": False,
        "sole_approver_in_person": False,
    }
    return {"ok": True, "result": result | changed, "meta": {}}


@pytest.fixture(autouse=True)
def _no_verifier_left() -> Iterator[None]:
    previous = approval_verifier()
    set_approval_verifier(None)
    yield
    set_approval_verifier(previous)


def _install(
    answer: Callable[[httpx.Request], httpx.Response],
) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    client = httpx.AsyncClient(
        base_url="https://issuer.example", transport=httpx.MockTransport(handle)
    )
    set_approval_verifier(
        RedeemingVerifier(
            client=client,
            token=lambda: "connector-token",
            connector="files",
            dispatch_principal=Dispatcher("https://idp", "own", "dispatcher"),
        )
    )
    return seen


def _answers(status: int = 200, **changed: Any) -> Callable[..., httpx.Response]:
    return lambda request: httpx.Response(
        status, json=_yes(json.loads(request.content), **changed)
    )


async def _redeem(reference: str, *, caller: str = "alice", tenant: str = "t1") -> str:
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


async def test_one_request_with_the_connectors_own_token_redeems_the_proof() -> None:
    seen = _install(_answers())
    assert await _redeem(_proof()) == "spent"
    (request,) = seen
    assert request.url.path == "/api/v1/ops/approvals.redeem"
    assert request.headers["Authorization"] == "Bearer connector-token"
    sent = json.loads(request.content)
    assert set(sent) == {*ApprovalProof.model_fields, "redemption_id"}


@pytest.mark.parametrize(
    "answer",
    [
        _answers(503),
        _answers(verdict="maybe"),
        _answers(approval_id="other"),
        _answers(redemption_id="other"),
        _answers(person=True),
        _answers(person=None),
        _answers(sole_approver_in_person="yes"),
        lambda request: httpx.Response(302, headers={"Location": "https://else"}),
        lambda request: httpx.Response(200, content=b"<html>"),
        lambda request: httpx.Response(
            403, json={"ok": False, "error": {"code": "POLICY_DENIED"}}
        ),
    ],
)
async def test_an_unclear_answer_refuses_and_is_not_asked_again(
    answer: Callable[[httpx.Request], httpx.Response],
) -> None:
    seen = _install(answer)
    assert await _redeem(_proof()) == "approval_unconfirmed"
    assert len(seen) == 1


async def test_an_unreachable_issuer_refuses() -> None:
    def away(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("away", request=request)

    _install(away)
    assert await _redeem(_proof()) == "approval_unconfirmed"


async def test_the_issuers_refusal_refuses() -> None:
    error = {"ok": False, "error": {"code": "APPROVAL_REQUIRED", "retryable": True}}
    seen = _install(lambda request: httpx.Response(409, json=error))
    assert await _redeem(_proof()) == "approval_unbound"
    assert len(seen) == 1


async def test_only_the_dispatcher_may_call_for_another_caller() -> None:
    seen = _install(_answers())
    assert await _redeem(_proof(), caller="mallory") == "approval_unbound"
    assert await _redeem(_proof(), tenant="t2") == "approval_unbound"
    assert await _redeem(_proof(connector="other")) == "approval_unbound"
    assert seen == []
    who = ActorContext(
        "dispatcher",
        ActorType.HUMAN,
        tenant_id="own",
        issuer="https://idp",
        authenticated=True,
    )
    with use_actor(who):
        assert await _redeem(_proof(), caller="dispatcher", tenant="own") == "spent"


async def test_an_argument_that_is_not_plain_json_is_never_bound() -> None:
    _install(_answers())
    with pytest.raises(ApprovalRefused):
        await redeem(
            _proof(),
            tool="wipe",
            arguments={"size": float("nan")},
            caller="alice",
            tenant="t1",
            now=NOW,
        )
    with pytest.raises((TypeError, ValueError)):
        call_digest("wipe", {"when": NOW})


async def test_the_approvers_facts_decide_and_an_unknown_one_is_harmless() -> None:
    _install(_answers(note="later"))
    assert await _redeem(_proof()) == "spent"
    _install(_answers(person=""))
    assert await _redeem(_proof()) == "approval_not_a_person"
    _install(_answers(person="alice"))
    assert await _redeem(_proof()) == "approval_self_approved"
    _install(_answers(person="alice", sole_approver_in_person=True))
    assert await _redeem(_proof()) == "spent"
    facts = {
        "approver": "a",
        "person": "p",
        "own_approval": False,
        "sole_approver_in_person": False,
    }
    assert ApprovalVerdict.model_validate(facts).person == "p"


def test_only_the_identifier_of_a_reference_may_be_logged() -> None:
    assert approval_id_of(_proof()) == "a1"
    assert approval_id_of("a-bare-reference") is None
    assert approval_id_of(None) is None


async def test_without_an_issuer_a_destructive_tool_names_the_settings() -> None:
    server: FastMCP[Any] = FastMCP("alone")
    server.add_middleware(ToolContextMiddleware("alone"))

    @server.tool(annotations=ToolAnnotations(destructiveHint=True))
    async def wipe() -> str:
        return "wiped"

    async with Client(server) as client:
        with pytest.raises(Exception, match="approval_verifier_unconfigured") as raised:
            await client.call_tool("wipe", {}, meta={APPROVAL_META_KEY: _proof()})
    error = raised.value
    assert isinstance(error, MCPError)
    assert error.error.data["configure"] == CONFIGURE_HINT


_SETTINGS = {
    "CONNECTOR_APPROVAL_URL": "https://issuer.example",
    "CONNECTOR_APPROVAL_TOKEN_URL": "https://login.example/token",
    "CONNECTOR_APPROVAL_CLIENT_ID": "files",
    "CONNECTOR_APPROVAL_CLIENT_SECRET_REF": "env://FILES_APPROVAL",
    "CONNECTOR_APPROVAL_CONNECTOR": "files",
    "CONNECTOR_APPROVAL_AUDIENCE": "redeem",
}


def test_the_deployment_settings_install_the_verifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in _SETTINGS:
        monkeypatch.delenv(name, raising=False)
    install_configured_verifier()
    assert approval_verifier() is None
    monkeypatch.setenv("CONNECTOR_APPROVAL_URL", "https://issuer.example")
    with pytest.raises(ValueError, match="half configured"):
        install_configured_verifier()
    for name, value in _SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("CONNECTOR_APPROVAL_URL", "http://issuer.example")
    with pytest.raises(ValueError):
        install_configured_verifier()
    monkeypatch.setenv("CONNECTOR_APPROVAL_URL", "https://issuer.example")
    install_configured_verifier()
    installed = approval_verifier()
    assert isinstance(installed, RedeemingVerifier)
    assert installed.connector == "files" and installed.dispatch_principal is None
    install_configured_verifier()
    assert approval_verifier() is installed


def test_a_token_file_is_read_for_every_redemption(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    token = tmp_path / "token"
    token.write_text("first\n")
    for name in _SETTINGS:
        monkeypatch.delenv(name, raising=False)
    for name in ("CONNECTOR_APPROVAL_URL", "CONNECTOR_APPROVAL_CONNECTOR"):
        monkeypatch.setenv(name, _SETTINGS[name])
    monkeypatch.setenv("CONNECTOR_APPROVAL_TOKEN_FILE", str(token))
    install_configured_verifier()
    installed = approval_verifier()
    assert isinstance(installed, RedeemingVerifier)
    assert installed._token() == "first"
    token.write_text("second\n")
    assert installed._token() == "second"
