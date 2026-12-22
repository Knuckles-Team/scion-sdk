"""SCION-SCM-R003.1 through R003.4: the frozen records, the verified
webhook normalization, the owner-approval flag and the normalizer
registration of the SCM feedback surface."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac as hmac_module
import json
import typing
from collections.abc import Mapping
from datetime import UTC, datetime

import pytest
from fastmcp import FastMCP
from pydantic import ValidationError

from scion_sdk.connector_hooks import RegistrationContext
from scion_sdk.mcp.method_tools import (
    APPROVAL_FLAG_MISSING,
    misstated_tools,
    register_method_tools,
)
from scion_sdk.mcp.tool_surface import registered_tools
from scion_sdk.scm import (
    ChangeProposalRef,
    CheckRunRecord,
    ReviewRecord,
    ReviewThreadRecord,
    ScmFeedbackEvent,
)
from scion_sdk.scm.events import (
    SCM_SCHEMES,
    ScmEventNormalizer,
    ScmWebhookRefused,
    register_scm_normalizer,
    verify_webhook,
)
from scion_sdk.scm.records import (
    SCM_FEEDBACK_KINDS,
    SCM_REVIEW_STATES,
    SCM_REVIEWER_KINDS,
    FeedbackKind,
    ReviewerKind,
    ReviewState,
)

NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
DIGEST = "b" * 64


def _proposal(**changes: object) -> ChangeProposalRef:
    data: dict[str, object] = {
        "provider": "github",
        "repository": "acme/widgets",
        "number": 42,
        "head_sha": "a" * 40,
        "base_ref": "main",
        "state": "open",
        "author": "octo",
        "changed_lines": 120,
    }
    data.update(changes)
    return ChangeProposalRef(**data)


def _review(**changes: object) -> ReviewRecord:
    data: dict[str, object] = {
        "id": "rev-1",
        "proposal": _proposal(),
        "reviewer": "octo",
        "reviewer_kind": "person",
        "state": "approved",
        "commit_sha": "c" * 40,
        "submitted_at": NOW,
        "run_key": "run-7",
    }
    data.update(changes)
    return ReviewRecord(**data)


def _event(**changes: object) -> ScmFeedbackEvent:
    data: dict[str, object] = {
        "event_id": "evt-1",
        "provider": "github",
        "kind": "review_submitted",
        "proposal": _proposal(),
        "actor": "octo",
        "actor_kind": "person",
        "at": NOW,
        "body_digest": DIGEST,
    }
    data.update(changes)
    return ScmFeedbackEvent(**data)


@pytest.mark.spec("SCION-SCM-R003.1")
def test_records_are_frozen_and_closed_sets_refuse_unknown_values() -> None:
    """Every record validates and refuses mutation; each closed set refuses
    an unknown value naming the field."""
    proposal = _proposal()
    review = _review()
    thread = ReviewThreadRecord(
        id="thr-1",
        proposal=proposal,
        path="src/app.py",
        line=10,
        resolved=False,
        comments=("make this typed",),
    )
    check_run = CheckRunRecord(
        id="chk-1",
        proposal=proposal,
        head_sha="a" * 40,
        name="mypy",
        status="completed",
        conclusion="success",
        url="https://ci.example.test/runs/7",
    )
    event = _event()
    for record in (proposal, review, thread, check_run, event):
        with pytest.raises(ValidationError, match="frozen"):
            record.__setattr__("provider", "gitlab")  # type: ignore[attr-defined]

    assert SCM_REVIEWER_KINDS == ("person", "automated")
    assert SCM_REVIEW_STATES == (
        "approved",
        "changes_requested",
        "commented",
        "dismissed",
    )
    assert SCM_FEEDBACK_KINDS == (
        "check_changed",
        "review_submitted",
        "review_comment",
        "conversation_comment",
        "proposal_merged",
        "proposal_closed",
        "proposal_reopened",
        "head_pushed",
    )
    assert typing.get_type_hints(ReviewRecord)["reviewer_kind"] == ReviewerKind
    assert typing.get_type_hints(ReviewRecord)["state"] == ReviewState
    assert typing.get_type_hints(ScmFeedbackEvent)["kind"] == FeedbackKind

    with pytest.raises(ValidationError, match="reviewer_kind"):
        _review(reviewer_kind="committee")
    with pytest.raises(ValidationError, match="state"):
        _review(state="merged")
    with pytest.raises(ValidationError, match="kind"):
        _event(kind="release_published")
    with pytest.raises(ValidationError, match="body_digest"):
        _event(body_digest="short")
    with pytest.raises(ValidationError, match="head_sha"):
        _proposal(head_sha="not a sha")


class _StubNormalizer:
    """A connector-side normalizer over a two-action provider payload."""

    provider = "github"

    def normalize(self, headers: Mapping[str, str], body: bytes) -> ScmFeedbackEvent:
        action = json.loads(body)["action"]
        kinds: dict[str, str] = {"pull_request": "proposal_merged"}
        kind = kinds.get(action)
        if kind is None:
            raise ScmWebhookRefused(
                "SCM_EVENT_UNSUPPORTED", "webhook event type is unsupported"
            )
        return ScmFeedbackEvent(
            event_id="evt-2",
            provider="github",
            kind=kind,
            proposal=_proposal(),
            actor="octo",
            actor_kind="person",
            at=NOW,
            body_digest=DIGEST,
        )


@pytest.mark.spec("SCION-SCM-R003.2")
def test_verifier_refuses_bad_signatures_in_constant_time_and_unknown_events(
    monkeypatch,
) -> None:
    """A valid signature or token passes; every other delivery is refused
    with the typed code, in constant time, without the secret in the
    message; the normalizer refuses unsupported event types without
    emitting an event."""
    monkeypatch.setenv("SCM_WEBHOOK_SECRET", "s3cret")
    secret_ref = "env://SCM_WEBHOOK_SECRET"
    body = b'{"action": "pull_request"}'
    signature = "sha256=" + hmac_module.new(b"s3cret", body, hashlib.sha256).hexdigest()
    headers = {"x-hub-signature-256": signature}

    compare_calls: list[tuple[str, str]] = []
    real = hmac_module.compare_digest

    def spy(a: str, b: str) -> bool:
        compare_calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(hmac_module, "compare_digest", spy)

    # The valid hmac_sha256 signature and the valid shared token pass.
    verify_webhook("hmac_sha256", secret_ref, headers, body)
    verify_webhook("shared_token", secret_ref, {"X-Gitlab-Token": "s3cret"}, body)
    assert len(compare_calls) == 2  # both comparisons ran compare_digest

    # Missing or wrong signature, token, or an unknown scheme refuses.
    bad = (
        ("hmac_sha256", {}, body),
        ("hmac_sha256", {"X-Hub-Signature-256": "sha256=" + "0" * 64}, body),
        ("shared_token", {"X-Gitlab-Token": "wrong"}, body),
        ("shared_token", {}, body),
        ("mtls", headers, body),
    )
    for scheme, hdrs, b in bad:
        with pytest.raises(ScmWebhookRefused) as failure:
            verify_webhook(scheme, secret_ref, hdrs, b)
        assert failure.value.code == "SCM_SIGNATURE_INVALID"
        assert "s3cret" not in str(failure.value)

    # The stub normalizer implements the protocol; unknown types refuse.
    stub = _StubNormalizer()
    assert isinstance(stub, ScmEventNormalizer)
    assert stub.normalize(headers, body).kind == "proposal_merged"
    with pytest.raises(ScmWebhookRefused) as failure:
        stub.normalize(headers, b'{"action": "release_published"}')
    assert failure.value.code == "SCM_EVENT_UNSUPPORTED"

    assert SCM_SCHEMES == ("hmac_sha256", "shared_token")


@pytest.mark.spec("SCION-SCM-R003.3")
async def test_merge_tools_need_the_flag_and_refuse_without_approval_ref() -> None:
    """A merge method without the flag is served, needs the owner's approval all
    the same and is named by the check; a flagged tool carries the flag in its metadata and refuses a call without
    approval_ref before it calls the client."""
    calls: list[tuple[str, int]] = []

    class MergeApi:
        def merge_pull_request(self, number: int = 1) -> str:
            """Merge the pull request."""
            calls.append(("merge_pull_request", number))
            return f"merged {number}"

    # A missing flag never stops the start, and nothing lowers the tool.
    for http in ({}, {"http": "POST /merge"}):
        mcp = FastMCP("demo")
        entry = {"method": "merge_pull_request", **http}
        register_method_tools(
            mcp, MergeApi, lambda: MergeApi(), prefix="demo", manifest=[entry]
        )
        unflagged = registered_tools(mcp)["demo_merge_pull_request"]
        assert unflagged.meta["owner_approval_required"] is True
        assert unflagged.annotations.destructive_hint is True
        assert misstated_tools([unflagged]) == {
            "demo_merge_pull_request": APPROVAL_FLAG_MISSING
        }
        refused = await unflagged.fn(number=7, ctx=None)
        assert refused["code"] == "approval_gate_required"
    assert calls == []

    # Reads and cancel_/disable_ names are exempt from the rule.
    class ExemptApi:
        def list_merged_pull_requests(self) -> list[str]:
            """GET /pulls: list the merged pull requests."""
            return []

        def cancel_merge_queue(self) -> str:
            """Cancel the merge queue."""
            return "cancelled"

        def disable_merge_bot(self) -> str:
            """Disable the merge bot."""
            return "disabled"

    mcp_exempt = FastMCP("exempt")
    names = register_method_tools(
        mcp_exempt, ExemptApi, lambda: ExemptApi(), prefix="demo"
    )
    assert set(names) == {
        "demo_list_merged_pull_requests",
        "demo_cancel_merge_queue",
        "demo_disable_merge_bot",
    }

    # Flagged, the merge tool carries the flag in its metadata.
    manifest = [
        {
            "method": "merge_pull_request",
            "http": "POST /merge",
            "owner_approval_required": True,
        }
    ]
    mcp_flagged = FastMCP("flagged")
    register_method_tools(
        mcp_flagged, MergeApi, lambda: MergeApi(), prefix="demo", manifest=manifest
    )
    tool = registered_tools(mcp_flagged)["demo_merge_pull_request"]
    assert tool.meta == {"effect": "destructive", "owner_approval_required": True}

    # Without the serving gate the call is refused; the client is never called.
    refused = await tool.fn(number=7, ctx=None)
    assert refused["cancelled"] is True
    assert refused["operation"] == "merge_pull_request"
    assert refused["code"] == "approval_gate_required"
    assert calls == []
    # The tool takes no approval as an argument (SCION-CONNECTOR-CONTROL-R986).
    assert "approval_ref" not in tool.parameters["properties"]


def _context(server: FastMCP) -> RegistrationContext:
    return RegistrationContext(
        server=server,
        name="scm-demo",
        version="0.0.0",
        settings=argparse.Namespace(),
        client_factory=None,
        auth=None,
    )


@pytest.mark.spec("SCION-SCM-R003.4")
async def test_registration_adds_one_normalize_tool(monkeypatch) -> None:
    """The registration adds one read tool per connector that verifies the
    delivery, resolves the secret from the setting, and refuses without
    emitting an event."""
    monkeypatch.setenv("SCM_WEBHOOK_SECRET", "s3cret")
    monkeypatch.delenv("SCM_WEBHOOK_SECRET_REF", raising=False)

    deliveries: list[tuple[Mapping[str, str], bytes]] = []

    class _RecordingNormalizer(_StubNormalizer):
        def normalize(
            self, headers: Mapping[str, str], body: bytes
        ) -> ScmFeedbackEvent:
            deliveries.append((dict(headers), body))
            return super().normalize(headers, body)

    normalizer = _RecordingNormalizer()
    server = FastMCP("scm-demo")
    register_scm_normalizer(normalizer)(_context(server))
    tools = registered_tools(server)
    assert set(tools) == {"scm_demo_normalize_scm_event"}
    tool = tools["scm_demo_normalize_scm_event"]

    # While the setting is empty the tool refuses with SCM_SECRET_UNSET
    # and nothing is normalized.
    refused = await tool.fn(headers={}, body="")
    assert refused == {
        "refused": True,
        "code": "SCM_SECRET_UNSET",
        "reason": "the SCM_WEBHOOK_SECRET_REF setting is empty",
    }
    assert deliveries == []

    raw = b'{"action": "pull_request"}'
    encoded = base64.b64encode(raw).decode()
    signature = "sha256=" + hmac_module.new(b"s3cret", raw, hashlib.sha256).hexdigest()
    signed = {"X-Hub-Signature-256": signature}

    # The secret ref from the setting verifies the delivery; one event.
    monkeypatch.setenv("SCM_WEBHOOK_SECRET_REF", "env://SCM_WEBHOOK_SECRET")
    event = await tool.fn(headers=signed, body=encoded)
    assert event["event_id"] == "evt-2"
    assert event["kind"] == "proposal_merged"
    assert deliveries == [(signed, raw)]

    # A wrong signature refuses with SCM_SIGNATURE_INVALID before the
    # normalizer is reached, so no delivery is recorded.
    bad = await tool.fn(
        headers={"X-Hub-Signature-256": "sha256=" + "0" * 64}, body=encoded
    )
    assert bad["code"] == "SCM_SIGNATURE_INVALID"
    assert len(deliveries) == 1

    # An unsupported event type reaches the normalizer, which refuses with
    # SCM_EVENT_UNSUPPORTED; no event results.
    unknown_raw = b'{"action": "release_published"}'
    unknown_sig = (
        "sha256=" + hmac_module.new(b"s3cret", unknown_raw, hashlib.sha256).hexdigest()
    )
    unknown = await tool.fn(
        headers={"X-Hub-Signature-256": unknown_sig},
        body=base64.b64encode(unknown_raw).decode(),
    )
    assert unknown == {
        "refused": True,
        "code": "SCM_EVENT_UNSUPPORTED",
        "reason": "webhook event type is unsupported",
    }
    assert deliveries[-1] == ({"X-Hub-Signature-256": unknown_sig}, unknown_raw)
    assert "event_id" not in unknown
