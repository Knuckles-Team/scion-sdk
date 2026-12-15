"""No environment mode selects the MCP tool surface (SCION-CONNECTOR-CONTROL-R941.6).

The verbose 1:1 mode is retired: ``MCP_TOOL_MODE`` stays absent from the
source. This test scans every tracked module under ``scion_sdk/``: code
must not read or define it (only explanatory prose may name it).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "scion_sdk"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R941.6")
def test_no_mcp_tool_mode_reads() -> None:
    for path in sorted(ROOT.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(
                node,
                ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
            )
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        for node in ast.walk(tree):
            # Prose may name the retired toggle; code must not read or define it.
            if isinstance(node, ast.Name):
                assert "MCP_TOOL_MODE" not in node.id, f"{path}:{node.lineno}"
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
            ):
                assert "MCP_TOOL_MODE" not in node.value, f"{path}:{node.lineno}"
