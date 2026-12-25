"""The goal of an agent says what a person gets, not that it uses its tools (R961.13)."""

from __future__ import annotations

from typing import Any

import pytest

from scion_sdk.connector_builder.agent_goals import agent_goals, spoken
from scion_sdk.surface_contracts.coverage import (
    ConnectorSurface,
    agent_coverage,
    goal_fault,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.13")


@pytest.mark.parametrize(
    "goal",
    [
        "Use the Parts tools safely.",
        "Operate parts-mcp through its served tools.",
        "Inspect the configured databases through governed tools.",
        "Operate the tenant through its typed Graph tools: mail, files, devices.",
        "Complete the assets use case of parts using only its snapshot tools.",
    ],
)
def test_a_goal_that_names_its_means_is_refused(goal):
    assert goal_fault(goal, "parts-mcp") == "AGENT_GOAL_NAMES_THE_MEANS"


@pytest.mark.parametrize(
    "goal",
    [
        "Operate Parts safely and report exactly what changed.",
        "Keep every Parts record accurate and current.",
        "Manage the whole platform.",
    ],
)
def test_a_goal_that_fits_every_connector_is_refused(goal):
    assert goal_fault(goal, "parts-mcp") == "AGENT_GOAL_WITHOUT_SUBJECT"


@pytest.mark.parametrize(
    "goal",
    [
        "Find a part by its number and say where it is stored and how many are left.",
        "Issues are triaged and linked to work.",
        "Give the right people the right access and nothing else.",
        "Keep the machine tools of the workshop sharp and counted.",
    ],
)
def test_a_goal_that_says_what_a_person_gets_passes(goal):
    assert goal_fault(goal, "parts-mcp") == ""


def _prompt(goal: str) -> dict[str, Any]:
    return {"identity": {"role": "r", "goal": goal}, "agent": {"tools": ["part_get"]}}


def _found(**goals: str) -> list[tuple[str, str]]:
    surface = ConnectorSurface(
        connector="parts-mcp",
        tools=frozenset({"part_get"}),
        prompts={name: _prompt(goal) for name, goal in goals.items()},
    )
    return [(f.code, f.agent) for f in agent_coverage(surface).findings]


def test_the_release_check_names_the_agent_and_what_to_write():
    assert _found(a="Use the tools safely.") == [("AGENT_GOAL_NAMES_THE_MEANS", "a")]
    good = "Find a part and say where it is stored."
    assert _found(a=good) == []
    assert _found(a=good, b=good.upper()) == [("AGENT_GOAL_REPEATED", "b")]


def test_the_builder_writes_goals_from_the_records():
    operator, steward = agent_goals(
        "Partsbin", ["PartsbinStockItem", "Category"], own="partsbin", changes=True
    )
    assert "stock items and categories" in operator
    assert "stock items and categories" in steward
    assert operator != steward
    for goal in (operator, steward):
        assert goal_fault(goal, "partsbin-connector") == ""
    reader, _ = agent_goals("Partsbin", ["Category"], own="partsbin", changes=False)
    assert "change" not in reader


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("PartsbinStockItem", "stock items"),
        ("StatusPage", "status pages"),
        ("Category", "categories"),
        ("DNSRecord", "DNS records"),
        ("Partsbin", "records"),
        ("Address", "addresses"),
    ],
)
def test_a_class_is_named_as_people_say_it(name, said):
    assert spoken(name, "partsbin") == said
