"""A group in a prompt source becomes exact names, from the server to the release."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from connector_dist import CLIENT, build
from pydantic import BaseModel

from scion_sdk.artifacts.delivered_pack import (
    PACK_FILE,
    DeliveredPack,
    pack_document,
    pack_file,
    read_pack_document,
)
from scion_sdk.artifacts.pack import build_connector_content_pack
from scion_sdk.connector import build_server
from scion_sdk.mcp.agent_groups import agent_groups, remember_groups, write_exact_names
from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.mcp.data_resources import resource_operations
from scion_sdk.ports.errors import MalformedArtifactError
from scion_sdk.testing.agent_coverage import main, pack_surface, use_case_findings
from scion_sdk.testing.conformance_run import run_check
from scion_sdk.testing.release_pack import (
    PackBuildError,
    build_release_pack,
    require_agent_coverage,
    whole_pack,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-BUILDER-R048.1")
CHECKED = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.2")
CASES = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.10")


class _Person(BaseModel):
    id: str
    name: str


GROUPS = ["demo_delete_*", "demo_l*"]
TOOLS = ["demo_delete_item", "demo_list_items"]
_DELETE = '''
    def delete_item(self, item_id: str) -> dict[str, str]:
        """Delete one demo item.

        DELETE /items/{item_id}
        """
        return {}


def get_client'''


def _tree(root: Path, *tools: str) -> Path:
    """A connector with a read and a delete whose two agents name ``tools``."""
    build(root)
    package = root / "democonn"
    client = CLIENT.replace("\n\ndef get_client", _DELETE)
    (package / "client.py").write_text(client, encoding="utf-8")
    for file in (package / "prompts").glob("*.json"):
        document = json.loads(file.read_text("utf-8"))
        document["agent"]["tools"] = list(tools)
        file.write_text(json.dumps(document), encoding="utf-8")
    return root


def _agents(document: bytes) -> dict[str, dict[str, Any]]:
    surface = pack_surface(read_pack_document(document).pack)
    return {name: dict(prompt["agent"]) for name, prompt in surface.prompts.items()}


def test_the_pack_and_the_seed_hold_exact_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_tree(tmp_path, *GROUPS)))
    document = whole_pack("democonn")
    for agent in _agents(document).values():
        assert agent["tools"] == TOOLS
        assert agent["patterns"] == {"tools": GROUPS}
        assert agent["guardrails"]["approval_required"] == ["demo_delete_item"]
    entries = read_pack_document(document).pack.archive
    seed = entries.data.decode("utf-8", "replace")
    assert "usesTool" in seed and "tool:demo_l*" not in seed


def test_the_server_writes_names_only_when_its_tools_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_tree(tmp_path, *GROUPS)))
    _, server = build_server("democonn", command_args=[])
    groups = agent_groups(server)
    assert groups is not None and set(groups.paths) == {"demo", "demo-curator"}
    assert write_exact_names(server) is False

    @server.tool(name="demo_late", annotations={"readOnlyHint": True})
    def late() -> str:
        """Read late."""
        return ""

    assert write_exact_names(server) is True
    agent = json.loads(dict(groups.written)["demo"])["agent"]
    assert agent["tools"] == ["demo_delete_item", "demo_late", "demo_list_items"]


def test_exact_names_leave_the_server_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_tree(tmp_path, *TOOLS)))
    _, server = build_server("democonn", command_args=[])
    remember_groups(server, "demo-mcp", tmp_path / "democonn")
    groups = agent_groups(server)
    assert groups is not None and not groups.paths
    assert write_exact_names(server) is False and groups.written == ()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.11")
def test_an_agent_gets_the_resource_of_its_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path, "demo_list_items")
    operator = root / "democonn" / "prompts" / "demo.json"
    document = json.loads(operator.read_text("utf-8"))
    document["agent"]["tools"] = ["demo_list_items", "demo_list_people"]
    operator.write_text(json.dumps(document), encoding="utf-8")
    curator = root / "democonn" / "prompts" / "demo-curator.json"
    document = json.loads(curator.read_text("utf-8"))
    document["agent"]["tools"] = ["demo_delete_item"]
    curator.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.syspath_prepend(str(root))
    _, server = build_server("democonn", command_args=[])
    assert resource_operations(server) == {}

    # Only a typed answer describes a record, and so gives a data resource.
    @server.tool(
        name="demo_list_people",
        annotations={"readOnlyHint": True, "destructiveHint": False},
    )
    def people() -> list[_Person]:
        """List the people."""
        return []

    assert write_exact_names(server) is True
    operations = resource_operations(server)
    assert set(operations.values()) == {"demo_list_people"}
    read = set(operations)
    groups = agent_groups(server)
    assert groups is not None
    written = {name: json.loads(text)["agent"] for name, text in groups.written}
    assert set(written) == {"demo"}
    assert read <= set(written["demo"]["resources"])
    assert write_exact_names(server) is False

    @server.tool(
        name="demo_view",
        annotations={"readOnlyHint": True},
        meta={"ui": {"resourceUri": "ui://demo-mcp/view.html"}},
    )
    def view() -> str:
        """Show it."""
        return ""

    # No agent has the tool of this view, so no agent gets it.
    assert write_exact_names(server) is False


def test_a_content_pack_refuses_a_group(tmp_path: Path) -> None:
    root = _tree(tmp_path, *GROUPS) / "democonn"
    content = ConnectorContent("demo-mcp", root, "1.0.0")
    with pytest.raises(MalformedArtifactError, match="AGENT_PATTERN_IN_CONTENT"):
        asyncio.run(build_connector_content_pack(content))


@CHECKED
def test_the_release_and_the_tests_of_a_connector_stop_at_a_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_tree(tmp_path, "demo_list_items")))
    with pytest.raises(PackBuildError, match=r"TOOL_WITHOUT_AGENT.*demo_delete_item"):
        build_release_pack("democonn")
    with pytest.raises(AssertionError, match=r"TOOL_WITHOUT_AGENT.*demo_delete_item"):
        run_check("agent_coverage", "democonn")


@CHECKED
def test_a_tool_behind_a_switch_needs_an_agent_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path, *TOOLS)
    init = root / "democonn" / "__init__.py"
    init.write_text(init.read_text("utf-8") + _SWITCHED, encoding="utf-8")
    monkeypatch.syspath_prepend(str(root))
    with pytest.raises(AssertionError, match=r"TOOL_WITHOUT_AGENT.*demo_report"):
        run_check("agent_coverage", "democonn")


_SWITCHED = """
import dataclasses

