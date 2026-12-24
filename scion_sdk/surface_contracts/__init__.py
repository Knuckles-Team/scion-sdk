"""Connector surface contracts: tool use, surface links and data locations.

A connector declares, in ``<package>/connector_contracts.py``, three tuples
(SCION-CONNECTOR-CONTROL-R916):

* ``CONTRACTS``: :class:`ToolUseContract` values. Each names one task and the
  ordered :class:`ToolStep` calls that execute it, with their parameters,
  result fields and :class:`Refusal` shapes.
* ``LINKS``: :class:`SurfaceLink` values. Each joins prompts, skills and tools
  to the task they serve.
* ``LOCATIONS``: :class:`DataLocation` values. Each states which instance or
  store holds which ontology classes, and which tool reads them, so routing
  and federation resolve through the ontology.
* ``ROLES``: :class:`BusinessRole` values. Each names one business role the
  connector serves; a business-role prompt defines the agent for it.
* ``UPSTREAM_TOOLS``: :class:`UpstreamTool` values. A connector that proxies a
  provider's own MCP server registers no tool offline; it declares the tools
  the upstream serves, and :func:`surface_findings` treats each declared tool
  as served (SCION-CONNECTOR-CONTROL-R916.9).

Each packaged prompt is a complete agent definition: its ``agent`` object
names the kind, the tools, skills, data locations, guardrails and outputs
(SCION-CONNECTOR-CONTROL-R916.8, :func:`prompt_agent_findings`).

:func:`render_surface_turtle` writes the declaration as Turtle individuals
typed by the vocabulary in ``ontology/surface_contract.ttl``. Every class of
that vocabulary extends a core class; neither file imports the core ontology.
:func:`surface_findings` lists what a served surface lacks.
"""

from __future__ import annotations

import importlib
import importlib.util
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from importlib import resources
from pathlib import Path
from typing import Any

from scion_sdk.manifest.seed_graph import SeedTriple
from scion_sdk.ontology_namespaces import (
    CORE_NAMESPACE,
    SURFACE_CONTRACT_NAMESPACE,
)

__all__ = [
    "CONTRACT_NS",
    "CONTRIBUTOR_SKILL_SUFFIX",
    "CORE_NS",
    "PLATFORM_PROMPTS",
    "REGISTRY_TOOL_NAMES",
    "BusinessRole",
    "DataLocation",
    "Refusal",
    "SurfaceDeclaration",
    "SurfaceLink",
    "ToolStep",
    "ToolUseContract",
    "UpstreamTool",
    "load_surface",
    "names_an_effect",
    "prompt_agent_findings",
    "render_surface_turtle",
    "surface_contract_vocabulary",
    "surface_findings",
    "surface_seed_triples",
]

CONTRACT_NS = SURFACE_CONTRACT_NAMESPACE
CORE_NS = CORE_NAMESPACE
_CONTENT_SCHEMES = ("skill://", "ontology://", "shapes://")
#: Prompts every SDK server registers itself; a connector links none of them.
PLATFORM_PROMPTS = frozenset({"connector-status"})
#: The tools that a server with registered upstream servers adds for one session's view.
REGISTRY_TOOL_NAMES: tuple[str, ...] = (
    "registry_list_namespaces",
    "registry_activate",
    "registry_deactivate",
    "registry_status",
)
#: A skill named ``<name>-development`` guides contributors; it serves no task, so it needs no link.
CONTRIBUTOR_SKILL_SUFFIX = "-development"


def _strings(values: Iterable[str]) -> tuple[str, ...]:
    if isinstance(values, str):
        return (values,)
    return tuple(str(v) for v in values)


def _set(obj: object, name: str, value: object) -> None:
    object.__setattr__(obj, name, value)


@dataclass(frozen=True)
class Refusal:
    """One refusal a step can return: its code and the condition."""

    code: str
    when: str = ""


@dataclass(frozen=True)
class ToolStep:
    """One ordered tool call of a task."""

    tool: str
    params: tuple[str, ...] = ()
    result: tuple[str, ...] = ()
    refusals: tuple[Refusal, ...] = ()

    def __post_init__(self) -> None:
        _set(self, "params", _strings(self.params))
        _set(self, "result", _strings(self.result))
        _set(self, "refusals", tuple(self.refusals))


