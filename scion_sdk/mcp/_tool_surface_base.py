"""Registered-tool lookup shared by the tool surface and the condensed census."""

from __future__ import annotations

from typing import Any

#: Server attribute recording the names tagged ``GATED_TAG``.
GATED_TOOLS_ATTRIBUTE = "_intent_gated_tools"


def registered_tools(mcp: Any) -> dict[str, Any]:
    """``{tool_name: tool}`` currently registered on the server's local provider."""
    provider = getattr(mcp, "_local_provider", None)
    components = getattr(provider, "_components", None)
    if not isinstance(components, dict):
        return {}
    return {
        value.name: value
        for key, value in components.items()
        if str(key).startswith("tool:") and getattr(value, "name", None)
    }


def gated_tool_names(mcp: Any) -> set[str]:
    """Tool names tagged :data:`GATED_TAG`."""
    return set(getattr(mcp, GATED_TOOLS_ATTRIBUTE, ()) or ())


def _gate_operations(mcp: Any, operations: list[str]) -> None:
    if operations:
        gated: set[str] = getattr(mcp, GATED_TOOLS_ATTRIBUTE, set())
        setattr(mcp, GATED_TOOLS_ATTRIBUTE, gated | set(operations))
