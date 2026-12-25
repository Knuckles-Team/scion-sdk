"""SCION-CONNECTOR-CONTROL-R916: connector surface contracts and self-check."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest
from connector_dist import CONTRACTS, build

from scion_sdk.ontology import core_catalog
from scion_sdk.surface_contracts import (
    CONTRACT_NS,
    CONTRIBUTOR_SKILL_SUFFIX,
    CORE_NS,
    BusinessRole,
    DataLocation,
    Refusal,
    SurfaceDeclaration,
    SurfaceLink,
    ToolStep,
    ToolUseContract,
    UpstreamTool,
    load_surface,
    prompt_agent_findings,
    render_surface_turtle,
    surface_contract_vocabulary,
    surface_findings,
)
from scion_sdk.testing.ontology_rollup import orphan_classes, parse_triples
from scion_sdk.testing.surface_check import main as check_main
from scion_sdk.testing.surface_check import surface_check
from scion_sdk.testing.surface_draft import (
    complete,
    complete_prompts,
    main,
    render_source,
    write_drafts,
)

_RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"


def _drop_demo() -> None:
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.fixture
def demo(tmp_path, monkeypatch):
    def install(**kwargs):
        _drop_demo()
        build(tmp_path, **kwargs)
        monkeypatch.syspath_prepend(str(tmp_path))
        return tmp_path

    yield install
    _drop_demo()


def _declaration() -> SurfaceDeclaration:
    return SurfaceDeclaration(
        connector="demo-mcp",
        contracts=[
            ToolUseContract(
                task="publish",
                steps=[
                    ToolStep(
                        "demo_get",
                        ["id"],
                        ["id", "title"],
                        [Refusal("NOT_FOUND", "no item")],
                    ),
                    ToolStep("demo_put", ["id", "body"], ["id"]),
                ],
            )
        ],
        links=[
            SurfaceLink(
                "publish",
                tools=["demo_get", "demo_put"],
                prompts=["op"],
                skills=["pub"],
            )
        ],
        locations=[
            DataLocation(
                "items",
                [CORE_NS + "Item"],
                "primary",
                "demo_get",
                store="db",
                route_param="site",
            )
        ],
        roles=[BusinessRole("publisher", tasks=["publish"])],
    )


_SERVED = {
    "tools": {"demo_get", "demo_put"},
    "prompts": {"op", "connector-status"},
    "skills": {"pub"},
    "resources": {
        "connector://resources",
        "ontology://demo-mcp/demo.ttl",
        "skill://pub/SKILL.md",
    },
}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.1")
def test_vocabulary_rolls_up_to_core_and_never_imports_it(tmp_path) -> None:
    text = surface_contract_vocabulary()
    path = tmp_path / "v.ttl"
    path.write_text(text)
    assert orphan_classes(path) == set()
    triples = parse_triples(text)
    declared = {s for s, p, o in triples if p == _RDF_TYPE and o.endswith("#Class")}
    assert {
        CONTRACT_NS + n
        for n in (
            "ToolUseContract",
            "ToolStep",
            "Refusal",
            "DataLocation",
            "BusinessRole",
        )
    } <= declared
    assert not [t for t in triples if t[1].endswith("#imports")]
    assert (
        CONTRACT_NS + "BusinessRole",
        "http://www.w3.org/2000/01/rdf-schema#subClassOf",
        CORE_NS + "Role",
    ) in triples


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.2")
def test_builders_normalise_lists_and_render_deterministic_individuals() -> None:
    decl = _declaration()
    assert decl.contracts[0].steps[0].params == ("id",)
    assert decl.locations[0].holds == (CORE_NS + "Item",)
    text = render_surface_turtle(decl)
    assert text == render_surface_turtle(_declaration())
    assert "owl:imports" not in text
    triples = set(parse_triples(text))
    contract = "urn:scion:demo-mcp:contract:publish"
    step1, step2 = (
        "urn:scion:demo-mcp:step:publish.1",
        "urn:scion:demo-mcp:step:publish.2",
    )
    assert (contract, _RDF_TYPE, CONTRACT_NS + "ToolUseContract") in triples
    assert (contract, CORE_NS + "hasStep", step1) in triples
    assert (step1, CORE_NS + "precedes", step2) in triples
    assert (
        step1,
        CONTRACT_NS + "callsTool",
        "urn:scion:demo-mcp:tool:demo_get",
    ) in triples
    assert ("urn:scion:demo-mcp:tool:demo_get", _RDF_TYPE, CORE_NS + "Tool") in triples
    assert (
        "urn:scion:demo-mcp:prompt:op",
        CONTRACT_NS + "usesTool",
        "urn:scion:demo-mcp:tool:demo_put",
    ) in triples
    assert (
        "urn:scion:demo-mcp:skill:pub",
        CONTRACT_NS + "servesTask",
        "urn:scion:demo-mcp:task:publish",
    ) in triples
    location = "urn:scion:demo-mcp:location:items"
    assert (
        location,
        CONTRACT_NS + "holdsClass",
        CORE_NS + "Item",
    ) in triples
    assert (
        location,
        CONTRACT_NS + "readTool",
        "urn:scion:demo-mcp:tool:demo_get",
    ) in triples
    assert (
        "urn:scion:demo-mcp:role:publisher",
        _RDF_TYPE,
        CONTRACT_NS + "BusinessRole",
    ) in triples


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.2")
def test_load_surface_reads_the_package_module(demo) -> None:
    root = demo()
    decl = load_surface("democonn")
    assert decl is not None and decl.connector == "demo-mcp"
    assert decl.contracts[0].steps[0].tool == "demo_list_items"
    assert decl.roles[0].name == "demo curator"
    _drop_demo()
    (root / "democonn/connector_contracts.py").unlink()
    assert load_surface("democonn") is None


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.11")
def test_a_location_names_declared_classes_or_the_check_reports_it(
    demo, monkeypatch
) -> None:
    reviewed = {
        "demo-mcp": {"demo-items": ["Issue"]},
        "other": {"demo-items": ["Task"]},
    }
    monkeypatch.setattr(core_catalog, "_reviewed_names", lambda: reviewed)
    root = demo()
    ontology = root / "democonn" / "ontology"
    own = next(
        s
        for path in ontology.glob("*.ttl")
        for s, p, o in parse_triples(path.read_text())
        if p == _RDF_TYPE and o.endswith("#Class") and s.endswith("DemoItem")
    )
    contracts = root / "democonn" / "connector_contracts.py"
    text = contracts.read_text()
    held = 'holds=("DemoItem", "Issue", "Task"),'
    contracts.write_text(text.replace('holds=("DemoItem",),', held))
    _drop_demo()
    decl = load_surface("democonn")
    assert decl is not None
    assert decl.locations[0].holds == (own, CORE_NS + "Issue", "Task")
    triples = parse_triples(render_surface_turtle(decl))
    written = {o for _s, p, o in triples if p == CONTRACT_NS + "holdsClass"}
    assert written == {own, CORE_NS + "Issue"}
    found = surface_findings(decl, **_SERVED)
    named = [f for f in found if "is no class of its ontology" in f]
    assert len(named) == 1 and "holds Task," in named[0]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.4")
def test_a_complete_surface_has_no_findings() -> None:
    assert surface_findings(_declaration(), **_SERVED) == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.4")
def test_each_missing_element_is_a_named_finding() -> None:
    found = surface_findings(
        None,
        tools=set(),
        prompts={"connector-status"},
        skills=set(),
        resources={"skill://x/SKILL.md"},
    )
    for gap in (
        "no tools served",
        "no data resource served",
        "no prompt served",
        "no skill served",
        "no ontology resource served",
        "no connector_contracts declaration",
    ):
        assert gap in found
    routed = surface_findings(
        _declaration(),
        **_SERVED,
        tool_schemas={"demo_get": {"properties": {"action": {}}}},
    )
    assert routed == ["tool demo_get routes an action parameter (condensed tool)"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.4")
def test_contract_link_and_location_gaps_are_named() -> None:
    decl = SurfaceDeclaration(
        connector="demo-mcp",
        contracts=[ToolUseContract("t", [ToolStep("ghost")])],
        links=[SurfaceLink("t", tools=["demo_get"], prompts=["missing"])],
        locations=[DataLocation("l", [], "", "ghost")],
    )
    found = surface_findings(decl, **_SERVED)
    for gap in (
        "contract t step 1 names unserved tool ghost",
        "contract t step 1 has no result fields",
        "no refusal declared in any contract",
        "tool demo_put has no contract step",
        "tool demo_put is named by no prompt or skill link",
        "link t names unserved prompt missing",
        "prompt op is not linked to a task",
        "skill pub is not linked to a task",
        "location l reads through unserved tool ghost",
        "location l holds no class",
        "location l names no instance",
    ):
        assert gap in found
    assert surface_findings(SurfaceDeclaration("demo-mcp"), **_SERVED)[-3:] != []
    assert "no data location declared" in surface_findings(
        SurfaceDeclaration("demo-mcp"), **_SERVED
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.4")
def test_a_contributor_skill_needs_no_link() -> None:
    contributor = f"demo-mcp{CONTRIBUTOR_SKILL_SUFFIX}"
    served = {**_SERVED, "skills": {"pub", contributor}}
    found = surface_findings(SurfaceDeclaration("demo-mcp"), **served)
    assert "skill pub is not linked to a task" in found
    assert not any(contributor in gap for gap in found)


def _agent_document(**agent) -> dict:
    base = {
        "kind": "operator",
        "tools": ["demo_get"],
        "skills": ["pub"],
        "data": {"reads": ["items"], "writes": []},
        "guardrails": {"approval_required": [], "never": ["leak secrets"]},
        "outputs": ["report"],
    }
    base.update(agent)
    return {"identity": {"role": "operator", "goal": "publish"}, "agent": base}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.8")
def test_prompt_agent_definitions_are_validated() -> None:
    decl = _declaration()
    assert (
        prompt_agent_findings(
            _agent_document(), decl, {"demo_get", "demo_put"}, {"pub"}
        )
        == []
    )
    found = prompt_agent_findings(
        _agent_document(
            kind="business-role",
            tools=["demo_x"],
            skills=["nope"],
            data={},
            guardrails={},
            outputs=[],
        ),
        decl,
        {"demo_get"},
        {"pub"},
        name="p",
    )
    for gap in (
        "prompt p is a business-role agent with no business_role",
        "prompt p names unserved tool demo_x",
        "prompt p names tool demo_x that no contract step uses",
        "prompt p names unpackaged skill nope",
        "prompt p reads and writes no data location",
        "prompt p has no never guardrail",
        "prompt p names no output",
    ):
        assert gap in found
    assert prompt_agent_findings({}, decl, set(), set(), name="p") == [
        "prompt p has no identity.role",
        "prompt p has no identity.goal",
        "prompt p has no agent definition",
    ]
    roles = surface_findings(
        decl, **_SERVED, prompt_documents={"op": _agent_document()}
    )
    assert "business role publisher has no business-role prompt" in roles
    role_doc = _agent_document(kind="business-role", business_role="publisher")
    assert "no operator prompt" in surface_findings(
        decl, **_SERVED, prompt_documents={"op": role_doc}
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.6")
def test_served_catalog_carries_the_declaration(demo) -> None:
    from fastmcp import Client

    from scion_sdk.connector import build_server

    demo()
    mcp = build_server("democonn", command_args=[])[1]

    async def read() -> tuple[set[str], str, dict]:
        async with Client(mcp) as client:
            uris = {str(r.uri) for r in await client.list_resources()}
            text = (await client.read_resource("seed://demo-mcp/catalog.ttl"))[0].text
            prompts = {p.name: p.meta for p in await client.list_prompts()}
            return uris, text, prompts

    uris, text, prompts = asyncio.run(read())
    assert "seed://demo-mcp/catalog.ttl" in uris
    assert "ontology://demo-mcp/contracts.ttl" not in uris
    triples = set(parse_triples(text))
    step = "urn:scion:demo-mcp:step:list-demo-items.1"
    assert (
        step,
        CONTRACT_NS + "callsTool",
        "urn:scion:demo-mcp:tool:demo_list_items",
    ) in triples
    assert (
        "urn:scion:demo-mcp:prompt:demo-curator",
        CONTRACT_NS + "businessRole",
        "urn:scion:demo-mcp:role:demo_curator",
    ) in triples
    assert (
        "urn:scion:demo-mcp:prompt:demo",
        CONTRACT_NS + "readsLocation",
        "urn:scion:demo-mcp:location:demo-items",
    ) in triples
    assert prompts["demo"]["team.knuckles/prompt"]["agent"]["kind"] == "operator"
    assert surface_check("democonn") == []
    assert check_main(["democonn"]) == 0


_ROUTED_TOOLS = """\
from typing import Any


