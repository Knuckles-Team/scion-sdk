"""A tool says when its answer can hold what not everybody may see."""

from __future__ import annotations

import sys
from types import ModuleType
from typing import Any

import pytest
from fastmcp import FastMCP

from scion_sdk.mcp.declared_effects import (
    SENSITIVE_VALUES,
    DeclareToolEffects,
    declared_sensitive,
)
from scion_sdk.testing.log_tools import LOG_NOT_MARKED, unmarked_logs
from scion_sdk.tool_labels import tool_labels

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R995.4")
READ = {"readOnlyHint": True, "destructiveHint": False}


@pytest.fixture
def contracts(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    package = ModuleType("logconn")
    package.__path__ = []  # type: ignore[attr-defined]
    held = ModuleType("logconn.connector_contracts")
    held.SENSITIVE = {  # type: ignore[attr-defined]
        "demo_pod_logs": ["logs"],
        "demo_places": ["location", "health"],
        "demo_change_log": [],
    }
    monkeypatch.setitem(sys.modules, "logconn", package)
    monkeypatch.setitem(sys.modules, "logconn.connector_contracts", held)
    return held


async def test_the_mark_is_a_label_and_the_caller_of_a_log_is_told(
    contracts: ModuleType,
) -> None:
    mcp: FastMCP[Any] = FastMCP("logs")
    for name in ("demo_pod_logs", "demo_places", "demo_change_log", "demo_log_file"):

        def tool() -> str:
            """Return it."""
            return ""

        mcp.tool(name=name, annotations=READ)(tool)
    mcp.add_transform(DeclareToolEffects(package="logconn"))
    served = {tool.name: tool for tool in await mcp.list_tools()}
    assert tool_labels(served["demo_pod_logs"]) == {"reads", "sensitive-logs"}
    assert "no filter finds" in served["demo_pod_logs"].description
    assert tool_labels(served["demo_places"]) == {
        "reads",
        "sensitive-health",
        "sensitive-location",
    }
    assert served["demo_places"].description == "Return it."
    assert unmarked_logs(served.values(), contracts.SENSITIVE) == [
        f"{LOG_NOT_MARKED} demo_log_file"
    ]


def test_a_name_outside_the_closed_set_refuses(contracts: ModuleType) -> None:
    contracts.SENSITIVE = {"demo_pod_logs": ["everything"]}  # type: ignore[attr-defined]
    assert "everything" not in SENSITIVE_VALUES
    with pytest.raises(ValueError, match="SENSITIVE takes lists of"):
        declared_sensitive("logconn")
