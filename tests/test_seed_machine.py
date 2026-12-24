"""Every edge and every refusal of a server's seed, and what each state serves."""

from __future__ import annotations

import logging
from itertools import product
from typing import Any

import pytest
from fastmcp import FastMCP
from fastmcp.resources import TextResource
from pydantic import AnyUrl

from scion_sdk.connector_hooks import Readiness
from scion_sdk.connector_lifecycle import LifecycleState
from scion_sdk.mcp.seed_machine import (
    SEED_EDGES,
    SeedEvent,
    SeedState,
    SeedTransitionRefused,
    ServerSeed,
    seed_transition,
)

SEED = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.11")
N, D, S, F = SeedState.NONE, SeedState.DEFERRED, SeedState.SERVED, SeedState.FAILED
DECLARED, BUILT = SeedEvent.DECLARED, SeedEvent.BUILT
YET, NOT = SeedEvent.NOT_BUILT_YET, SeedEvent.NOT_BUILT
EDGES = [
    (N, DECLARED, D),
    (D, DECLARED, D),
    (S, DECLARED, S),
    (F, DECLARED, D),
    (D, BUILT, S),
    (S, BUILT, S),
    (F, BUILT, S),
    (D, YET, D),
    (S, YET, D),
    (F, YET, F),
    (D, NOT, F),
    (S, NOT, F),
    (F, NOT, F),
]


@SEED
@pytest.mark.parametrize(("state", "event", "after"), EDGES)
def test_each_edge_leads_to_its_state(
    state: SeedState, event: SeedEvent, after: SeedState
) -> None:
    assert seed_transition(state, event) is after


@SEED
def test_the_table_holds_these_edges_and_no_other() -> None:
    assert {(s, e): t for s, e, t in EDGES} == SEED_EDGES


@SEED
@pytest.mark.parametrize(
    ("state", "event"),
    [pair for pair in product(SeedState, SeedEvent) if pair not in SEED_EDGES],
)
def test_an_event_that_a_state_does_not_know_is_refused(
    state: SeedState, event: SeedEvent
) -> None:
    with pytest.raises(SeedTransitionRefused, match="SEED_TRANSITION_ILLEGAL") as told:
        seed_transition(state, event)
    assert (told.value.from_state, told.value.event) == (state, event)


def _build(descriptors: list[dict[str, Any]]) -> tuple[list[Any], str]:
    name = descriptors[0]["name"]
    uri = f"seed://demo/{name}.ttl"
    return [TextResource(uri=AnyUrl(uri), name=uri, text=name)], f"digest-{name}"


async def _uris(mcp: Any) -> list[str]:
    return [str(resource.uri) for resource in await mcp.list_resources()]


@SEED
async def test_only_a_served_seed_has_resources_and_only_a_failed_one_is_reported(
    caplog: pytest.LogCaptureFixture,
) -> None:
    mcp: Any = FastMCP("demo", instructions="Own.")
    seed, answer = ServerSeed(), [{"name": "one"}]

    def source() -> list[dict[str, Any]]:
        if not answer:
            raise LookupError("a tool is missing")
        return list(answer)

    with pytest.raises(SeedTransitionRefused):
        seed.install(mcp, last=True)
    seed.declare(source, _build)
    assert seed.install(mcp, last=False) and seed.state is S
    assert await _uris(mcp) == ["seed://demo/one.ttl"]
    answer.clear()
    with caplog.at_level(logging.ERROR):
        assert not seed.install(mcp, last=False) and seed.state is D
        assert mcp.instructions == "Own." and not caplog.records
        assert not seed.install(mcp, last=True) and seed.state is F
        assert not seed.install(mcp, last=True)
    assert await _uris(mcp) == [] and seed.digest is None
    assert len(caplog.records) == 1 and "seed not built" in mcp.instructions
    answer.append({"name": "two"})
    assert seed.install(mcp, last=True) and seed.failure is None
    assert await _uris(mcp) == ["seed://demo/two.ttl"]
    assert mcp.instructions == "Own."


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R917.4")
def test_a_probe_holds_one_state_and_ready_follows_from_it() -> None:
    assert Readiness(True).state is LifecycleState.READY
    assert Readiness(False).state is LifecycleState.DEGRADED
    warming = Readiness(False, {"a": 1}, LifecycleState.WARMING)
    assert not warming.ready and warming.detail == {"a": 1}
    assert vars(warming).keys() == {"state", "detail"}
    with pytest.raises(ValueError, match="agree"):
        Readiness(True, lifecycle_state=LifecycleState.WARMING)
