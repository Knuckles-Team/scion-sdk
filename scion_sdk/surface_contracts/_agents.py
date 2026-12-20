"""Prompts as complete agent definitions (SCION-CONNECTOR-CONTROL-R916.8).

A packaged prompt document keeps ``title``, ``identity.role``,
``identity.goal`` and ``instructions.core_directive`` and adds ``agent``::

    {"kind": "operator" | "business-role",
     "business_role": "<role name, required for business-role>",
     "tools": [...], "skills": [...],
     "data": {"reads": [...], "writes": [...]},
     "guardrails": {"approval_required": [...], "never": [...]},
     "outputs": [...]}
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from scion_sdk.surface_contracts import PLATFORM_PROMPTS, SurfaceDeclaration

AGENT_KINDS = ("operator", "business-role")


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _names(value: Any) -> list[str]:
    return (
        [str(v) for v in value if str(v).strip()]
        if isinstance(value, list | tuple)
        else []
    )


def _identity_gaps(name: str, document: Mapping[str, Any]) -> list[str]:
    identity = _mapping(document.get("identity"))
    return [
        f"prompt {name} has no identity.{key}"
        for key in ("role", "goal")
        if not str(identity.get(key) or "").strip()
    ]


def _kind_gaps(name: str, agent: Mapping[str, Any]) -> list[str]:
    kind = agent.get("kind")
    if kind not in AGENT_KINDS:
        return [f"prompt {name} agent.kind is not one of {', '.join(AGENT_KINDS)}"]
    if kind == "business-role" and not str(agent.get("business_role") or "").strip():
        return [f"prompt {name} is a business-role agent with no business_role"]
    return []


def _tool_gaps(
    name: str,
    agent: Mapping[str, Any],
    declaration: SurfaceDeclaration | None,
    served: set[str],
) -> list[str]:
    tools = _names(agent.get("tools"))
    if not tools:
        return [f"prompt {name} names no tool"]
    stepped = {
        s.tool for c in (declaration.contracts if declaration else ()) for s in c.steps
    }
    found = [f"prompt {name} names unserved tool {t}" for t in tools if t not in served]
    found += [
        f"prompt {name} names tool {t} that no contract step uses"
        for t in tools
        if t not in stepped
    ]
    return found


def _skill_gaps(name: str, agent: Mapping[str, Any], skills: set[str]) -> list[str]:
    named = _names(agent.get("skills"))
    if not named:
        return [f"prompt {name} names no skill"]
    return [
        f"prompt {name} names unpackaged skill {s}" for s in named if s not in skills
    ]


def _data_gaps(
    name: str, agent: Mapping[str, Any], declaration: SurfaceDeclaration | None
) -> list[str]:
    data = _mapping(agent.get("data"))
    named = _names(data.get("reads")) + _names(data.get("writes"))
    if not named:
        return [f"prompt {name} reads and writes no data location"]
    known = {loc.name for loc in (declaration.locations if declaration else ())}
    return [
        f"prompt {name} names undeclared data location {n}"
        for n in named
        if n not in known
    ]


def _contract_gaps(name: str, agent: Mapping[str, Any]) -> list[str]:
    found = []
    if not _names(_mapping(agent.get("guardrails")).get("never")):
        found.append(f"prompt {name} has no never guardrail")
    if not _names(agent.get("outputs")):
        found.append(f"prompt {name} names no output")
    return found


#: Name tokens of a tool that sends, publishes, pays or runs a script.
_EFFECT_TOKENS = frozenset(
    {
        "send",
        "publish",
        "pay",
        "purchase",
        "submit",
        "broadcast",
        "script",
        "shell",
        "cancel",
        "disable",
        "restart",
        "rollback",
        "invite",
    }
)
#: ``execute`` or ``run`` joined with one of these names a tool that runs code.
_CODE_TOKENS = frozenset({"code", "script", "python", "shell", "sql"})


def has_effect_name(name: str) -> bool:
    """Whether a tool name says it sends, publishes, pays or runs code."""
    tokens = set(name.lower().replace("-", "_").split("_"))
    if tokens & _EFFECT_TOKENS:
        return True
    return bool(tokens & {"execute", "exec", "run", "eval"} and tokens & _CODE_TOKENS)


def effect_gaps(
    tools: set[str], destructive: set[str], read_only: set[str]
) -> list[str]:
    """Tools named for a sending, paying or code-running effect that are not declared."""
    return [
        f"tool {t} is named for a sending, publishing, paying or code-running effect "
        "but is not declared destructive"
        for t in sorted(tools)
        if has_effect_name(t) and t not in destructive and t not in read_only
    ]


def approval_gaps(
    name: str, document: Mapping[str, Any], destructive: set[str]
) -> list[str]:
    """What a prompt lacks for the destructive tools it names (R941).

    A prompt that names a destructive tool in its tools or its text lists it in
    ``guardrails.approval_required`` and, where the document carries its
    directive, says in it that approval is needed, so a sentence in a prompt never
    stands in for the declaration.
    """
    agent = _mapping(document.get("agent"))
    text = str(document)
    named = {
        t
        for t in destructive
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(t)}(?![A-Za-z0-9_])", text)
    }
    listed = {
        entry.removeprefix("call ")
        for entry in _names(_mapping(agent.get("guardrails")).get("approval_required"))
    }
    found = [
        f"prompt {name} names destructive tool {t} that approval_required lacks"
        for t in sorted(named - listed)
    ]
    instructions = _mapping(document.get("instructions"))
    directive = str(instructions.get("core_directive") or "")
    # A served prompt carries its agent definition in ``_meta`` and no directive
    # text; the directive is read only where the document has one.
    if (
        named
        and "core_directive" in instructions
        and "approval" not in directive.lower()
    ):
        found.append(
            f"prompt {name} names destructive tools but does not say approval is needed"
        )
    return found


def prompt_gaps(
    name: str,
    document: Mapping[str, Any],
    declaration: SurfaceDeclaration | None,
    served_tools: set[str],
    skills: set[str],
    destructive: set[str] | None = None,
) -> list[str]:
    """What one prompt document lacks as a complete agent definition."""
    found = _identity_gaps(name, document)
    agent = document.get("agent")
    if not isinstance(agent, Mapping):
        return [*found, f"prompt {name} has no agent definition"]
    found += _kind_gaps(name, agent)
    found += _tool_gaps(name, agent, declaration, served_tools)
    found += _skill_gaps(name, agent, skills)
    found += _data_gaps(name, agent, declaration)
    found += _contract_gaps(name, agent)
    if destructive is not None:
        found += approval_gaps(name, document, destructive)
    return found


def _role_gaps(
    declaration: SurfaceDeclaration | None, agents: list[Mapping[str, Any]]
) -> list[str]:
    found = []
    if not any(a.get("kind") == "operator" for a in agents):
        found.append("no operator prompt")
    roles = declaration.roles if declaration else ()
    if not roles:
        found.append("no business role declared")
    served_roles = {
        a.get("business_role") for a in agents if a.get("kind") == "business-role"
    }
    found += [
        f"business role {r.name} has no business-role prompt"
        for r in roles
        if r.name not in served_roles
    ]
    return found


def agent_gaps(
    declaration: SurfaceDeclaration | None,
    documents: Mapping[str, Mapping[str, Any]],
    served_tools: set[str],
    skills: set[str],
    destructive: set[str] | None = None,
) -> list[str]:
    """Agent-definition gaps of every prompt plus the connector-level role rules."""
    documents = {n: d for n, d in documents.items() if n not in PLATFORM_PROMPTS}
    found: list[str] = []
    for name in sorted(documents):
        found += prompt_gaps(
            name, documents[name], declaration, served_tools, skills, destructive
        )
    agents = [_mapping(d.get("agent")) for d in documents.values()]
    return found + _role_gaps(declaration, agents)