def _hook(context):
    from scion_sdk.config import setting
    if setting("DEMO_ENABLE_REPORTS", "") == "true":
        @context.server.tool(annotations={"readOnlyHint": True})
        def demo_report() -> str:
            "Give the report."
            return ""

connector = dataclasses.replace(connector, extra_registrations=(_hook,))
"""


@pytest.fixture
def pack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DeliveredPack:
    monkeypatch.syspath_prepend(str(_tree(tmp_path / "tree", *GROUPS)))
    return read_pack_document(whole_pack("democonn"))


@CHECKED
def test_the_command_reads_packs_and_trees(
    pack: DeliveredPack, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    require_agent_coverage(pack.pack)
    file = tmp_path / PACK_FILE
    file.write_bytes(pack_file(pack_document(pack)))
    assert main([str(file)]) == 0
    said = capsys.readouterr().out
    assert "tools 2/2" in said
    assert "demo takes 1 tools by demo_l*: demo_list_items" in said
    assert main([str(tmp_path), "--json"]) == 0
    (report,) = json.loads(capsys.readouterr().out)["connectors"]
    assert report["counts"]["tool"] == {"covered": 2, "total": 2}
    assert main([str(tmp_path / "tree")]) == 0
    assert main([str(tmp_path / "none")]) == 2


def _case(**changes: Any) -> dict[str, Any]:
    step = {"connector": "demo-agent", "tool": "demo_list_items"}
    case = {
        "id": "list",
        "availability": "works_today",
        "agents": ["demo-agent/prompts/demo", "arbora/prompts/writer"],
        "connectors": [{"id": "demo-agent", "min_version": "1.2.0"}],
        "steps": [{**step, "agent": "demo-agent/prompts/demo"}, {"tool": None}],
    }
    return {**case, **changes}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R961.12")
def test_the_mark_is_read_from_the_front_matter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _tree(tmp_path, *TOOLS)
    skill = root / "democonn" / "skills" / "change-demo" / "SKILL.md"
    skill.parent.mkdir()
    text = "---\nname: change-demo\ndomain: development\ndescription: Change it.\n---\n"
    skill.write_text(text + "# Change\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(root))
    assert main([str(root)]) == 0
    assert (
        "change-demo is held by the host agent arbora-developer"
        in capsys.readouterr().out
    )


@CASES
@pytest.mark.parametrize(
    ("changes", "codes"),
    [
        ({}, []),
        ({"availability": "planned", "agents": ["demo-agent/prompts/none"]}, []),
        ({"agents": ["demo-agent/prompts/none"]}, ["USE_CASE_AGENT_MISSING"]),
        (
            {"steps": [{"connector": "demo-agent", "tool": "demo_none"}]},
            ["USE_CASE_TOOL_MISSING"],
        ),
        (
            {"connectors": [{"id": "demo-agent", "min_version": "1.10.0"}]},
            ["USE_CASE_RELEASE_TOO_OLD"],
        ),
        (
            {"connectors": [{"id": "other", "min_version": None}], "agents": []},
            ["USE_CASE_CONNECTOR_UNKNOWN"],
        ),
    ],
)
def test_a_released_case_names_what_the_packs_hold(
    pack: DeliveredPack, changes: dict[str, Any], codes: list[str]
) -> None:
    catalogue = {"schema": "usecase-catalogue/2", "use_cases": [_case(**changes)]}
    assert [f.code for f in use_case_findings(catalogue, [pack.pack])] == codes


@CASES
def test_an_agent_without_the_tool_of_its_step_is_a_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(_tree(tmp_path, "demo_delete_item")))
    held = read_pack_document(whole_pack("democonn")).pack
    catalogue = {"schema": "usecase-catalogue/2", "use_cases": [_case()]}
    (found,) = use_case_findings(catalogue, [held])
    assert (found.code, found.name, found.agent) == (
        "USE_CASE_AGENT_LACKS_TOOL",
        "demo_list_items",
        "demo",
    )


@CASES
def test_the_command_judges_the_published_cases(
    pack: DeliveredPack, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    file, cases = tmp_path / PACK_FILE, tmp_path / "cases.json"
    file.write_bytes(pack_file(pack_document(pack)))
    for case, status in (
        ({"id": "x"}, 2),
        (_case(agents=["demo-agent/prompts/x"]), 1),
        (_case(), 0),
    ):
        catalogue = {"schema": "usecase-catalogue/2", "use_cases": [case]}
        cases.write_text(json.dumps(catalogue), encoding="utf-8")
        assert main([str(file), "--use-cases", str(cases)]) == status
    assert "USE_CASE_AGENT_MISSING" in capsys.readouterr().out
