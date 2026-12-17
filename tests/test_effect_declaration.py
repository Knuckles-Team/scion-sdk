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


def test_a_declared_effects_table_is_served_as_annotations_and_metadata() -> None:
    import asyncio

    from fastmcp import FastMCP

    from scion_sdk.mcp.declared_effects import DeclareToolEffects

    mcp = FastMCP("demo")

    @mcp.tool
    def demo_list() -> str:
        """List."""
        return "x"

    @mcp.tool
    def demo_frob() -> str:
        """Frob."""
        return "x"

    mcp.add_transform(
        DeclareToolEffects({"demo_list": "read", "demo_frob": "destructive"})
    )
    tools = {t.name: t for t in asyncio.run(mcp.list_tools())}
    assert tools["demo_list"].annotations.readOnlyHint is True
    assert tools["demo_list"].meta["effect"] == "read"
    assert tools["demo_frob"].annotations.destructiveHint is True
    assert tools["demo_frob"].meta["effect"] == "destructive"


def test_an_effects_table_with_an_unknown_value_is_refused(
    tmp_path, monkeypatch
) -> None:
    import sys

    from scion_sdk.mcp.declared_effects import declared_effects

    package = tmp_path / "demo_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "connector_contracts.py").write_text(
        'EFFECTS = {"demo_x": "sometimes"}\n'
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    sys.modules.pop("demo_pkg", None)
    sys.modules.pop("demo_pkg.connector_contracts", None)
    with pytest.raises(ValueError):
        declared_effects("demo_pkg")
    assert declared_effects("no_such_pkg_here") == {}


def test_the_effect_values_are_read_write_and_destructive() -> None:
    from scion_sdk.mcp.declared_effects import EFFECT_VALUES

    assert {"read", "write", "destructive"} == EFFECT_VALUES


def test_the_calling_package_is_the_first_one_outside_the_sdk() -> None:
    from scion_sdk.mcp.declared_effects import calling_package

    assert calling_package() == __name__.partition(".")[0]
