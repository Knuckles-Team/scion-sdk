"""SCION-CONNECTOR-CONTROL-R943: a declaration beats the verb; an undeclared writer is certified out."""

from __future__ import annotations

import pytest

from scion_sdk.mcp.action_dispatch import is_destructive_action
from scion_sdk.mcp.method_tools import operation_annotations, operation_effect
from scion_sdk.surface_contracts import surface_findings

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R943")


def test_a_declared_destructive_get_is_not_read_only() -> None:
    plain = operation_annotations("auto_update_start", "GET")
    declared = operation_annotations(
        "auto_update_start", "GET", declared_destructive=True
    )
    assert plain.read_only_hint is True
    assert declared.read_only_hint is False
    assert declared.destructive_hint is True
    assert declared.idempotent_hint is False


@pytest.mark.parametrize(
    "name",
    [
        "cancel_job",
        "disable_zone",
        "create_post",
        "publish_app",
        "restart_connect",
        "sign_key",
        "create_exec",
        "bulk_invite",
        "rollback_app",
    ],
)
def test_the_effect_name_tokens_are_destructive(name: str) -> None:
    assert is_destructive_action(name)


def test_the_operation_effect_is_stated_only_when_exact() -> None:
    assert operation_effect(operation_annotations("list_x", "GET"), "GET") == "read"
    assert (
        operation_effect(operation_annotations("remove_x", "DELETE"), "DELETE")
        == "destructive"
    )
    assert operation_effect(operation_annotations("add_x", "POST"), "POST") == "write"
    assert operation_effect(operation_annotations("frobnicate", None), None) is None


def test_an_undeclared_writing_tool_is_a_finding() -> None:
    kwargs = dict(
        tools={"a_list", "a_add", "a_frob"},
        prompts=set(),
        skills=set(),
        resources=set(),
    )
    found = surface_findings(
        None, **kwargs, read_only_tools={"a_list"}, effect_declared_tools={"a_add"}
    )
    assert [f for f in found if "states no effect" in f] == [
        "tool a_frob is not provably read-only and states no effect: declare it "
        "read-only, destructive, or state its write effect"
    ]
    assert not [f for f in surface_findings(None, **kwargs) if "states no effect" in f]