@dataclass(frozen=True)
class ToolUseContract:
    """Which tools a task uses, in what order."""

    task: str
    steps: tuple[ToolStep, ...]
    description: str = ""

    def __post_init__(self) -> None:
        _set(self, "steps", tuple(self.steps))


@dataclass(frozen=True)
class SurfaceLink:
    """Prompts, skills and tools joined to the task they serve."""

    task: str
    tools: tuple[str, ...] = ()
    prompts: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("tools", "prompts", "skills"):
            _set(self, name, _strings(getattr(self, name)))


@dataclass(frozen=True)
class DataLocation:
    """Which instance or store holds which classes, and the tool that reads them."""

    name: str
    holds: tuple[str, ...]
    instance: str
    read_tool: str
    store: str = ""
    route_param: str = ""
    federation_key: str = ""

    def __post_init__(self) -> None:
        _set(self, "holds", _strings(self.holds))


@dataclass(frozen=True)
class BusinessRole:
    """One business role the connector serves, and the tasks it performs."""

    name: str
    tasks: tuple[str, ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        _set(self, "tasks", _strings(self.tasks))


@dataclass(frozen=True)
class UpstreamTool:
    """One tool an upstream MCP server serves, declared so it can be checked offline.

    The served name is ``<upstream>_<tool>`` (SCION-CONNECTOR-CONTROL-R914.5).
    ``input_schema`` is the upstream's JSON Schema for the tool arguments and
    ``destructive`` mirrors the upstream's destructive annotation.
    """

    upstream: str
    tool: str
    description: str
    input_schema: Mapping[str, Any]
    destructive: bool = False

    @property
    def name(self) -> str:
        """The name the connector serves the tool under."""
        return f"{self.upstream}_{self.tool}"


@dataclass(frozen=True)
class SurfaceDeclaration:
    """The contracts, links, locations, roles and upstream tools of one connector."""

    connector: str
    contracts: tuple[ToolUseContract, ...] = ()
    links: tuple[SurfaceLink, ...] = ()
    locations: tuple[DataLocation, ...] = ()
    roles: tuple[BusinessRole, ...] = ()
    upstream_tools: tuple[UpstreamTool, ...] = ()
    #: Identifiers of the capabilities the connector's declaration claims.
    capabilities: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in (
            "contracts",
            "links",
            "locations",
            "roles",
            "upstream_tools",
            "capabilities",
        ):
            _set(self, name, tuple(getattr(self, name)))


def load_surface(
    package: str, connector: str | None = None
) -> SurfaceDeclaration | None:
    """Read ``<package>.connector_contracts``; ``None`` when the module is absent.

    The connector name defaults to the package's declared fleet name.
    """
    module_name = f"{package}.connector_contracts"
    try:
        found = importlib.util.find_spec(module_name)
    except ModuleNotFoundError:
        return None
    if found is None:
        return None
    module = importlib.import_module(module_name)
    if connector is None:
        from scion_sdk.connector_identity import connector_name

        connector = connector_name(package)
    return SurfaceDeclaration(
        connector=connector,
        contracts=tuple(getattr(module, "CONTRACTS", ())),
        links=tuple(getattr(module, "LINKS", ())),
        locations=_with_classes(package, connector, getattr(module, "LOCATIONS", ())),
        roles=tuple(getattr(module, "ROLES", ())),
        upstream_tools=tuple(getattr(module, "UPSTREAM_TOOLS", ())),
        capabilities=_declared_capabilities(package),
    )


def _with_classes(
    package: str, connector: str, locations: Iterable[DataLocation]
) -> tuple[DataLocation, ...]:
    """``locations`` with each class name as the address of the class it means.

    The connector's own ontology comes first. Of the core only an entry counts that a
    person has reviewed for this connector and location. Any other name stays a name; the
    check reports it, and the declaration gives its address.
    """
    found = tuple(locations)
    if all(":" in held for location in found for held in location.holds):
        return found
    from scion_sdk.ingest.live_declaration import ontology_classes
    from scion_sdk.ontology.core_catalog import reviewed_core_classes

    own = ontology_classes(Path(str(resources.files(package))))

    def resolved(location: DataLocation) -> DataLocation:
        known = {**reviewed_core_classes(connector, location.name), **own}
        return replace(
            location, holds=tuple(known.get(held, held) for held in location.holds)
        )

    return tuple(resolved(location) for location in found)


def _declared_capabilities(package: str) -> tuple[str, ...]:
    """The capability identifiers of ``<package>.connector_declaration``."""
    from scion_sdk.ingest.live_declaration import load_connector_declaration

    declared = load_connector_declaration(package)
    return tuple(claim.id for claim in declared.capabilities) if declared else ()


def surface_contract_vocabulary() -> str:
    """Return the packaged surface-contract vocabulary as Turtle text."""
    path = resources.files("scion_sdk") / "ontology" / "surface_contract.ttl"
    return path.read_text(encoding="utf-8")


# ── Turtle rendering ────────────────────────────────────────────────────────


def _literal(value: str | int) -> str:
    if isinstance(value, int):
        return str(value)
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )
    return f'"{escaped}"'


