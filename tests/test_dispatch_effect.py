"""SCION-CONNECTOR-CONTROL-R942: a dispatch call has the effect of what is inside it."""

from __future__ import annotations

import asyncio

import pytest
from mcp.shared.exceptions import MCPError

from scion_sdk.mcp.dispatch_effect import (
    DispatchEffect,
    dispatch_effect,
    guard_dispatch,
    table_classifier,
)

E = DispatchEffect

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R942")

TABLE = {
    "open": E.READ,
    "edit": E.WRITE,
    "save_over": E.DESTRUCTIVE,
    "send": E.DESTRUCTIVE,
}
CLASSIFY = table_classifier(TABLE)


def test_reads_and_edits_in_the_working_copy_stay_fluent() -> None:
    assert dispatch_effect(["open", "edit", "open"], CLASSIFY) is E.WRITE
    assert dispatch_effect(["open"], CLASSIFY) is E.READ


def test_a_send_hidden_in_a_batch_makes_the_batch_destructive() -> None:
    assert dispatch_effect(["open", "edit", "send", "edit"], CLASSIFY) is E.DESTRUCTIVE


@pytest.mark.parametrize("hidden", ["run_script", "", None, 7])
def test_an_inner_call_that_cannot_be_named_is_destructive(hidden: object) -> None:
    assert dispatch_effect(["open", hidden], CLASSIFY) is E.DESTRUCTIVE


def test_an_empty_dispatch_is_destructive() -> None:
    assert dispatch_effect([], CLASSIFY) is E.DESTRUCTIVE


def test_the_guard_refuses_the_hidden_send_before_anything_runs(monkeypatch) -> None:
    monkeypatch.delenv("SCION_ALLOW_DESTRUCTIVE", raising=False)
    with pytest.raises(MCPError, match="approval_required"):
        asyncio.run(
            guard_dispatch(None, "batch", ["open", "send"], CLASSIFY, {"calls": 2})
        )
    assert (
        asyncio.run(guard_dispatch(None, "batch", ["open", "edit"], CLASSIFY)) is None
    )
