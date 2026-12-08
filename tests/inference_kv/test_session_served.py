"""Served proof: the decode loop applies the plan; a transport loss keeps it."""

from __future__ import annotations

from typing import Any

import pytest

from scion_sdk.inference_kv.session import (
    KV_REFUSAL_CODES,
    RENDITION_ORDER,
    AttentionReport,
    KvClient,
    KvEngineRefusal,
    KvSession,
    PromotionPlan,
    RenditionGet,
    RenditionPut,
    SessionEnd,
)


class FakeKVListener:
    """The engine client's seam: records every call, replays canned answers."""

    def __init__(self, answers: list[Any]) -> None:
        self._answers = list(answers)
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.put_refusal: str | None = None

    def put_rendition(self, block_hash: str, precision: str, data: bytes) -> str:
        self.calls.append(("put", (block_hash, precision, data)))
        if self.put_refusal is not None:
            raise KvEngineRefusal(self.put_refusal)
        return "stored" if precision == "q8" else "deduplicated"

    def get_rendition(self, block_hash: str, precision: str) -> bytes | None:
        self.calls.append(("get", (block_hash, precision)))
        return b"rendition-bytes"

    def report_attention(
        self,
        session: str,
        model_id: str,
        model_version: str,
        step: int,
        capacity_blocks: int,
        resident: tuple[str, ...],
        blocks: tuple[tuple[str, float], ...],
    ) -> dict[str, Any]:
        self.calls.append(
            (
                "attention",
                (
                    session,
                    model_id,
                    model_version,
                    step,
                    capacity_blocks,
                    resident,
                    blocks,
                ),
            )
        )
        answer = self._answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def end_session(self, session: str) -> None:
        self.calls.append(("end", (session,)))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R937")
def test_attention_report_applies_the_plan_and_a_transport_failure_keeps_the_promoted_set() -> (
    None
):
    answers: list[Any] = [
        {"step": 1, "promote": ["b1", "b2"], "demote": []},
        ConnectionResetError("the listener dropped the connection"),
        {"step": 3, "promote": ["b3"], "demote": ["b1"]},
        KvEngineRefusal("KV_SESSION_BUDGET_EXCEEDED"),
    ]
    listener = FakeKVListener(answers)
    assert isinstance(listener, KvClient)
    session = KvSession(listener, "decode-42", "model-x", "rev-1")

    # The connector stores the q8 rendition of a block before its
    # k2v1-g128 rendition.
    assert RENDITION_ORDER == ("q8", "k2v1-g128")
    first = session.put_rendition("b1", "q8", b"q8-bytes")
    second = session.put_rendition("b1", "k2v1-g128", b"kv-bytes")
    assert isinstance(first, RenditionPut)
    assert (first.disposition, second.disposition) == ("stored", "deduplicated")
    puts = [(h, p) for kind, (h, p, _) in listener.calls if kind == "put"]
    assert puts == [("b1", "q8"), ("b1", "k2v1-g128")]
    session.store_block("b2", b"q8-bytes", b"kv-bytes")

    # The attention mass of every block of the session, in token order,
    # with a step that never decreases; the answer's lists are applied.
    blocks = [("b1", 0.5), ("b2", 0.25)]
    report = session.report_attention(1, 8, ["b1", "b2"], blocks)
    assert isinstance(report, AttentionReport)
    assert report.plan == PromotionPlan(step=1, promote=("b1", "b2"), demote=())
    assert session.promoted == frozenset({"b1", "b2"})
    sent = listener.calls[-1][1]
    assert sent[:4] == ("decode-42", "model-x", "rev-1", 1)
    assert sent[6] == (("b1", 0.5), ("b2", 0.25))

    # A transport failure is no plan: the promoted set stays as it was.
    failed = session.report_attention(2, 8, ["b1", "b2"], blocks)
    assert failed.transport_failed is True
    assert failed.plan is None
    assert session.promoted == frozenset({"b1", "b2"})

    # The next report applies promote and demote.
    applied = session.report_attention(3, 8, ["b2"], blocks)
    assert applied.plan == PromotionPlan(step=3, promote=("b3",), demote=("b1",))
    assert session.promoted == frozenset({"b2", "b3"})

    # A step below the session's last step refuses without a send.
    before = len(listener.calls)
    stale = session.report_attention(0, 8, [], [])
    assert stale.refusal == "KV_ATTENTION_STEP_STALE"
    assert stale.plan is None
    assert len(listener.calls) == before
    assert session.promoted == frozenset({"b2", "b3"})

    # An engine refusal surfaces as a typed outcome and is never retried.
    refused = session.report_attention(4, 8, [], [])
    assert refused.refusal == "KV_SESSION_BUDGET_EXCEEDED"
    attentions = [kind for kind, _ in listener.calls if kind == "attention"]
    assert len(attentions) == 4  # one call per report, no retry
    assert session.promoted == frozenset({"b2", "b3"})

    # Every refusal the session can surface is in the closed set.
    for code in (
        "KV_PRECISION_UNSUPPORTED",
        "KV_PRECISION_UNAVAILABLE",
        "KV_PRECISION_BASE_MISSING",
        "KV_ATTENTION_REPORT_INVALID",
        "KV_ATTENTION_STEP_STALE",
        "KV_SESSION_BUDGET_EXCEEDED",
        "KV_MODEL_VERSION_MISMATCH",
    ):
        assert code in KV_REFUSAL_CODES

    # A precision the listener does not serve refuses without a send.
    bad_precision = session.put_rendition("b9", "fp4", b"x")
    assert bad_precision.refusal == "KV_PRECISION_UNSUPPORTED"
    # A block hash never contains ~ and is never empty.
    assert session.put_rendition("b~1", "q8", b"x").refusal == (
        "KV_ATTENTION_REPORT_INVALID"
    )
    assert session.put_rendition("", "q8", b"x").refusal == (
        "KV_ATTENTION_REPORT_INVALID"
    )
    # An engine refusal on a put surfaces, with no retry.
    listener.put_refusal = "KV_SESSION_BUDGET_EXCEEDED"
    assert session.put_rendition("b9", "q8", b"x").refusal == (
        "KV_SESSION_BUDGET_EXCEEDED"
    )
    assert (
        sum(1 for kind, call in listener.calls if kind == "put" and call[0] == "b9")
        == 1
    )
    listener.put_refusal = None

    # A read returns the rendition bytes; a miss is None, not a refusal.
    got = session.get_rendition("b1", "q8")
    assert isinstance(got, RenditionGet)
    assert got.data == b"rendition-bytes"
    assert got.refusal == ""

    # The session token is 1 to 128 characters of [A-Za-z0-9._-].
    for bad_token in ("", "x" * 129, "bad token!", "tab\ttoken"):
        with pytest.raises(ValueError):
            KvSession(listener, bad_token, "model-x", "rev-1")
    with pytest.raises(ValueError):
        KvSession(listener, "ok-token", "", "rev-1")

    # The session ends when it finishes; the local tally clears.
    end = session.end()
    assert isinstance(end, SessionEnd)
    assert end.ended is True
    assert listener.calls[-1] == ("end", ("decode-42",))
    assert session.promoted == frozenset()
