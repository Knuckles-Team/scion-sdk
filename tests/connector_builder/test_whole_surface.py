"""A connector is judged as a whole or not at all (R960.25)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build

from scion_sdk.connector import build_server
from scion_sdk.connector_builder.cli import main
from scion_sdk.connector_builder.whole_surface import (
    SURFACE_NOT_WHOLE,
    missing_imports,
    surface_fault,
    unserved_tools,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.25")

#: It starts without its library and serves what is left, as a careful connector does.
_CAREFUL = """

import dataclasses


def _more(context):
    try:
        import a_library_that_nobody_has
    except ImportError:
        return

    @context.server.tool
    def demo_measure() -> str:
        return a_library_that_nobody_has.measure()


connector = dataclasses.replace(connector, extra_registrations=(_more,))
"""


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    root = build(tmp_path / "dist")
    init = root / "democonn" / "__init__.py"
    init.write_text(init.read_text("utf-8") + _CAREFUL, "utf-8")
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    yield root
    for name in [n for n in sys.modules if n.partition(".")[0] == "democonn"]:
        del sys.modules[name]


def _name_in_an_agent(root: Path, *tools: str) -> None:
    prompt = root / "democonn" / "prompts" / "roles" / "clerk.json"
    prompt.parent.mkdir(parents=True, exist_ok=True)
    prompt.write_text(json.dumps({"agent": {"tools": tools}}), "utf-8")


def _tree(root: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_a_tool_that_an_agent_names_and_nobody_serves_is_the_fault(
    checkout: Path,
) -> None:
    # The SDK, and not this environment, decides whether it serves a registry tool.
    _name_in_an_agent(checkout, "demo_measure", "demo_list_*", "registry_activate")
    _, server = build_server("democonn", command_args=[])
    assert unserved_tools("democonn", server) == ["demo_measure"]
    fault = surface_fault("democonn", server)
    assert "demo_measure" in fault
    assert "a_library_that_nobody_has (democonn/__init__.py:" in fault


def test_a_library_that_costs_no_declared_tool_is_no_fault(checkout: Path) -> None:
    assert [*missing_imports(checkout / "democonn")] == ["a_library_that_nobody_has"]
    _, server = build_server("democonn", command_args=[])
    assert surface_fault("democonn", server) == ""


def test_the_move_refuses_a_part_and_changes_nothing(
    checkout: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    _name_in_an_agent(checkout, "demo_measure")
    before = _tree(checkout)
    assert main(["move", str(checkout), "--package", "democonn"]) == 2
    said = capfd.readouterr().err
    assert SURFACE_NOT_WHOLE in said and "a_library_that_nobody_has" in said
    assert _tree(checkout) == before
