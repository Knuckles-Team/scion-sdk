"""SCION-CONNECTOR-CONTROL-R941: approval and the destructive declaration are certified."""

from __future__ import annotations

import pytest

from scion_sdk.surface_contracts import (
    SurfaceDeclaration,
    prompt_agent_findings,
    surface_findings,
)
from scion_sdk.surface_contracts._agents import (
    approval_gaps,
    effect_gaps,
    has_effect_name,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941")


def _document(directive: str, approval: list[str]) -> dict:
    return {
        "identity": {"role": "operator", "goal": "send"},
        "instructions": {"core_directive": directive},
        "agent": {
            "kind": "operator",
            "tools": ["demo_send_message"],
            "skills": [],
            "data": {"reads": [], "writes": []},
            "guardrails": {"approval_required": approval, "never": ["leak"]},
            "outputs": ["report"],
        },
    }


def test_a_prompt_naming_a_destructive_tool_lists_it_and_says_approval_is_needed() -> (
    None
):
    destructive = {"demo_send_message"}
    bare = prompt_agent_findings(
        _document("Call demo_send_message.", []),
        None,
        {"demo_send_message"},
        set(),
        name="p",
        destructive=destructive,
    )
    assert (
        "prompt p names destructive tool demo_send_message that approval_required lacks"
        in bare
    )
    assert (
        "prompt p names destructive tools but does not say approval is needed" in bare
    )
    covered = prompt_agent_findings(
        _document(
            "Call demo_send_message only after approval.", ["call demo_send_message"]
        ),
        None,
        {"demo_send_message"},
        set(),
        name="p",
        destructive=destructive,
    )
    assert not [f for f in covered if "approval" in f]


def test_without_the_destructive_set_a_prompt_is_not_checked_for_approval() -> None:
    found = prompt_agent_findings(
        _document("Call demo_send_message.", []),
        None,
        {"demo_send_message"},
        set(),
        name="p",
    )
    assert not [f for f in found if "approval" in f]


@pytest.mark.parametrize(
    ("name", "effect"),
    [
        ("mail_send_message", True),
        ("x402_pay", True),
        ("blender_execute_blender_code", True),
        ("effect_run_script", True),
        ("pay_status", True),
        ("payments_list", False),
        ("designcraft_execute", False),
        ("get_status", False),
    ],
)
def test_effect_names_are_recognised(name: str, effect: bool) -> None:
    assert has_effect_name(name) is effect


def _findings(**kw) -> list[str]:
    declaration = SurfaceDeclaration("demo")
    return surface_findings(
        declaration,
        tools={"demo_send_message", "demo_get"},
        prompts=set(),
        skills=set(),
        resources=set(),
        **kw,
    )


def test_a_tool_named_for_sending_must_be_declared_destructive() -> None:
    undeclared = _findings(destructive_tools=set(), read_only_tools={"demo_get"})
    gap = (
        "tool demo_send_message is named for a sending, publishing, paying or "
        "code-running effect but is not declared destructive"
    )
    assert gap in undeclared
    declared = _findings(
        destructive_tools={"demo_send_message"}, read_only_tools={"demo_get"}
    )
    assert gap not in declared
    unchecked = _findings()
    assert gap not in unchecked


def test_the_gap_functions_name_each_finding_once() -> None:
    assert effect_gaps({"demo_send_message"}, set(), set()) == [
        "tool demo_send_message is named for a sending, publishing, paying or "
        "code-running effect but is not declared destructive"
    ]
    assert effect_gaps({"demo_send_message"}, {"demo_send_message"}, set()) == []
    document = _document("Call demo_send_message.", [])
    assert approval_gaps("p", document, {"demo_send_message"}) == [
        "prompt p names destructive tool demo_send_message that approval_required lacks",
        "prompt p names destructive tools but does not say approval is needed",
    ]


def test_a_tool_whose_name_is_a_prefix_of_a_listed_tool_is_not_named() -> None:
    document = {
        "instructions": {
            "core_directive": "Approval is needed. Call demo_delete_issue_link."
        },
        "agent": {"guardrails": {"approval_required": ["demo_delete_issue_link"]}},
    }
    assert (
        approval_gaps("p", document, {"demo_delete_issue", "demo_delete_issue_link"})
        == []
    )