def _segment(value: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in value)


_PN_LOCAL = re.compile(r"[A-Za-z0-9_](?:[A-Za-z0-9_:.-]*[A-Za-z0-9_:-])?")


class _Graph:
    def __init__(self, connector: str) -> None:
        self.connector = connector
        self.subjects: dict[str, list[tuple[str, str]]] = {}

    def iri(self, kind: str, name: str) -> str:
        """The node IRI, written as a prefixed name under ``u:`` when the local part allows it (smaller body)."""
        local = f"{kind}:{_segment(name)}"
        if _PN_LOCAL.fullmatch(local):
            return f"u:{local}"
        return f"<urn:scion:{_segment(self.connector)}:{local}>"

    def add(self, subject: str, predicate: str, obj: str) -> None:
        pairs = self.subjects.setdefault(subject, [])
        if (predicate, obj) not in pairs:
            pairs.append((predicate, obj))

    def node(self, kind: str, name: str, core_class: str) -> str:
        subject = self.iri(kind, name)
        self.add(subject, "a", f"kg:{core_class}")
        self.add(subject, "rdfs:label", _literal(name))
        return subject

    def turtle(self) -> str:
        """The Turtle text, one block per subject in subject order."""
        blocks = []
        for subject in sorted(self.subjects):
            pairs = sorted(self.subjects[subject], key=lambda p: (p[0] != "a", p))
            body = " ;\n    ".join(f"{p} {o}" for p, o in pairs)
            blocks.append(f"{subject}\n    {body} .\n")
        return self._header() + "\n".join(blocks)

    def _header(self) -> str:
        lines = [
            f"@prefix u: <urn:scion:{_segment(self.connector)}:> .",
            f"@prefix kg: <{CORE_NS}> .",
            f"@prefix sc: <{CONTRACT_NS}> .",
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .",
            "",
        ]
        return "\n".join(lines) + "\n"


def _render_contract(graph: _Graph, contract: ToolUseContract) -> None:
    task = graph.node("task", contract.task, "Task")
    subject = graph.iri("contract", contract.task)
    graph.add(subject, "a", "sc:ToolUseContract")
    graph.add(subject, "sc:forTask", task)
    if contract.description:
        graph.add(subject, "rdfs:comment", _literal(contract.description))
    previous: str | None = None
    for order, step in enumerate(contract.steps, start=1):
        step_iri = graph.iri("step", f"{contract.task}.{order}")
        graph.add(subject, "kg:hasStep", step_iri)
        graph.add(step_iri, "a", "sc:ToolStep")
        graph.add(step_iri, "sc:stepOrder", _literal(order))
        graph.add(step_iri, "sc:callsTool", graph.node("tool", step.tool, "Tool"))
        for param in step.params:
            graph.add(step_iri, "sc:param", _literal(param))
        for result in step.result:
            graph.add(step_iri, "sc:resultField", _literal(result))
        for refusal in step.refusals:
            # One node per distinct refusal: steps that refuse alike share it.
            content = f"{refusal.code}\0{refusal.when}".encode()
            refusal_iri = graph.iri(
                "refusal", f"{refusal.code}-{sha256(content).hexdigest()[:12]}"
            )
            graph.add(step_iri, "sc:refusal", refusal_iri)
            graph.add(refusal_iri, "a", "sc:Refusal")
            graph.add(refusal_iri, "sc:refusalCode", _literal(refusal.code))
            if refusal.when:
                graph.add(refusal_iri, "sc:refusalWhen", _literal(refusal.when))
        if previous is not None:
            graph.add(previous, "kg:precedes", step_iri)
        previous = step_iri


