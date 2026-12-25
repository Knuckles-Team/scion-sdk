"""Exact names in place of the groups that a prompt source names.

SCION-CONNECTOR-BUILDER-R048.1. An agent block may name a group, such as ``radarr_*``, so
that a new tool cannot be forgotten. The groups are read when everything is registered:
the served prompt, its blueprint, the seed and so the pack hold exact names only, and no
reader has to know a pattern. In the same step an agent gets each resource of a tool that
it has (SCION-CONNECTOR-CONTROL-R961.11). A prompt that neither changes is left as it is.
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
    """The agents of one server, and what their prompts were written as."""

    connector: str
    skills: frozenset[str]
    #: Each prompt that names a group.
    paths: Mapping[str, Path]
    #: Each prompt that is an agent.
    agents: Mapping[str, Path]
    #: What is served in place of the source, for the seed.
    written: ExactAgents = ()


_GROUPS: WeakKeyDictionary[Any, AgentGroups] = WeakKeyDictionary()


def _names_a_group(path: Path) -> bool:
    agent = prompt_document(path)["agent"]
    said = (agent.get(member) for member in KINDS.values())
    return any(
        is_pattern(str(name))
        for names in said
        if isinstance(names, list)
        for name in names
    )


def agent_groups(mcp: Any) -> AgentGroups | None:
    """The noted agents of the server, or ``None`` when it has none."""
    return _GROUPS.get(mcp)


def remember_groups(mcp: Any, connector: str, package_root: Path) -> None:
    """Note the prompts of the package that are an agent."""
    agents = {
        path.stem: path
        for path in sorted((package_root / "prompts").glob("*.json"))
        if not path.name.startswith("_")
        and isinstance(prompt_document(path).get("agent"), Mapping)
    }
    if agents:
        paths = {name: path for name, path in agents.items() if _names_a_group(path)}
        skills = (
            path.parent.name for path in (package_root / "skills").glob("*/SKILL.md")
        )
        _GROUPS[mcp] = AgentGroups(connector, frozenset(skills), paths, agents)


def _served_tools(mcp: Any) -> dict[str, Any]:
    """Each tool of the server, also of a declared upstream, with its stated effect."""
    from scion_sdk.mcp.tool_surface import registered_tools
    from scion_sdk.mcp.upstreams.declared import declared_tools

    tools = list({**declared_tools(mcp), **registered_tools(mcp)}.values())
    for marks in mcp.transforms:
        if isinstance(marks, DeclareToolEffects):
            tools = marks.settle(tools)
    return {tool.name: tool for tool in tools}


def _surface(
    mcp: Any, groups: AgentGroups, tools: Mapping[str, Any]
) -> ConnectorSurface:
    components = mcp.local_provider._components.values()
    uris = {str(getattr(component, "uri", "")) for component in components}
    return ConnectorSurface(
        connector=groups.connector,
        tools=frozenset(tools),
        skills=groups.skills,
        resources=frozenset(u for u in uris if u and not u.startswith(_NO_DATA)),
        asks=frozenset(n for n, t in tools.items() if asks_a_person(t.annotations)),
    )


def _resource_tools(mcp: Any, tools: Mapping[str, Any]) -> dict[str, set[str]]:
    """Each resource that belongs to a tool, with its tools.

    A ``data://`` resource names the tool that reads it; a tool names its ``ui://`` view.
    """
    from scion_sdk.mcp.data_resources import resource_operations

    found = {uri: {tool} for uri, tool in resource_operations(mcp).items()}
    for name, tool in tools.items():
        view = (tool.meta or {}).get("ui")
        uri = view.get("resourceUri") if isinstance(view, Mapping) else None
        if isinstance(uri, str) and uri:
            found.setdefault(uri, set()).add(name)
    return found


def _with_resources(agent: dict[str, Any], of_tools: Mapping[str, set[str]]) -> Any:
    """``agent`` with the resources of the tools that it has."""
    has = set(agent.get("tools") or ())
    named = list(agent.get("resources") or ())
    added = {uri for uri, tools in of_tools.items() if tools & has} - set(named)
    return {**agent, "resources": [*named, *sorted(added)]} if added else agent


def write_exact_names(mcp: Any) -> bool:
    """Serve each agent with exact names and its resources; say whether one changed.

    Call it when everything is registered. Every call compares, so a tool that is
    registered late counts.
    """
    groups = _GROUPS.get(mcp)
    if groups is None:
        return False
    tools = _served_tools(mcp)
    surface = _surface(mcp, groups, tools)
    of_tools = _resource_tools(mcp, tools)
    exact = {}
    for name, path in groups.agents.items():
        document = prompt_document(path)
        agent = _with_resources(expanded_agent(document["agent"], surface), of_tools)
        if agent != document["agent"]:
            exact[name] = {**document, "agent": agent}
    written = tuple((name, json.dumps(d, sort_keys=True)) for name, d in exact.items())
    if written == groups.written:
        return False
    # A prompt that was changed before and is not now gets its source again.
    for name in dict(groups.written).keys() | exact.keys():
        path = groups.agents[name]
        mcp.local_provider.remove_prompt(name)
        _register_prompt(mcp, path, exact.get(name) or prompt_document(path))
    groups.written = written
    return True
