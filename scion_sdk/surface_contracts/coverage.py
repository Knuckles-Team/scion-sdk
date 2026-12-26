"""Whether the agents of a connector cover everything that it serves.

SCION-CONNECTOR-CONTROL-R961.1 and R961.2. :func:`agent_coverage` is one pure function over
the names of a finished pack. The release and the tests of a connector call it, and a
finding stops both. There is no list of exceptions: a tool that no agent should use is a
question for the owner of the connector.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Any

__all__ = [
    "AgentCoverage",
    "ConnectorSurface",
    "agent_coverage",
    "asks_a_person",
    "expanded_agent",
    "goal_fault",
]

#: What an agent block names, and the member that names it.
KINDS = {"tool": "tools", "skill": "skills", "resource": "resources"}
#: The member of an agent block that keeps the patterns its exact names came from.
PATTERNS_KEY = "patterns"
_OR_MARK = (
    "; a skill about changing the connector itself says domain: development "
    "in its front matter"
)
_WILD = re.compile(r"[*?\[]")
#: A goal that says by what the agent works: its tools, or one more use case.
_MEANS = re.compile(
    r"\b(?:through|using|uses?|via|with)\s+(?:[^\s.;:,]+\s+){0,5}tools?\b"
    r"|\buse case of\b",
    re.IGNORECASE,
)
_WORDS = re.compile(r"[A-Za-z]+")
#: Words that fit every connector. A goal that has only these says nothing of its own.
_GENERAL = frozenset(
    _WORDS.findall(
        "a accurate all an and any api app are as at be by call changed changes "
        "complete completely connector current correct correctly data do every "
        "exactly everything for from handle in instance is it item items its keep "
        "make manage of on operate or perform platform properly record records "
        "reliably report run safe safely server service so system task tasks the "
        "their them these this to up use user users what whole with work"
    )
)
_GOAL_REPAIRS = {
    "AGENT_GOAL_NAMES_THE_MEANS": "say what a person gets and on which records, not that "
    "the agent uses its tools",
    "AGENT_GOAL_WITHOUT_SUBJECT": "this fits every connector; name the records of this "
    "agent and the result",
}


@dataclass(frozen=True)
class ConnectorSurface:
    """What one connector serves, without what the SDK itself registers."""

    connector: str
    tools: frozenset[str]
    skills: frozenset[str] = frozenset()
    resources: frozenset[str] = frozenset()
    #: The skill about changing the connector itself; the developer agent of the host has it.
    development: frozenset[str] = frozenset()
    #: The tools whose call needs a person: destructive, or with no declared effect.
    asks: frozenset[str] = frozenset()
    #: Tools that the SDK adds for upstream servers. An agent may name them; it needs none.
    registry: frozenset[str] = frozenset()
    #: The document of each prompt; its ``agent`` member is the agent.
    prompts: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def names(self, kind: str) -> frozenset[str]:
        """The served names of one kind of :data:`KINDS`."""
        served: frozenset[str] = getattr(self, KINDS[kind])
        return served


@dataclass(frozen=True, order=True)
class Finding:
    """One fault, with what repairs it."""

    code: str
    connector: str
    name: str
    agent: str
    repair: str

    def __str__(self) -> str:
        agent = f" (agent {self.agent})" if self.agent else ""
        return f"{self.code}: {self.connector}: {self.name}{agent}: {self.repair}"


@dataclass(frozen=True)
class AgentCoverage:
    """The findings of one connector and the numbers behind them."""

    connector: str
    #: Kind to (covered, total); ``prompt`` counts the prompts that are an agent.
    counts: Mapping[str, tuple[int, int]]
    findings: tuple[Finding, ...]
    #: Agent, kind and pattern, with the names that the pattern brought in.
    patterns: Mapping[tuple[str, str, str], tuple[str, ...]]
    #: The skills that count as covered because the developer agent of the host has them.
    development: tuple[str, ...] = ()

    def report(self) -> dict[str, Any]:
        """The same as plain data, for a machine."""
        return {
            "connector": self.connector,
            "counts": {
                k: {"covered": c, "total": t} for k, (c, t) in self.counts.items()
            },
            "findings": [vars(f) for f in self.findings],
            "development": list(self.development),
            "patterns": [
                {"agent": agent, "kind": kind, "pattern": pattern, "names": list(names)}
                for (agent, kind, pattern), names in self.patterns.items()
            ],
        }


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _strings(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list | tuple) else []


def is_pattern(name: str) -> bool:
    """Whether an entry of an agent block stands for a group of names."""
    return _WILD.search(name) is not None


def matches(pattern: str, served: Iterable[str]) -> list[str]:
    """The served names of a group, sorted."""
    return sorted(name for name in served if fnmatchcase(name, pattern))


def asks_a_person(annotations: Any) -> bool:
    """Whether a call needs a person: destructive, or nothing says that it is not."""
    read = getattr(annotations, "read_only_hint", None) is True
    destroys = getattr(annotations, "destructive_hint", None)
    return destroys is True or (not read and destroys is None)


def goal_fault(goal: str, connector: str) -> str:
    """The code of a goal that says nothing about the job, or an empty text.

    A goal says what a person gets and on which records (SCION-CONNECTOR-CONTROL-R961.13).
    """
    if _MEANS.search(goal):
        return "AGENT_GOAL_NAMES_THE_MEANS"
    known = _GENERAL | {word.casefold() for word in _WORDS.findall(connector)}
    left = [w for w in map(str.casefold, _WORDS.findall(goal)) if w not in known]
    return "" if len(left) > 1 else "AGENT_GOAL_WITHOUT_SUBJECT"


def approval_entries(agent: Mapping[str, Any]) -> list[str]:
    """What the agent asks a person about, as written."""
    return _strings(_mapping(agent.get("guardrails")).get("approval_required"))


def expanded_agent(
    agent: Mapping[str, Any], surface: ConnectorSurface
) -> dict[str, Any]:
    """The agent block with exact names in place of its patterns.

    The patterns stay readable under :data:`PATTERNS_KEY`. Each tool that a pattern brings
    in and whose call needs a person is added to ``guardrails.approval_required``. A block
    without a pattern is returned as it is.
    """
    block = dict(agent)
    kept: dict[str, list[str]] = {}
    brought: set[str] = set()
    for kind, member in KINDS.items():
        said = _strings(block.get(member))
        groups = [name for name in said if is_pattern(name)]
        if not groups:
            continue
        kept[member] = groups
        found = {n for group in groups for n in matches(group, surface.names(kind))}
        block[member] = sorted(found | {n for n in said if not is_pattern(n)})
        if kind == "tool":
            brought = found
    if not kept:
        return block
    block[PATTERNS_KEY] = kept
    asked = approval_entries(block)
    listed = {entry.removeprefix("call ") for entry in asked}
    missing = sorted((brought & surface.asks) - listed)
    if missing:
        block["guardrails"] = {
            **_mapping(block.get("guardrails")),
            "approval_required": [*asked, *missing],
        }
    return block


def _areas(names: Collection[str]) -> set[str]:
    """The first word in which the names differ; one area when they all share it."""
    words = [re.split(r"[^A-Za-z0-9]+", name) for name in names]
    if not words:
        return set()
    shared = 0
    while (
        all(len(w) > shared + 1 for w in words) and len({w[shared] for w in words}) == 1
    ):
        shared += 1
    return {w[shared] for w in words}


def _pattern_fault(
    kind: str, pattern: str, surface: ConnectorSurface
) -> tuple[str, str]:
    """The code and the repair of a pattern that no agent may use, or two empty texts."""
    if _WILD.match(pattern):
        return "AGENT_PATTERN_OPEN", "begin the pattern with the name of one area"
    found = matches(pattern, surface.names(kind))
    if not found:
        return "AGENT_PATTERN_EMPTY", f"no served {kind} has such a name; correct it"
    everything = len(found) == len(surface.names(kind))
    if kind == "tool" and everything and len(_areas(found)) > 1:
        return "AGENT_PATTERN_OPEN", "it takes every tool; name the areas of this agent"
    return "", ""


class _Walk:
    """Collects the findings of one surface."""

    def __init__(self, surface: ConnectorSurface) -> None:
        self.surface = surface
        self.findings: list[Finding] = []
        self.patterns: dict[tuple[str, str, str], tuple[str, ...]] = {}
        self.held: dict[str, set[str]] = {kind: set() for kind in KINDS}
        self.agents = 0
        self.goals: set[str] = set()

    def add(self, code: str, name: str, agent: str, repair: str) -> None:
        where = self.surface.connector
        self.findings.append(Finding(code, where, name, agent, repair))

    def prompt(self, name: str, document: Mapping[str, Any]) -> None:
        agent = document.get("agent")
        if not isinstance(agent, Mapping):
            repair = "add its agent block, or make the text a skill"
            self.add("PROMPT_WITHOUT_AGENT", name, "", repair)
            return
        self.agents += 1
        for kind, member in KINDS.items():
            self._names(name, kind, _strings(agent.get(member)))
        if not self.surface.tools & set(_strings(agent.get("tools"))):
            repair = "name the tools of its job"
            self.add("AGENT_WITHOUT_TOOLS", name, name, repair)
        self._patterns(name, agent)
        self._goal(name, str(_mapping(document.get("identity")).get("goal") or ""))

    def _goal(self, agent: str, goal: str) -> None:
        said = " ".join(goal.split()).casefold()
        if not said:
            return
        if code := goal_fault(goal, self.surface.connector):
            self.add(code, goal, agent, _GOAL_REPAIRS[code])
        elif said in self.goals:
            repair = "another agent has this goal; say what this one does"
            self.add("AGENT_GOAL_REPEATED", goal, agent, repair)
        self.goals.add(said)

    def _names(self, agent: str, kind: str, said: list[str]) -> None:
        served = self.surface.names(kind)
        added = self.surface.registry if kind == "tool" else frozenset()
        for name in sorted(set(said) - served - added):
            repair = f"the connector serves no such {kind}; correct or remove the name"
            self.add(f"AGENT_{kind.upper()}_UNSERVED", name, agent, repair)
        self.held[kind] |= served & set(said)

    def development(self) -> tuple[str, ...]:
        """Count the marked skill as held, unless the mark hides an ordinary skill."""
        marked = sorted(self.surface.development)
        if len(marked) > 1:
            repair = "one skill tells how to change the connector; unmark the others"
            for name in marked:
                self.add("DEVELOPMENT_SKILL_NOT_ALONE", name, "", repair)
            return ()
        for name in marked:
            if name in self.held["skill"]:
                repair = "an agent of the connector has it; unmark it or take it away"
                self.add("DEVELOPMENT_SKILL_IN_USE", name, "", repair)
        self.held["skill"].update(marked)
        return tuple(marked)

    def _patterns(self, name: str, agent: Mapping[str, Any]) -> None:
        kept = _mapping(agent.get(PATTERNS_KEY))
        listed = {entry.removeprefix("call ") for entry in approval_entries(agent)}
        for kind, member in KINDS.items():
            for pattern in _strings(kept.get(member)):
                code, repair = _pattern_fault(kind, pattern, self.surface)
                if code:
                    self.add(code, pattern, name, repair)
                found = matches(pattern, self.surface.names(kind))
                self.patterns[name, kind, pattern] = tuple(found)
                for missing in sorted(set(found) - set(_strings(agent.get(member)))):
                    repair = f"{pattern} takes it and the pack lacks it; build the pack again"
                    self.add("AGENT_PATTERN_STALE", missing, name, repair)
                if kind == "tool":
                    for tool in sorted((set(found) & self.surface.asks) - listed):
                        repair = "add it to guardrails.approval_required"
                        self.add("AGENT_APPROVAL_MISSING", tool, name, repair)


def agent_coverage(surface: ConnectorSurface) -> AgentCoverage:
    """What the agents of one finished pack cover, and every fault.

    The order of the input never changes the result.
    """
    walk = _Walk(surface)
    for name in sorted(surface.prompts):
        walk.prompt(name, surface.prompts[name])
    development = walk.development()
    counts = {}
    for kind in KINDS:
        served = surface.names(kind)
        for name in sorted(served - walk.held[kind]):
            repair = "give it to the agent whose job it is"
            if kind == "skill":
                repair += _OR_MARK
            walk.add(f"{kind.upper()}_WITHOUT_AGENT", name, "", repair)
        counts[kind] = (len(walk.held[kind]), len(served))
    counts["prompt"] = (walk.agents, len(surface.prompts))
    return AgentCoverage(
        surface.connector,
        counts,
        tuple(sorted(walk.findings)),
        walk.patterns,
        development,
    )