def register_route_tools(mcp: Any) -> None:
    @mcp.tool
    def demo_route(action: str) -> str:
        return action
"""


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.6")
def test_self_check_flags_an_action_routed_tool(demo) -> None:
    init = (
        "from scion_sdk.connector import Connector\n"
        "from democonn.client import Api, get_client\n"
        "connector = Connector(api=Api, get_client=get_client, tools='democonn.routed', instructions='Demo.')\n"
    )
    demo(init=init, extra_files={"routed.py": _ROUTED_TOOLS})
    found = surface_check("democonn")
    assert "tool demo_route routes an action parameter (condensed tool)" in found
    assert check_main(["democonn"]) == 1


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.7")
def test_complete_drafts_a_full_declaration_for_a_bare_connector(demo) -> None:
    root = demo(contracts=None)
    (root / "democonn/prompts/demo-curator.json").unlink()
    (root / "democonn/prompts/demo.json").write_text(
        json.dumps(
            {
                "identity": {"role": "r", "goal": "g"},
                "instructions": {"core_directive": "Run demo_list_items."},
            }
        )
    )
    source = complete("democonn")
    assert source == complete("democonn")
    namespace: dict = {}
    exec(compile(source, "connector_contracts.py", "exec"), namespace)
    contract = namespace["CONTRACTS"][0]
    assert contract.task == "demo-list-items"
    assert contract.steps[0].result == ("id",) or contract.steps[0].result
    assert {r.code for r in contract.steps[0].refusals} == {
        "ACCESS_DENIED",
        "NOT_FOUND",
    }
    assert {link.task for link in namespace["LINKS"]} >= {"demo", "demo-skill"}
    assert namespace["LOCATIONS"][0].holds == ("DemoItem",)
    assert namespace["ROLES"][0].name == "demo administrator"
    prompts = complete_prompts("democonn")
    assert set(prompts) == {
        "prompts/demo-mcp-operator.json",
        "prompts/demo-mcp-demo-administrator.json",
    }
    drafted = json.loads(prompts["prompts/demo-mcp-operator.json"])
    assert drafted["agent"]["tools"] == ["demo_list_items"]
    assert main(["complete", "democonn", "--write"]) == 0
    assert (root / "democonn/connector_contracts.py").is_file()
    assert (root / "democonn/prompts/demo-mcp-operator.json").is_file()
    assert main(["complete"]) == 2


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.7")
def test_complete_keeps_hand_written_entries(demo) -> None:
    demo()
    namespace: dict = {}
    exec(compile(complete("democonn"), "c.py", "exec"), namespace)
    tasks = [c.task for c in namespace["CONTRACTS"]]
    assert tasks == ["list-demo-items"]
    assert [r.name for r in namespace["ROLES"]] == ["demo curator"]
    assert complete_prompts("democonn") == {}
    assert "ToolUseContract(" in CONTRACTS


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.3")
def test_no_declaration_adds_no_catalog_triples(demo, tmp_path: Path) -> None:
    from scion_sdk.mcp.content import ConnectorContent, seed_declaration

    demo(contracts=None)
    content = ConnectorContent(
        connector="demo-mcp", package_root=tmp_path / "democonn", package_version="1"
    )
    assert seed_declaration(content, []).catalog == ()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.7")
def test_private_helpers_agree_with_the_public_entry_points(demo) -> None:
    from scion_sdk.connector import build_server
    from scion_sdk.surface_contracts import PLATFORM_PROMPTS
    from scion_sdk.surface_contracts import _agents as _surface_agents
    from scion_sdk.testing.surface_check import ServedSurface, served_surface

    demo()
    assert "connector-status" in PLATFORM_PROMPTS
    assert _surface_agents.AGENT_KINDS == ("operator", "business-role")
    surface = served_surface(build_server("democonn", command_args=[])[1])
    assert isinstance(surface, ServedSurface)
    decl = load_surface("democonn")
    assert (
        _surface_agents.agent_gaps(
            decl, surface.prompt_documents, surface.tools, surface.skills
        )
        == []
    )
    assert (
        _surface_agents.prompt_gaps(
            "demo",
            surface.prompt_documents["demo"],
            decl,
            surface.tools,
            surface.skills,
        )
        == []
    )
    assert complete("democonn") == complete("democonn")
    assert complete_prompts("democonn") == {}
    assert render_source(decl).startswith('"""Surface contracts')
    drafts = write_drafts("democonn", write=False)
    assert [path for path, _ in drafts] == ["connector_contracts.py"]


