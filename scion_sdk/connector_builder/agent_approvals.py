"""An agent asks a person for a change, and not for a tool that is proven to read.

``approval_required`` of an agent follows the effects of its tools
(SCION-CONNECTOR-CONTROL-R960.24). A read stays in the list only when a person wrote the
reason beside it, in ``approval_reasons``. A change, a consequence and a tool that nobody
could prove always stay.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

__all__ = [
    "APPROVAL_FOR_READ",
    "APPROVAL_REASONS",
    "approvals_for_reads",
    "proven_reads",
    "unneeded_approvals",
]

APPROVAL_FOR_READ = "APPROVAL_FOR_READ"
#: The member of ``guardrails`` that maps a tool to why this agent asks for it.
APPROVAL_REASONS = "approval_reasons"


def proven_reads(
    tools: Iterable[Any], package: str, *, sign_in: Sequence[tuple[str, str]] = ()
) -> set[str]:
    """The served tools that run without a question and whose code only reads.

    A tool of an upstream has no code here, so the word of a person in ``EFFECTS`` counts.
    """
    from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY, declared_effects
    from scion_sdk.surface_contracts import load_surface
    from scion_sdk.tool_labels import needs_approval, stated_effect

    from .tool_requests import tool_requests
    from .verb_statements import READS, gives_a_secret, judged_operations
    from .verb_tables import reviewed_reads

    reads = {
        tool.name: tool
        for tool in tools
        if stated_effect(tool) == "read"
        and not needs_approval(tool)
        and not (tool.meta or {}).get(CONSEQUENCES_META_KEY)
    }
    try:
        reviews = reviewed_reads(package)
    except ModuleNotFoundError:
        reviews = {}
    proven = {
        each.tool
        for each in judged_operations(package, sign_in=sign_in)
        if each.tool in reads
        and not gives_a_secret(each)
        and (
            each.effect == READS
            or reviews.get(each.tool, ("", ""))[1] == (each.digest or None)
        )
    }
    for name, each in tool_requests(reads.values(), package, sign_in=sign_in).items():
        if not each.not_seen and (each.reviewed or {*each.sends} <= {"GET", "HEAD"}):
            proven.add(name)
    stated = declared_effects(package)
    surface = load_surface(package)
    proven |= {
        tool.name
        for tool in (surface.upstream_tools if surface else ())
        if stated.get(tool.name) == "read" and not tool.destructive
    }
    return proven


def unneeded_approvals(
    agent: Mapping[str, Any], reads: Collection[str]
) -> dict[str, str]:
    """Each entry of the agent that asks for a read without a reason, with its tool."""
    guards = agent.get("guardrails")
    if not isinstance(guards, Mapping):
        return {}
    reasons = guards.get(APPROVAL_REASONS)
    kept = {
        name
        for name, why in (reasons.items() if isinstance(reasons, Mapping) else ())
        if str(why).strip()
    }
    listed = [str(each) for each in guards.get("approval_required") or ()]
    named = {each: each.removeprefix("call ") for each in listed}
    return {k: tool for k, tool in named.items() if tool in reads and tool not in kept}


def approvals_for_reads(
    package_dir: Path | str, reads: Collection[str]
) -> dict[str, list[str]]:
    """The proven reads that each agent of the package asks a person for."""
    found = {}
    for path in sorted(Path(package_dir, "prompts").rglob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        agent = document.get("agent") if isinstance(document, dict) else None
        if isinstance(agent, Mapping) and (named := unneeded_approvals(agent, reads)):
            found[path.stem] = sorted(set(named.values()))
    return found
