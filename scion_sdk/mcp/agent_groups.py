"""Exact names in place of the groups that a prompt source names.

SCION-CONNECTOR-BUILDER-R048.1. An agent block may name a group, such as ``radarr_*``, so
that a new tool cannot be forgotten. The groups are read when everything is registered:
the served prompt, its blueprint, the seed and so the pack hold exact names only, and no
reader has to know a pattern. A prompt without a group is left as it is.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from weakref import WeakKeyDictionary

from scion_sdk.manifest.prompt_source import prompt_document
from scion_sdk.mcp._content_prompts import _register_prompt
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.surface_contracts.coverage import (
    KINDS,
    ConnectorSurface,
    asks_a_person,
    expanded_agent,
    is_pattern,
)

__all__ = ["agent_groups", "remember_groups", "write_exact_names"]

#: The name and the document, as JSON, of each prompt that names a group.
ExactAgents = tuple[tuple[str, str], ...]
#: Addresses that no agent reads as data: skills are a kind of their own, and the others
#: describe the connector to the engine.
_NO_DATA = ("skill://", "ontology://", "shapes://", "seed://", "connector://")


@dataclass
class AgentGroups:
    """The prompts of one server that name a group, and what they were written as."""

    connector: str
    skills: frozenset[str]
    paths: Mapping[str, Path]
    #: What is served now, for the seed.
    written: ExactAgents = ()


_GROUPS: WeakKeyDictionary[Any, AgentGroups] = WeakKeyDictionary()


def _names_a_group(path: Path) -> bool:
    agent = prompt_document(path).get("agent")
    if not isinstance(agent, Mapping):
        return False
    said = (agent.get(member) for member in KINDS.values())
    return any(
        is_pattern(str(name))
        for names in said
        if isinstance(names, list)
        for name in names
    )


def agent_groups(mcp: Any) -> AgentGroups | None:
    """The noted prompts of the server, or ``None`` when no prompt names a group."""
    return _GROUPS.get(mcp)


def remember_groups(mcp: Any, connector: str, package_root: Path) -> None:
    """Note the prompts of the package that name a group."""
    paths = {
        path.stem: path
        for path in sorted((package_root / "prompts").glob("*.json"))
        if not path.name.startswith("_") and _names_a_group(path)
    }
    if paths:
        skills = (
            path.parent.name for path in (package_root / "skills").glob("*/SKILL.md")
        )
        _GROUPS[mcp] = AgentGroups(connector, frozenset(skills), paths)


def _served_tools(mcp: Any) -> dict[str, Any]:
    """Each tool of the server, also of a declared upstream, with its stated effect."""
    from scion_sdk.mcp.tool_surface import registered_tools
    from scion_sdk.mcp.upstreams.declared import declared_tools

    tools = list({**declared_tools(mcp), **registered_tools(mcp)}.values())
    for marks in mcp.transforms:
        if isinstance(marks, DeclareToolEffects):
            tools = marks.settle(tools)
    return {tool.name: tool for tool in tools}


def _surface(mcp: Any, groups: AgentGroups) -> ConnectorSurface:
    tools = _served_tools(mcp)
    components = mcp.local_provider._components.values()
    uris = {str(getattr(component, "uri", "")) for component in components}
    return ConnectorSurface(
        connector=groups.connector,
        tools=frozenset(tools),
        skills=groups.skills,
        resources=frozenset(u for u in uris if u and not u.startswith(_NO_DATA)),
        asks=frozenset(n for n, t in tools.items() if asks_a_person(t.annotations)),
    )


def write_exact_names(mcp: Any) -> bool:
    """Serve each noted prompt with exact names; say whether that changed a prompt.

    Call it when everything is registered. Every call compares, so a tool that is
    registered late counts.
    """
    groups = _GROUPS.get(mcp)
    if groups is None:
        return False
    surface = _surface(mcp, groups)
    exact = {name: prompt_document(path) for name, path in groups.paths.items()}
    for document in exact.values():
        document["agent"] = expanded_agent(document["agent"], surface)
    written = tuple((name, json.dumps(d, sort_keys=True)) for name, d in exact.items())
    if written == groups.written:
        return False
    for name, document in exact.items():
        mcp.local_provider.remove_prompt(name)
        _register_prompt(mcp, groups.paths[name], document)
    groups.written = written
    return True
