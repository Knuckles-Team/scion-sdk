"""A check judges the whole connector, never the part that this environment can serve.

A connector that lacks a library can still start and serve a few of its tools. Nothing
found in that part is then no result (SCION-CONNECTOR-CONTROL-R960.25).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

__all__ = ["SURFACE_NOT_WHOLE", "missing_imports", "surface_fault", "unserved_tools"]

SURFACE_NOT_WHOLE = "SURFACE_NOT_WHOLE"
_SHOWN = 5


def unserved_tools(package: str, server: Any) -> list[str]:
    """Each tool that a contract, a location or an agent names and ``server`` lacks.

    A tool that a setting switches off counts as served. The tools of an upstream that
    states no list are known only when it answers, so its prefix is left out. The SDK
    itself decides whether it serves the registry tools.
    """
    from scion_sdk.mcp.declared_names import _switched_off, own_tools
    from scion_sdk.mcp.upstreams.declared import declared_tools, open_prefixes
    from scion_sdk.surface_contracts import REGISTRY_TOOL_NAMES, load_surface

    named = set(_agent_tools(_folder(package)))
    known = {tool.name for tool in own_tools(server)} | declared_tools(server).keys()
    known |= {*REGISTRY_TOOL_NAMES}
    if surface := load_surface(package):
        known |= {tool.name for tool in surface.upstream_tools}
        named |= {each.read_tool for each in surface.locations if each.read_tool}
        named |= {step.tool for each in surface.contracts for step in each.steps}
    open_ones = tuple(open_prefixes(server))
    left = {
        name for name in named - known if not (open_ones and name.startswith(open_ones))
    }
    return sorted(left - _switched_off(server, left)) if left else []


def missing_imports(package_dir: Path | str) -> dict[str, str]:
    """Each library that the code imports and this environment lacks, with its place."""
    found: dict[str, str] = {}
    root = Path(package_dir)
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for name, line in _imports(tree):
            if name not in found and not _present(name):
                found[name] = f"{path.relative_to(root.parent)}:{line}"
    return found


def surface_fault(package: str, server: Any) -> str:
    """Why ``server`` is only a part of the connector, or an empty text."""
    left = unserved_tools(package, server)
    if not left:
        return ""
    more = f" and {len(left) - _SHOWN} more" if len(left) > _SHOWN else ""
    absent = missing_imports(_folder(package))
    why = ", ".join(f"{name} ({place})" for name, place in absent.items())
    return (
        f"the connector names {len(left)} tools that it does not serve here: "
        f"{', '.join(left[:_SHOWN])}{more}. Not installed: {why or 'no library'}. "
        "Install what is missing, or correct the names"
    )


def _folder(package: str) -> Path:
    spec = importlib.util.find_spec(package)
    assert spec is not None and spec.origin is not None
    return Path(spec.origin).parent


def _agent_tools(package_dir: Path) -> Iterator[str]:
    from scion_sdk.surface_contracts.coverage import is_pattern

    for path in sorted((package_dir / "prompts").rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        agent = document.get("agent") if isinstance(document, dict) else None
        tools = agent.get("tools") if isinstance(agent, Mapping) else None
        for name in tools if isinstance(tools, list) else ():
            if not is_pattern(str(name)):
                yield str(name)


def _imports(tree: ast.AST) -> Iterator[tuple[str, int]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.partition(".")[0], node.lineno
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module.partition(".")[0], node.lineno


def _present(name: str) -> bool:
    if name in sys.modules or name in sys.stdlib_module_names:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except ValueError:
        return False