def _proxy_declaration(tools: list[UpstreamTool]) -> SurfaceDeclaration:
    """A proxy connector: no local tool, every tool declared from the upstream."""
    return SurfaceDeclaration(
        connector="proxy-mcp",
        contracts=[
            ToolUseContract(
                "inspect",
                [
                    ToolStep(
                        "up_list", ["zone"], ["items"], [Refusal("DENIED", "no scope")]
                    )
                ],
            )
        ],
        links=[
            SurfaceLink("inspect", tools=["up_list"], prompts=["op"], skills=["pub"])
        ],
        locations=[DataLocation("items", [CORE_NS + "Item"], "primary", "up_list")],
        upstream_tools=tools,
    )


_LIST = UpstreamTool(
    "up", "list", "List items.", {"type": "object", "properties": {"zone": {}}}
)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.9")
def test_declared_upstream_tools_count_as_served_and_are_checked_like_registered_ones() -> (
    None
):
    served = {**_SERVED, "tools": set()}
    assert surface_findings(_proxy_declaration([_LIST]), **served) == []
    assert "no tools served" in surface_findings(_proxy_declaration([]), **served)
    assert _LIST.name == "up_list"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.9")
def test_declared_upstream_tool_gaps_are_named() -> None:
    served = {**_SERVED, "tools": {"up_local"}}
    tools = [
        _LIST,
        UpstreamTool("up", "list", "", {"type": "array"}),
        UpstreamTool("up", "local", "Clashes.", {"type": "object"}),
        UpstreamTool(
            "up", "route", "Routes.", {"type": "object", "properties": {"action": {}}}
        ),
        UpstreamTool("up", "bad", "Bad flag.", {"type": "object"}, destructive="yes"),  # type: ignore[arg-type]
    ]
    found = surface_findings(_proxy_declaration(tools), **served)
    for gap in (
        "upstream tool up_list is declared twice",
        "upstream tool up_list has no description",
        "upstream tool up_list has no object input schema",
        "upstream tool up_local collides with a local tool",
        "tool up_route routes an action parameter (condensed tool)",
        "upstream tool up_bad has no destructive annotation",
    ):
        assert gap in found
    assert "contract inspect step 1 names unserved tool up_list" not in found


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.9")
def test_load_surface_reads_upstream_tools(demo) -> None:
    root = demo()
    (root / "democonn" / "connector_contracts.py").write_text(
        "from scion_sdk.surface_contracts import UpstreamTool\n"
        "UPSTREAM_TOOLS = (UpstreamTool('up', 'list', 'List.', {'type': 'object'}),)\n",
        encoding="utf-8",
    )
    _drop_demo()
    declaration = load_surface("democonn", connector="demo-mcp")
    assert declaration is not None and declaration.upstream_tools[0].name == "up_list"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.3")