def _render_link(graph: _Graph, link: SurfaceLink) -> None:
    task = graph.node("task", link.task, "Task")
    tools = [graph.node("tool", name, "Tool") for name in link.tools]
    for tool in tools:
        graph.add(tool, "sc:servesTask", task)
    for kind, names, core in (
        ("prompt", link.prompts, "Prompt"),
        ("skill", link.skills, "Skill"),
    ):
        for name in names:
            subject = graph.node(kind, name, core)
            graph.add(subject, "sc:servesTask", task)
            for tool in tools:
                graph.add(subject, "sc:usesTool", tool)


def _render_location(graph: _Graph, location: DataLocation) -> None:
    subject = graph.iri("location", location.name)
    graph.add(subject, "a", "sc:DataLocation")
    graph.add(subject, "rdfs:label", _literal(location.name))
    for held in location.holds:
        # A bare name is no class of the connector or of the core: it leads nowhere.
        if ":" in held:
            graph.add(subject, "sc:holdsClass", f"<{held}>")
    graph.add(subject, "sc:instance", _literal(location.instance))
    graph.add(subject, "sc:readTool", graph.node("tool", location.read_tool, "Tool"))
    for predicate, value in (
        ("sc:store", location.store),
        ("sc:routeParam", location.route_param),
        ("sc:federationKey", location.federation_key),
    ):
        if value:
            graph.add(subject, predicate, _literal(value))


def _render_role(graph: _Graph, role: BusinessRole) -> None:
    subject = graph.iri("role", role.name)
    graph.add(subject, "a", "sc:BusinessRole")
    graph.add(subject, "rdfs:label", _literal(role.name))
    if role.description:
        graph.add(subject, "rdfs:comment", _literal(role.description))
    for task in role.tasks:
        graph.add(subject, "sc:servesTask", graph.node("task", task, "Task"))


def _names(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list | tuple) else []


def _render_agent(graph: _Graph, name: str, document: Mapping[str, Any]) -> None:
    agent = document.get("agent")
    if not isinstance(agent, Mapping):
        return
    subject = graph.node("prompt", name, "Prompt")
    if agent.get("kind"):
        graph.add(subject, "sc:agentKind", _literal(str(agent["kind"])))
    if agent.get("business_role"):
        graph.add(
            subject, "sc:businessRole", graph.iri("role", str(agent["business_role"]))
        )
    for tool in _names(agent.get("tools")):
        graph.add(subject, "sc:usesTool", graph.node("tool", tool, "Tool"))
    for skill in _names(agent.get("skills")):
        graph.add(subject, "sc:usesSkill", graph.node("skill", skill, "Skill"))
    raw = agent.get("data")
    data: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
    for key, predicate in (
        ("reads", "sc:readsLocation"),
        ("writes", "sc:writesLocation"),
    ):
        for location in _names(data.get(key)):
            graph.add(subject, predicate, graph.iri("location", location))


