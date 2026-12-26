"""The ``connector-agent-coverage`` console script, and the check behind it.

``connector-agent-coverage PLACE...`` reads finished packs and says whether the agents of
each connector cover everything that it serves (SCION-CONNECTOR-CONTROL-R961.2). A place is
a pack file, a wheel, a folder of pack files, or the tree of an installed connector, whose
pack is built for it. ``--use-cases FILE`` also reads a published use-case catalogue and
says whether the agents and the tools of its released cases exist in these packs (R961.10).
``--json`` prints the same for a machine.

Exit ``0``: covered. ``1``: at least one finding. ``2``: a place or the catalogue cannot
be read.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from scion_sdk.artifacts.common import front_matter
from scion_sdk.artifacts.delivered_pack import (
    DeliveredPackError,
    read_pack_document,
    read_pack_file,
    wheel_pack_document,
)
from scion_sdk.connector_identity import ConnectorIdentityError
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.surface_contracts import PLATFORM_PROMPTS, REGISTRY_TOOL_NAMES
from scion_sdk.surface_contracts.coverage import (
    AgentCoverage,
    ConnectorSurface,
    Finding,
    agent_coverage,
    asks_a_person,
)

__all__ = ["main", "pack_surface", "use_case_findings"]

#: The catalogue format that is read, and the availability of a case that must work.
_CATALOGUE = "usecase-catalogue/2"
_RELEASED = "works_today"
_DECLARATION = "connector://resources"
#: The ``domain`` of a skill about changing the connector itself.
_DEVELOPMENT = "development"
_KIND_OF_SERVER = re.compile(r"-(api|mcp|agent|connector)$")


class _Unreadable(Exception):
    pass


_REFUSALS = (_Unreadable, DeliveredPackError, ConnectorIdentityError, OSError)


def _body(pack: CapturedConnectorPack, entry: Any) -> str:
    if entry.body is None:
        return ""
    start = entry.body.offset
    return bytes(pack.archive.data[start : start + entry.body.length]).decode("utf-8")


def _is_about_development(body: str) -> bool:
    """Whether the front matter marks a skill about changing the connector itself."""
    return (front_matter(body) or {}).get("domain") == _DEVELOPMENT


def pack_surface(pack: CapturedConnectorPack) -> ConnectorSurface:
    """What the pack holds, without the tools and resources that the SDK registers."""
    named: dict[str, set[str]] = {"tool": set(), "skill": set(), "resource": set()}
    asks, development, prompts = set(), set(), {}
    registry = False
    for entry in pack.archive.entries:
        kind, name = str(entry.kind.value), str(entry.name)
        if kind == "prompt" and name not in PLATFORM_PROMPTS:
            prompts[name] = json.loads(_body(pack, entry) or "{}")
        elif kind == "skill":
            named[kind].add(name)
            if _is_about_development(_body(pack, entry)):
                development.add(name)
        elif kind == "resource" and entry.uri != _DECLARATION:
            named[kind].add(str(entry.uri))
        elif kind == "tool" and name in REGISTRY_TOOL_NAMES:
            # One of them stands in the pack: the settings decide about the others.
            registry = True
        elif kind == "tool":
            named[kind].add(name)
            if asks_a_person(entry.annotations):
                asks.add(name)
    return ConnectorSurface(
        connector=pack.connector,
        tools=frozenset(named["tool"]),
        skills=frozenset(named["skill"]),
        resources=frozenset(named["resource"]),
        development=frozenset(development),
        asks=frozenset(asks),
        registry=frozenset(REGISTRY_TOOL_NAMES if registry else ()),
        prompts=prompts,
    )


def coverage_faults(pack: CapturedConnectorPack) -> str:
    """The findings of one pack as one text, or an empty text."""
    return "\n".join(map(str, agent_coverage(pack_surface(pack)).findings))


def _stem(name: str) -> str:
    return _KIND_OF_SERVER.sub("", name)


def _older(version: str, wanted: str) -> bool:
    """Whether a release comes before the wanted one, by the numbers of both."""
    ours, theirs = (
        [int(n) for n in re.findall(r"\d+", v)[:3]] for v in (version, wanted)
    )
    return ours < theirs


class _Cases:
    """Compares the cases of a catalogue with the packs."""

    def __init__(self, packs: Iterable[CapturedConnectorPack]) -> None:
        self.found: list[Finding] = []
        self.packs: dict[str, list[tuple[str, ConnectorSurface]]] = {}
        for pack in packs:
            surface = pack_surface(pack)
            held = self.packs.setdefault(_stem(surface.connector), [])
            held.append((pack.server_package_version, surface))

    def add(
        self, code: str, connector: str, name: str, agent: str, repair: str
    ) -> None:
        self.found.append(Finding(code, connector, name, agent, repair))

    def surface(
        self, case: str, connector: str, wanted: str
    ) -> ConnectorSurface | None:
        """The pack of the connector that a case names by its repository."""
        held = self.packs.get(_stem(connector), [])
        if len(held) != 1:
            repair = f"{len(held)} packs have this name; give exactly one"
            self.add("USE_CASE_CONNECTOR_UNKNOWN", connector, case, "", repair)
            return None
        version, surface = held[0]
        if _older(version, wanted):
            repair = f"the case needs {wanted}, the pack is of {version}"
            self.add("USE_CASE_RELEASE_TOO_OLD", connector, case, "", repair)
        return surface

    def case(self, case: Mapping[str, Any]) -> None:
        wanted = {c["id"]: str(c.get("min_version") or "") for c in case["connectors"]}
        agents = [name for name in case["agents"] if name.partition("/")[0] != "arbora"]
        named = {name.partition("/prompts/")[0] for name in agents} | wanted.keys()
        surfaces = {
            name: self.surface(case["id"], name, wanted.get(name, ""))
            for name in sorted(named)
        }
        for name in agents:
            owner, _, agent = name.partition("/prompts/")
            surface = surfaces[owner]
            if surface and agent not in surface.prompts:
                repair = f"the case {case['id']} names it; serve it or correct the case"
                self.add("USE_CASE_AGENT_MISSING", owner, agent, "", repair)
        for step in case["steps"]:
            self._step(case["id"], step, surfaces)

    def _step(
        self,
        case: str,
        step: Mapping[str, Any],
        surfaces: Mapping[str, ConnectorSurface | None],
    ) -> None:
        connector, tool = step.get("connector"), step.get("tool")
        surface = surfaces.get(str(connector))
        if not tool or surface is None:
            return
        if tool not in surface.tools:
            repair = f"the case {case} calls it; serve it or correct the case"
            self.add("USE_CASE_TOOL_MISSING", surface.connector, tool, "", repair)
            return
        agent = str(step.get("agent") or "").partition("/prompts/")[2]
        document = surface.prompts.get(agent)
        if document and tool not in (document.get("agent") or {}).get("tools", ()):
            repair = f"the case {case} lets this agent call it; give it the tool"
            self.add(
                "USE_CASE_AGENT_LACKS_TOOL", surface.connector, tool, agent, repair
            )


def use_case_findings(
    catalogue: Mapping[str, Any], packs: Iterable[CapturedConnectorPack]
) -> list[Finding]:
    """What the released cases of a published catalogue name and the packs lack.

    A case that is not released yet names parts that no pack can hold, so it is not read.

    Raises:
        ValueError: the document is no catalogue of the known format.
    """
    if catalogue.get("schema") != _CATALOGUE:
        raise ValueError(f"the catalogue is not of the format {_CATALOGUE}")
    cases = _Cases(packs)
    try:
        for case in catalogue["use_cases"]:
            if case["availability"] == _RELEASED:
                cases.case(case)
    except (KeyError, TypeError, AttributeError) as fault:
        raise ValueError("the catalogue is not readable") from fault
    return sorted(set(cases.found))


def _tree_pack(tree: Path) -> bytes:
    from scion_sdk.testing.pack_cli import _package
    from scion_sdk.testing.release_pack import whole_pack

    return whole_pack(_package(tree))


def _packs(place: Path) -> list[CapturedConnectorPack]:
    if place.suffix == ".whl":
        document = wheel_pack_document(place)
        if document is None:
            raise _Unreadable(f"{place} brings no pack")
        documents = [document]
    elif place.is_file():
        documents = [read_pack_file(place.read_bytes())]
    elif (place / "pyproject.toml").is_file():
        documents = [_tree_pack(place)]
    else:
        documents = [read_pack_file(p.read_bytes()) for p in sorted(place.glob("*.gz"))]
        if not documents:
            raise _Unreadable(f"{place} holds no pack and no connector")
    return [read_pack_document(document).pack for document in documents]


def _line(covered: AgentCoverage) -> str:
    counts = ", ".join(f"{k}s {c}/{t}" for k, (c, t) in covered.counts.items())
    return f"{covered.connector}: {counts}, {len(covered.findings)} findings"


def _text(results: list[AgentCoverage], cases: list[Finding]) -> Iterable[str]:
    total: Counter[tuple[str, int]] = Counter()
    for covered in results:
        yield _line(covered)
        for name in covered.development:
            yield f"  {name} is held by the host agent arbora-developer"
        for (agent, kind, pattern), names in covered.patterns.items():
            yield f"  {agent} takes {len(names)} {kind}s by {pattern}: {', '.join(names)}"
        for finding in covered.findings:
            yield f"  {finding}"
        for kind, numbers in covered.counts.items():
            total.update({(kind, place): n for place, n in enumerate(numbers)})
    kinds = dict.fromkeys(kind for kind, _ in total)
    counts = ", ".join(f"{k}s {total[k, 0]}/{total[k, 1]}" for k in kinds)
    faults = sum(len(covered.findings) for covered in results)
    yield f"{len(results)} connectors: {counts}, {faults} findings"
    for finding in cases:
        yield str(finding)


def main(argv: Sequence[str] | None = None) -> int:
    """Run ``connector-agent-coverage``; returns the process exit code."""
    parser = argparse.ArgumentParser(prog="connector-agent-coverage")
    parser.add_argument("places", nargs="+", type=Path, help="packs, wheels or a tree")
    parser.add_argument("--json", action="store_true", help="print one JSON document")
    parser.add_argument("--use-cases", type=Path, help="a published catalogue")
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    try:
        packs = [pack for place in args.places for pack in _packs(place)]
        results = [agent_coverage(pack_surface(pack)) for pack in packs]
        cases = []
        if args.use_cases:
            catalogue = json.loads(args.use_cases.read_text("utf-8"))
            cases = use_case_findings(catalogue, packs)
    except (*_REFUSALS, ValueError, RuntimeError) as error:
        sys.stderr.write(f"connector-agent-coverage: {error}\n")
        return 2
    if args.json:
        document = {
            "connectors": [covered.report() for covered in results],
            "use_cases": [vars(finding) for finding in cases],
        }
        sys.stdout.write(json.dumps(document, sort_keys=True) + "\n")
    else:
        sys.stdout.writelines(f"{line}\n" for line in _text(results, cases))
    return 1 if cases or any(covered.findings for covered in results) else 0