def test_catalog_triples_equal_the_rendered_declaration() -> None:
    from scion_sdk.surface_contracts import surface_seed_triples

    decl = _declaration()
    rendered = {s for s, _, _ in parse_triples(render_surface_turtle(decl))}
    seeded = surface_seed_triples(decl)
    assert seeded and {t.subject for t in seeded} == rendered
    assert list(seeded) == sorted(
        seeded, key=lambda t: (t.subject, t.predicate, t.literal, t.object)
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.4")
def test_an_action_body_field_of_the_upstream_api_is_not_a_condensed_tool() -> None:
    payload = {
        "anyOf": [{"type": "object", "properties": {"AddFlags": {"type": "object"}}}]
    }
    selector = {"type": "string", "enum": ["list", "get"]}
    body = surface_findings(
        _declaration(),
        **_SERVED,
        tool_schemas={"demo_get": {"properties": {"action": payload}}},
    )
    assert not [f for f in body if "condensed" in f]
    routed = surface_findings(
        _declaration(),
        **_SERVED,
        tool_schemas={"demo_get": {"properties": {"action": selector}}},
    )
    assert [f for f in routed if "condensed" in f]


def _flag_variant(tag: str) -> dict[str, object]:
    return {
        "type": "object",
        "required": [tag],
        "properties": {
            tag: {
                "type": "object",
                "required": ["flags"],
                "properties": {"flags": {"type": "array", "items": {"type": "string"}}},
            }
        },
    }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.4")
def test_a_tagged_union_body_field_with_a_unit_variant_is_not_a_condensed_tool() -> (
    None
):
    """An upstream ``action`` body field that mixes object variants with one bare-string
    unit variant (an externally tagged enum) is a payload, not an operation selector."""
    tagged = {
        "anyOf": [
            *(_flag_variant(t) for t in ("AddFlags", "RemoveFlags", "KeepFlags")),
            {"type": "string", "enum": ["ClearAllFlags"]},
        ]
    }
    referenced = {
        "type": "object",
        "$defs": {"EditFlags": {"oneOf": tagged["anyOf"]}},
        "properties": {"action": {"$ref": "#/$defs/EditFlags"}},
    }
    for schema in ({"properties": {"action": tagged}}, referenced):
        found = surface_findings(
            _declaration(), **_SERVED, tool_schemas={"demo_get": schema}
        )
        assert not [f for f in found if "condensed" in f], schema
    scalar_union = {
        "anyOf": [{"type": "string", "enum": ["list", "get"]}, {"type": "null"}]
    }
    routed = surface_findings(
        _declaration(),
        **_SERVED,
        tool_schemas={"demo_get": {"properties": {"action": scalar_union}}},
    )
    assert routed == ["tool demo_get routes an action parameter (condensed tool)"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.2")
def test_steps_that_refuse_alike_share_one_refusal_node():
    from rdflib import RDF, Graph, URIRef

    from scion_sdk.surface_contracts import (
        Refusal,
        SurfaceDeclaration,
        ToolStep,
        ToolUseContract,
        render_surface_turtle,
    )

    step = ToolStep("demo_get", refusals=(Refusal("NOT_FOUND", "no such item"),))
    other = ToolStep("demo_put", refusals=(Refusal("NOT_FOUND", "read only"),))
    text = render_surface_turtle(
        SurfaceDeclaration(
            "demo", contracts=(ToolUseContract("t", (step, step, other)),)
        )
    )
    graph = Graph().parse(data=text, format="turtle")
    ns = "https://knuckles-team.github.io/ontology/surface-contract#"
    assert len(set(graph.subjects(RDF.type, URIRef(f"{ns}Refusal")))) == 2
    assert len(list(graph.triples((None, URIRef(f"{ns}refusal"), None)))) == 3


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.11")
def test_a_reviewed_core_name_counts_for_its_connector_and_location_only() -> None:
    person = core_catalog.reviewed_core_classes("gramps-mcp", "gramps-people")
    assert person == {"Person": CORE_NS + "Person"}
    # In another connector the same word means a user account.
    assert core_catalog.reviewed_core_classes("jellyfin-mcp", "jellyfin-users") == {}
    assert core_catalog.reviewed_core_classes("new-connector", "people") == {}
    declared = core_catalog.declared_classes()
    names = {iri.rsplit("#", 1)[-1] for iri in declared}
    for locations in core_catalog._reviewed_names().values():
        for held in locations.values():
            assert set(held) <= names