def render_surface_turtle(
    declaration: SurfaceDeclaration,
    prompts: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    """Render ``declaration`` as deterministic Turtle individuals, with no imports.

    ``prompts`` maps each packaged prompt name to its JSON document; its
    ``agent`` object becomes the prompt's agent-definition triples.
    """
    return _surface_graph(declaration, prompts).turtle()


def surface_seed_triples(
    declaration: SurfaceDeclaration,
    prompts: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[SeedTriple, ...]:
    """The rendered declaration as seed triples for the ``catalog`` part (SCION-CONNECTOR-CONTROL-R999.2).

    Contracts, steps, links, locations, roles and prompt agents are individuals, so
    they ship as seed catalog data and never as an ontology member. Each IRI is
    written in full; a typed literal keeps its datatype. The result is sorted.
    """
    from rdflib import Graph, Literal, URIRef

    graph = Graph()
    graph.parse(data=render_surface_turtle(declaration, prompts), format="turtle")
    triples: set[SeedTriple] = set()
    for subject, predicate, obj in graph:
        if not isinstance(subject, URIRef) or not isinstance(predicate, URIRef):
            raise ValueError("a surface declaration renders only named subjects")
        if isinstance(obj, Literal):
            triples.add(
                SeedTriple(
                    str(subject),
                    str(predicate),
                    str(obj),
                    literal=True,
                    datatype=str(obj.datatype) if obj.datatype else None,
                    language=obj.language,
                )
            )
        elif isinstance(obj, URIRef):
            triples.add(SeedTriple(str(subject), str(predicate), str(obj)))
        else:
            raise ValueError("a surface declaration renders no blank node")
    return tuple(
        sorted(triples, key=lambda t: (t.subject, t.predicate, t.literal, t.object))
    )


def _surface_graph(
    declaration: SurfaceDeclaration,
    prompts: Mapping[str, Mapping[str, Any]] | None,
) -> _Graph:
    graph = _Graph(declaration.connector)
    for contract in declaration.contracts:
        _render_contract(graph, contract)
    for link in declaration.links:
        _render_link(graph, link)
    for location in declaration.locations:
        _render_location(graph, location)
    for role in declaration.roles:
        _render_role(graph, role)
    for name in sorted(prompts or {}):
        _render_agent(graph, name, (prompts or {})[name])
    _classify_tools(graph, declaration.capabilities or (declaration.connector,))
    return graph


def _classify_tools(graph: _Graph, categories: Iterable[str]) -> None:
    """Give each tool node the name and category the engine's tool shape needs."""
    for subject, pairs in graph.subjects.items():
        if ("a", "kg:Tool") not in pairs:
            continue
        name = next(o for p, o in pairs if p == "rdfs:label")
        graph.add(subject, "kg:name", name)
        for category in categories:
            graph.add(subject, "kg:capabilityCategory", _literal(category))


# ── findings ────────────────────────────────────────────────────────────────


def _resolve_ref(prop: Any, root: Mapping[str, Any]) -> Any:
    """Follow a local ``#/$defs/...`` (or ``#/definitions/...``) reference in the tool schema."""
    seen: set[str] = set()
    while isinstance(prop, Mapping) and isinstance(prop.get("$ref"), str):
        ref = prop["$ref"]
        if ref in seen or not ref.startswith("#/"):
            return prop
        seen.add(ref)
        target: Any = root
        for part in ref[2:].split("/"):
            target = target.get(part) if isinstance(target, Mapping) else None
        if target is None:
            return prop
        prop = target
    return prop


def _is_object_payload(prop: Any, root: Mapping[str, Any]) -> bool:
    prop = _resolve_ref(prop, root)
    return isinstance(prop, Mapping) and (
        prop.get("type") == "object" or "properties" in prop
    )


def _is_dispatch_selector(prop: Any, root: Mapping[str, Any]) -> bool:
    """Whether an ``action`` property selects an operation.

    A selector is a scalar (typically a string naming the operation). An ``action`` that is
    an object, or a union with any object variant, is the upstream API's own request body
    field: a tagged payload such as ``oneOf: [{AddFlags: {...}}, ..., "ClearAllFlags"]``,
    where a unit variant serializes as a bare string next to the object variants. A tool
    carrying such a field is still one tool per upstream operation, so it is not condensed.
    """
    prop = _resolve_ref(prop, root)
    if not isinstance(prop, Mapping):
        return False
    variants = prop.get("anyOf") or prop.get("oneOf")
    if variants:
        if any(_is_object_payload(v, root) for v in variants):
            return False
        return any(_is_dispatch_selector(v, root) for v in variants)
    return not _is_object_payload(prop, root)


def _surface_gaps(
    *,
    tools: set[str],
    prompts: set[str],
    skills: set[str],
    resources: set[str],
    tool_schemas: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    found: list[str] = []
    if not tools:
        found.append("no tools served")
    for name in sorted(tool_schemas):
        schema = tool_schemas[name] or {}
        properties = schema.get("properties") or {}
        if _is_dispatch_selector(properties.get("action"), schema):
            found.append(f"tool {name} routes an action parameter (condensed tool)")
    if not any(not uri.startswith(_CONTENT_SCHEMES) for uri in resources):
        found.append("no data resource served")
    if not prompts:
        found.append("no prompt served")
    if not skills:
        found.append("no skill served")
    if not any(uri.startswith("ontology://") for uri in resources):
        found.append("no ontology resource served")
    return found


def _upstream_tool_gaps(declaration: SurfaceDeclaration, local: set[str]) -> list[str]:
    """Names, descriptions, schemas and the destructive flag of the declared upstream tools."""
    found: list[str] = []
    seen: set[str] = set()
    for tool in declaration.upstream_tools:
        name = tool.name
        if not tool.upstream.strip() or not tool.tool.strip():
            found.append(f"upstream tool {name!r} names no upstream or no tool")
        if name in seen:
            found.append(f"upstream tool {name} is declared twice")
        seen.add(name)
        if name in local:
            found.append(f"upstream tool {name} collides with a local tool")
        if not tool.description.strip():
            found.append(f"upstream tool {name} has no description")
        schema = tool.input_schema
        if not isinstance(schema, Mapping) or schema.get("type") != "object":
            found.append(f"upstream tool {name} has no object input schema")
        elif not isinstance(schema.get("properties", {}), Mapping):
            found.append(f"upstream tool {name} has a malformed input schema")
        # Declarations are loaded from connector modules, so the flag is checked at run time.
        flag: object = tool.destructive
        if not isinstance(flag, bool):
            found.append(f"upstream tool {name} has no destructive annotation")
    return found


def _contract_gaps(declaration: SurfaceDeclaration, tools: set[str]) -> list[str]:
    if not declaration.contracts:
        return ["no tool-use contract declared"]
    found: list[str] = []
    refusals = 0
    for contract in declaration.contracts:
        if not contract.steps:
            found.append(f"contract {contract.task} has no step")
        for order, step in enumerate(contract.steps, start=1):
            refusals += len(step.refusals)
            if step.tool not in tools:
                found.append(
                    f"contract {contract.task} step {order} names unserved tool {step.tool}"
                )
            if not step.result:
                found.append(
                    f"contract {contract.task} step {order} has no result fields"
                )
    if not refusals:
        found.append("no refusal declared in any contract")
    stepped = {
        step.tool for contract in declaration.contracts for step in contract.steps
    }
    for name in sorted(tools - stepped):
        found.append(f"tool {name} has no contract step")
    return found


def _link_gaps(
    declaration: SurfaceDeclaration,
    tools: set[str],
    prompts: set[str],
    skills: set[str],
) -> list[str]:
    found: list[str] = []
    linked: dict[str, set[str]] = {"prompt": set(), "skill": set()}
    for link in declaration.links:
        for kind, names, served in (
            ("tool", link.tools, tools),
            ("prompt", link.prompts, prompts),
            ("skill", link.skills, skills),
        ):
            for name in names:
                linked.setdefault(kind, set()).add(name)
                if name not in served:
                    found.append(f"link {link.task} names unserved {kind} {name}")
    task_skills = {s for s in skills if not s.endswith(CONTRIBUTOR_SKILL_SUFFIX)}
    for kind, served in (("prompt", prompts), ("skill", task_skills)):
        for name in sorted(served - linked[kind]):
            found.append(f"{kind} {name} is not linked to a task")
    covered = {
        t
        for link in declaration.links
        if link.prompts or link.skills
        for t in link.tools
    }
    for name in sorted(tools - covered):
        found.append(f"tool {name} is named by no prompt or skill link")
    return found


def _location_gaps(declaration: SurfaceDeclaration, tools: set[str]) -> list[str]:
    if not declaration.locations:
        return ["no data location declared"]
    found: list[str] = []
    for location in declaration.locations:
        if location.read_tool not in tools:
            found.append(
                f"location {location.name} reads through unserved tool {location.read_tool}"
            )
        if not location.holds:
            found.append(f"location {location.name} holds no class")
        found += [
            f"location {location.name} holds {held}, which is no class of its "
            "ontology and no reviewed name of the core: declare the class with its "
            "parent, or give the full address of the class"
            for held in location.holds
            if ":" not in held
        ]
        if not location.instance:
            found.append(f"location {location.name} names no instance")
    return found


def surface_findings(
    declaration: SurfaceDeclaration | None,
    *,
    tools: set[str],
    prompts: set[str],
    skills: set[str],
    resources: set[str],
    tool_schemas: Mapping[str, Mapping[str, Any]] | None = None,
    prompt_documents: Mapping[str, Mapping[str, Any]] | None = None,
    destructive_tools: set[str] | None = None,
    read_only_tools: set[str] | None = None,
    effect_declared_tools: set[str] | None = None,
) -> list[str]:
    """List, sorted, what the served surface and its declaration lack.

    ``effect_declared_tools`` are the served tools that state an effect
    (read-only, destructive, or an explicit ``effect`` in their metadata);
    when given, every served tool that is not provably read-only and states
    none is a finding (SCION-CONNECTOR-CONTROL-R943).

    ``destructive_tools`` and ``read_only_tools`` are the served tools that carry
    each annotation (SCION-CONNECTOR-CONTROL-R941); when ``destructive_tools``
    is given, a tool named for a sending, publishing, paying or code-running
    effect must be declared destructive, and a prompt that names a destructive
    tool must list it for approval and say approval is needed.

    The SDK's own :data:`PLATFORM_PROMPTS` are ignored. ``prompt_documents``
    maps each served prompt to its document (``identity`` and ``agent``); when
    given, each prompt is checked as an agent definition.
    """
    prompts = set(prompts) - PLATFORM_PROMPTS
    local = set(tools)
    schemas = dict(tool_schemas or {})
    if declaration is not None:
        # A declared upstream tool counts as served; it is checked like a registered one.
        tools = local | {t.name for t in declaration.upstream_tools}
        schemas.update(
            {
                t.name: t.input_schema
                for t in declaration.upstream_tools
                if isinstance(t.input_schema, Mapping)
            }
        )
    found = _surface_gaps(
        tools=tools,
        prompts=prompts,
        skills=skills,
        resources=resources,
        tool_schemas=schemas,
    )
    if declaration is None:
        found.append("no connector_contracts declaration")
    else:
        found += _upstream_tool_gaps(declaration, local)
        found += _contract_gaps(declaration, tools)
        found += _link_gaps(declaration, tools, prompts, skills)
        found += _location_gaps(declaration, tools)
    declared_destructive: set[str] | None = None
    if destructive_tools is not None:
        from scion_sdk.surface_contracts._agents import effect_gaps

        declared_destructive = set(destructive_tools) | {
            t.name
            for t in (declaration.upstream_tools if declaration else ())
            if t.destructive
        }
        found += effect_gaps(tools, declared_destructive, set(read_only_tools or ()))
    if effect_declared_tools is not None:
        stated = (
            set(effect_declared_tools)
            | set(read_only_tools or ())
            | set(destructive_tools or ())
        )
        found += [
            f"tool {t} is not provably read-only and states no effect: declare it "
            "read-only, destructive, or state its write effect"
            for t in sorted(local - stated)
        ]
    if prompt_documents is not None:
        from scion_sdk.surface_contracts._agents import agent_gaps

        documents = {n: d for n, d in prompt_documents.items() if n in prompts}
        found += agent_gaps(declaration, documents, tools, skills, declared_destructive)
    return sorted(set(found))


def names_an_effect(tool: str) -> bool:
    """Whether a tool name says it sends, publishes, pays or runs code."""
    from scion_sdk.surface_contracts._agents import has_effect_name

    return has_effect_name(tool)


def prompt_agent_findings(
    document: Mapping[str, Any],
    declaration: SurfaceDeclaration | None,
    served_tools: set[str],
    skills: set[str],
    name: str = "prompt",
    destructive: set[str] | None = None,
) -> list[str]:
    """List what one prompt document lacks as a complete agent definition.

    ``destructive`` holds the destructive tools; a prompt that names one lists it
    in ``guardrails.approval_required`` and says approval is needed
    (SCION-CONNECTOR-CONTROL-R941).
    """
    from scion_sdk.surface_contracts._agents import prompt_gaps

    return prompt_gaps(name, document, declaration, served_tools, skills, destructive)
