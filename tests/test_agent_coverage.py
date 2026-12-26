"""Everything that a connector serves belongs to one of its agents (R961.1, R961.2)."""

from __future__ import annotations

import random
import time
from types import SimpleNamespace
from typing import Any

import pytest

from scion_sdk.surface_contracts.coverage import (
    AgentCoverage,
    ConnectorSurface,
    agent_coverage,
    asks_a_person,
    expanded_agent,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.1")
FINDINGS = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.2")
GROUPS = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R048.1")

TOOLS = ("film_get", "film_delete", "show_get", "show_delete")


def _agent(*tools: str, **more: Any) -> dict[str, Any]:
    return {"agent": {"tools": list(tools), **more}}


def _surface(prompts: dict[str, Any], **more: Any) -> ConnectorSurface:
    served = {"tools": frozenset(TOOLS), **more}
    return ConnectorSurface(connector="demo-mcp", prompts=prompts, **served)


def _codes(covered: AgentCoverage) -> list[tuple[str, str, str]]:
    return [(f.code, f.name, f.agent) for f in covered.findings]


def test_a_covered_connector_has_no_finding_and_full_numbers() -> None:
    surface = _surface(
        {
            "film": _agent("film_get", "film_delete", skills=["films"]),
            "show": _agent("show_get", "show_delete", resources=["data://demo/shows"]),
        },
        skills=frozenset({"films"}),
        resources=frozenset({"data://demo/shows"}),
    )
    covered = agent_coverage(surface)
    assert covered.findings == ()
    assert covered.counts == {
        "tool": (4, 4),
        "skill": (1, 1),
        "resource": (1, 1),
        "prompt": (2, 2),
    }


@FINDINGS
def test_each_name_without_an_agent_is_a_finding_with_its_repair() -> None:
    surface = _surface(
        {"film": _agent("film_get", "film_delete"), "note": {"title": "Note"}},
        skills=frozenset({"films"}),
        resources=frozenset({"data://demo/shows"}),
    )
    covered = agent_coverage(surface)
    assert _codes(covered) == [
        ("PROMPT_WITHOUT_AGENT", "note", ""),
        ("RESOURCE_WITHOUT_AGENT", "data://demo/shows", ""),
        ("SKILL_WITHOUT_AGENT", "films", ""),
        ("TOOL_WITHOUT_AGENT", "show_delete", ""),
        ("TOOL_WITHOUT_AGENT", "show_get", ""),
    ]
    assert covered.counts["tool"] == (2, 4) and covered.counts["prompt"] == (1, 2)
    assert all(f.connector == "demo-mcp" and f.repair for f in covered.findings)


@FINDINGS
def test_each_name_that_is_not_served_is_a_finding() -> None:
    gone = _agent("gone", skills=["lost"], resources=["data://demo/none"])
    covered = agent_coverage(_surface({"all": _agent(*TOOLS), "old": gone}))
    assert _codes(covered) == [
        ("AGENT_RESOURCE_UNSERVED", "data://demo/none", "old"),
        ("AGENT_SKILL_UNSERVED", "lost", "old"),
        ("AGENT_TOOL_UNSERVED", "gone", "old"),
        ("AGENT_WITHOUT_TOOLS", "old", "old"),
    ]


@FINDINGS
def test_an_agent_may_name_the_registry_tools_of_a_server_with_upstreams() -> None:
    agents = {"all": _agent(*TOOLS, "registry_activate")}
    assert _codes(agent_coverage(_surface(agents))) == [
        ("AGENT_TOOL_UNSERVED", "registry_activate", "all")
    ]
    added = frozenset({"registry_activate", "registry_status"})
    assert _codes(agent_coverage(_surface(agents, registry=added))) == []


def test_shuffled_input_gives_the_same_result() -> None:
    names = [f"t_{n}" for n in range(50)]
    want = None
    for seed in range(5):
        random.Random(seed).shuffle(names)
        prompts = {n: _agent(n, "gone") for n in names[:]}
        kept = dict(sorted(prompts.items())[:20])
        order = list(kept.items())
        random.Random(seed).shuffle(order)
        got = agent_coverage(_surface(dict(order), tools=frozenset(names))).report()
        want = want or got
        assert got == want


def test_ten_thousand_tools_are_judged_within_five_seconds() -> None:
    names = frozenset(f"area{n % 40}_op_{n}" for n in range(10_000))
    surface = ConnectorSurface("big", names)
    agents = {
        f"a{n}": {"agent": expanded_agent({"tools": [f"area{n}_*"]}, surface)}
        for n in range(40)
    }
    start = time.process_time()
    covered = agent_coverage(ConnectorSurface("big", names, prompts=agents))
    assert covered.findings == () and covered.counts["tool"] == (10_000, 10_000)
    assert time.process_time() - start < 5


def _expanded(agent: dict[str, Any], **more: Any) -> dict[str, Any]:
    surface = _surface({}, asks=frozenset({"film_delete", "show_delete"}), **more)
    return expanded_agent(agent, surface)


@GROUPS
def test_a_group_becomes_exact_names_and_its_destructive_tools_ask() -> None:
    block = _expanded(
        {
            "tools": ["film_*", "show_get"],
            "skills": ["film-*"],
            "guardrails": {"approval_required": ["call film_get"], "never": ["Guess."]},
        },
        skills=frozenset({"film-care", "show-care"}),
    )
    assert block["tools"] == ["film_delete", "film_get", "show_get"]
    assert block["skills"] == ["film-care"]
    assert block["patterns"] == {"tools": ["film_*"], "skills": ["film-*"]}
    assert block["guardrails"] == {
        "approval_required": ["call film_get", "film_delete"],
        "never": ["Guess."],
    }


DEVELOPMENT = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.12")


def _marked(*marked: str, held: str = "films") -> AgentCoverage:
    prompts = {"all": _agent(*TOOLS, skills=[held])}
    skills = frozenset({"films", *marked})
    return agent_coverage(
        _surface(prompts, skills=skills, development=frozenset(marked))
    )


@DEVELOPMENT
def test_the_skill_about_the_connector_itself_is_held_and_listed() -> None:
    covered = _marked("change-me")
    assert covered.findings == () and covered.counts["skill"] == (2, 2)
    assert covered.report()["development"] == ["change-me"]


@DEVELOPMENT
def test_the_mark_hides_no_ordinary_skill() -> None:
    both = _marked("change-me", "operate")
    assert _codes(both) == [
        ("DEVELOPMENT_SKILL_NOT_ALONE", "change-me", ""),
        ("DEVELOPMENT_SKILL_NOT_ALONE", "operate", ""),
        ("SKILL_WITHOUT_AGENT", "change-me", ""),
        ("SKILL_WITHOUT_AGENT", "operate", ""),
    ]
    assert _codes(_marked("films")) == [("DEVELOPMENT_SKILL_IN_USE", "films", "")]


@GROUPS
def test_a_block_without_a_group_is_left_as_it_is() -> None:
    agent = {"tools": ["show_get", "film_delete"], "guardrails": {"never": ["Guess."]}}
    assert _expanded(agent) == agent


@GROUPS
def test_the_check_says_what_each_pattern_brought_in() -> None:
    surface = _surface({"film": {"agent": _expanded({"tools": ["film_*"]})}})
    covered = agent_coverage(surface)
    assert covered.patterns == {("film", "tool", "film_*"): ("film_delete", "film_get")}
    assert covered.report()["patterns"] == [
        {
            "agent": "film",
            "kind": "tool",
            "pattern": "film_*",
            "names": ["film_delete", "film_get"],
        }
    ]


@FINDINGS
@pytest.mark.parametrize(
    ("pattern", "tools", "code"),
    [
        ("*", TOOLS, "AGENT_PATTERN_OPEN"),
        ("?ilm_*", TOOLS, "AGENT_PATTERN_OPEN"),
        ("[fs]*", TOOLS, "AGENT_PATTERN_OPEN"),
        ("demo_*", ("demo_film_get", "demo_show_get"), "AGENT_PATTERN_OPEN"),
        ("song_*", TOOLS, "AGENT_PATTERN_EMPTY"),
    ],
)
def test_an_open_or_an_empty_pattern_is_a_finding(
    pattern: str, tools: tuple[str, ...], code: str
) -> None:
    served = _surface({}, tools=frozenset(tools))
    block = expanded_agent({"tools": [pattern]}, served)
    covered = agent_coverage(_surface({"a": {"agent": block}}, tools=frozenset(tools)))
    assert (code, pattern, "a") in _codes(covered)


@GROUPS
def test_a_connector_of_one_area_may_take_its_whole_name() -> None:
    tools = frozenset({"film_get", "film_get_all", "film_get_one"})
    block = expanded_agent({"tools": ["film_*"]}, _surface({}, tools=tools))
    assert agent_coverage(_surface({"a": {"agent": block}}, tools=tools)).findings == ()


@FINDINGS
def test_the_finished_pack_is_compared_with_its_patterns_again() -> None:
    stale = {"tools": ["film_get"], "patterns": {"tools": ["film_*"]}}
    surface = _surface(
        {"film": {"agent": stale}, "show": _agent("show_get", "show_delete")},
        asks=frozenset({"film_delete"}),
    )
    assert _codes(agent_coverage(surface)) == [
        ("AGENT_APPROVAL_MISSING", "film_delete", "film"),
        ("AGENT_PATTERN_STALE", "film_delete", "film"),
        ("TOOL_WITHOUT_AGENT", "film_delete", ""),
    ]


@GROUPS
@pytest.mark.parametrize(
    ("read", "destroys", "asks"),
    [
        (True, None, False),
        (True, False, False),
        (False, False, False),
        (False, True, True),
        (True, True, True),
        (None, None, True),
        (False, None, True),
    ],
)
def test_a_tool_with_no_declared_effect_asks_a_person(
    read: bool | None, destroys: bool | None, asks: bool
) -> None:
    hints = SimpleNamespace(read_only_hint=read, destructive_hint=destroys)
    assert asks_a_person(hints) is asks
