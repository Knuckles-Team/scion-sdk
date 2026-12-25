"""The `scion-connector` command, the brief draft, the SDK range and the builder extra (SCION-CONNECTOR-BUILDER-R040 to R044)."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tomllib
import urllib.error
from pathlib import Path

import pytest
import yaml
from connector_builder_support import SDK_RANGE
from test_connector_builder_brief import CATALOG, WORKSPACE

from scion_sdk.connector_builder import (
    brief_draft,
    cli,
    proposed_surfaces,
    scaffold_brief,
    scaffold_overlap,
    sdk_pin,
)
from scion_sdk.connector_builder.api_surface import SurfaceError

ROOT = Path(__file__).resolve().parents[2]

OPENAPI = {
    "openapi": "3.0.3",
    "info": {
        "title": "Tide Gauge API",
        "description": "Reads sea level readings from a network of public tide gauges.",
        "version": "1",
    },
    "components": {
        "securitySchemes": {"key": {"type": "apiKey", "in": "query", "name": "api_key"}}
    },
    "paths": {
        "/stations": {
            "get": {
                "operationId": "listStations",
                "summary": "List the stations",
                "parameters": [
                    {"name": "region", "in": "query", "schema": {"type": "string"}}
                ],
            }
        },
        "/stations/{station_id}": {
            "get": {
                "operationId": "getStation",
                "summary": "Read one station",
                "parameters": [
                    {
                        "name": "station_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
            },
            "delete": {
                "operationId": "removeStation",
                "summary": "Remove one station",
                "parameters": [
                    {
                        "name": "station_id",
                        "in": "path",
                        "required": True,
                        "schema": {"type": "string"},
                    }
                ],
            },
        },
    },
}
FAKE_UV = '#!/bin/sh\n[ "$1" = "lock" ] || exit 64\n[ "$2" = "--check" ] && exit 0\necho "version = 1" > uv.lock\n'


@pytest.fixture(autouse=True)
def _free_name_lookups(monkeypatch):
    monkeypatch.setattr(scaffold_brief, "_probe", lambda url: "free")


@pytest.fixture
def fake_uv(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    uv = bin_dir / "uv"
    uv.write_text(FAKE_UV, encoding="utf-8")
    uv.chmod(uv.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")


@pytest.fixture
def openapi(tmp_path) -> Path:
    path = tmp_path / "tides.json"
    path.write_text(json.dumps(OPENAPI), encoding="utf-8")
    return path


# spec: SCION-CONNECTOR-BUILDER-R040
def test_the_console_script_is_declared_and_lists_every_command():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    assert (
        project["scripts"]["scion-connector"] == "scion_sdk.connector_builder.cli:main"
    )
    helped = subprocess.run(
        [sys.executable, "-m", "scion_sdk.connector_builder.cli", "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert helped.returncode == 0
    for command in (
        "new",
        "regenerate",
        "check",
        "brief",
        "scaffold",
        "complete",
        "name",
    ):
        assert command in helped.stdout, command


# spec: SCION-CONNECTOR-BUILDER-R040
def test_new_generates_the_whole_repository_and_check_passes_on_it(
    tmp_path, fake_uv, openapi, capsys, monkeypatch
):
    # The generated project is not installed here; running its tests and the effect
    # gate is proven by test_a_generated_connector_passes_check_and_its_gates.
    failures: list[tuple[str, str]] = []
    checked: list[Path] = []
    monkeypatch.setattr(
        cli, "check_commands", lambda repo, python: checked.append(repo) or failures
    )
    brief = tmp_path / "brief.yml"
    assert (
        cli.main(
            [
                "brief",
                "--openapi",
                str(openapi),
                "-o",
                str(brief),
                "--workspace",
                str(WORKSPACE),
                "--catalog",
                str(CATALOG),
            ]
        )
        == 0
    )
    out = tmp_path / "out"
    argv = [
        "new",
        str(brief),
        "--output-dir",
        str(out),
        "--workspace",
        str(WORKSPACE),
        "--catalog",
        str(CATALOG),
    ]
    assert cli.main(argv) == 0
    repo = out / "tide-gauge-connector"
    assert (repo / "uv.lock").is_file() and (repo / "connector/brief.yml").is_file()
    assert cli.main(["check", str(repo), "--catalog", str(CATALOG)]) == 0
    printed = capsys.readouterr().out
    assert "regeneration: the committed brief renders the tree unchanged" in printed
    assert "lock: uv.lock is present and current" in printed
    assert "contract: passed" in printed
    assert "tests: passed" in printed and "effects: passed" in printed
    assert checked == [repo.resolve()]
    failures.append(("effects", "WRITE_UNDECLARED"))
    assert cli.main(["check", str(repo), "--catalog", str(CATALOG)]) == 1
    assert "effects: FAILED\nWRITE_UNDECLARED" in capsys.readouterr().out
    # A checkout the organization does not hold yet is refused, not rendered over.
    assert cli.main(["regenerate", str(repo), "--catalog", str(CATALOG)]) == 2
    assert "REGENERATE_NOT_HELD" in capsys.readouterr().err


# spec: SCION-CONNECTOR-BUILDER-R040
def test_check_refuses_a_tree_that_drifted_from_its_brief(
    tmp_path, fake_uv, openapi, capsys
):
    brief = tmp_path / "brief.yml"
    cli.main(
        [
            "brief",
            "--openapi",
            str(openapi),
            "-o",
            str(brief),
            "--workspace",
            str(WORKSPACE),
            "--catalog",
            str(CATALOG),
        ]
    )
    out = tmp_path / "out"
    cli.main(
        [
            "new",
            str(brief),
            "--output-dir",
            str(out),
            "--workspace",
            str(WORKSPACE),
            "--catalog",
            str(CATALOG),
        ]
    )
    repo = out / "tide-gauge-connector"
    package = repo / "tide_gauge_connector"
    (package / "api_client.py").write_text("# edited by hand\n", encoding="utf-8")
    assert cli.main(["check", str(repo), "--catalog", str(CATALOG)]) == 2
    assert "REGENERATE_DRIFT" in capsys.readouterr().err


# spec: SCION-CONNECTOR-BUILDER-R040
def test_check_holds_a_hand_written_repository_to_the_sdk_contract(
    tmp_path, fake_uv, capsys
):
    package = tmp_path / "hand_connector"
    package.mkdir()
    (package / "__init__.py").write_text("import agent_utilities\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "hand-connector"\nversion = "0.1.0"\n'
        'dependencies = ["scion-sdk[mcp]>=0.17.1,<0.18"]\n'
        '[project.entry-points."scion_sdk.connector"]\n'
        'hand-connector = "hand_connector"\n',
        encoding="utf-8",
    )
    (tmp_path / "uv.lock").write_text("version = 1\n", encoding="utf-8")
    assert cli.main(["check", str(tmp_path)]) == 1
    printed = capsys.readouterr().out
    assert "contract: FAILED" in printed
    assert "agent_utilities" in printed


# spec: SCION-CONNECTOR-BUILDER-R040
def test_check_refuses_a_directory_that_is_no_connector(tmp_path, capsys):
    assert cli.main(["check", str(tmp_path)]) == 2
    assert "CHECK_NO_CONNECTOR" in capsys.readouterr().err


# spec: SCION-CONNECTOR-BUILDER-R042
def test_the_draft_validates_against_the_brief_schema_and_holds_what_the_document_states(
    tmp_path, openapi
):
    text = brief_draft.draft(str(openapi), None, WORKSPACE, CATALOG)
    path = tmp_path / "brief.yml"
    path.write_text(text, encoding="utf-8")
    brief = scaffold_brief.load(path)
    assert brief["name"] == "tide-gauge" and brief["kind"] == "rest"
    (upstream,) = brief["upstreams"]
    assert (upstream["auth"], upstream["key_param"]) == ("api_key", "api_key")
    assert [
        (op["name"], op["method"], op["path"]) for op in upstream["operations"]
    ] == [
        ("list_stations", "GET", "/stations"),
        ("get_station", "GET", "/stations/{station_id}"),
        ("remove_station", "DELETE", "/stations/{station_id}"),
    ]
    assert upstream["operations"][0]["query"] == ["region:string"]
    assert len(brief["joins"]) >= 3
    assert text.startswith("# Drafted from tides.json")


# spec: SCION-CONNECTOR-BUILDER-R042
def test_the_draft_names_the_name_the_caller_gives_and_refuses_what_it_cannot_read(
    tmp_path, openapi
):
    named = yaml.safe_load(
        brief_draft.draft(str(openapi), "sea-level", WORKSPACE, CATALOG)
    )
    assert named["name"] == "sea-level"
    for source in (tmp_path / "absent.json", tmp_path / "notes.txt"):
        source.write_text(
            "- a\n- b\n", encoding="utf-8"
        ) if source.name == "notes.txt" else None
        with pytest.raises(SurfaceError) as refused:
            brief_draft.draft(str(source), None, WORKSPACE, CATALOG)
        assert refused.value.code == "SURFACE_UNREADABLE"
    graphql = tmp_path / "schema.json"
    graphql.write_text(json.dumps({"data": {"__schema": {}}}), encoding="utf-8")
    with pytest.raises(SurfaceError) as unsupported:
        brief_draft.draft(str(graphql), None, WORKSPACE, CATALOG)
    assert unsupported.value.code == "SURFACE_UNSUPPORTED_VERSION"


# spec: SCION-CONNECTOR-BUILDER-R043
def test_the_generated_sdk_range_is_the_installed_release_up_to_its_next_minor():
    assert sdk_pin.sdk_pin("0.17.1") == ("0.17.1", "0.18")
    assert sdk_pin.sdk_pin("0.9.0") == ("0.9.0", "0.10")
    assert sdk_pin.sdk_pin("1.4.2") == ("1.4.2", "2")
    assert sdk_pin.sdk_pin("0.17.2.dev3") == ("0.17.2", "0.18")
    with pytest.raises(ValueError, match="not a release"):
        sdk_pin.sdk_pin("main")
    assert "scion-sdk[mcp]>={},<{}".format(*sdk_pin.sdk_pin()) == SDK_RANGE
    for module in ROOT.glob("scion_sdk/connector_builder/*.py"):
        text = module.read_text(encoding="utf-8")
        assert "SDK_FLOOR" not in text and "SDK_CAP" not in text, module.name


# spec: SCION-CONNECTOR-BUILDER-R043
def test_a_generated_pyproject_declares_the_range_of_the_sdk_that_generated_it(
    tmp_path, fake_uv, openapi, monkeypatch
):
    monkeypatch.setattr(sdk_pin, "__version__", "0.31.4")
    monkeypatch.setattr(scaffold_brief, "sdk_pin", lambda: sdk_pin.sdk_pin("0.31.4"))
    brief = yaml.safe_load(brief_draft.draft(str(openapi), None, WORKSPACE, CATALOG))
    files = scaffold_brief.tree(brief, CATALOG, WORKSPACE)
    dependencies = tomllib.loads(files["pyproject.toml"])["project"]["dependencies"]
    assert "scion-sdk[mcp,integrity]>=0.31.4,<0.32" in dependencies


# spec: SCION-CONNECTOR-BUILDER-R041
def test_the_overlap_search_reads_the_published_fleet_manifest_when_no_workspace_is_named(
    monkeypatch,
):
    manifest = WORKSPACE.read_bytes()

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, limit):
            return manifest[:limit]

    asked = []
    monkeypatch.setattr(
        scaffold_overlap.urllib.request,
        "urlopen",
        lambda request, timeout: asked.append(request.full_url) or Reply(),
    )
    names = {connector.name for connector in scaffold_overlap.load_manifest(None)}
    assert asked == [scaffold_overlap.PUBLIC_MANIFEST_URL]
    assert names == {
        connector.name for connector in scaffold_overlap.load_manifest(WORKSPACE)
    }


# spec: SCION-CONNECTOR-BUILDER-R041
def test_an_unreachable_published_manifest_refuses_and_never_skips_the_search(
    monkeypatch,
):
    def offline(request, timeout):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(scaffold_overlap.urllib.request, "urlopen", offline)
    with pytest.raises(scaffold_overlap.OverlapError) as refused:
        scaffold_overlap.require_free(None, "tide-gauge", ("TideRecord",))
    assert refused.value.code == "OVERLAP_UNAVAILABLE"
    assert "--workspace" in str(refused.value)


# spec: SCION-CONNECTOR-BUILDER-R044
def test_the_builder_stays_out_of_the_base_install_and_out_of_a_running_connector():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    assert metadata["optional-dependencies"]["builder"] == ["scion-sdk[mcp,validation]"]
    assert not any(
        "jsonschema" in dependency for dependency in metadata["dependencies"]
    )
    probe = (
        "import sys, scion_sdk.connector, scion_sdk.mcp, scion_sdk.exceptions, scion_sdk.cli\n"
        "print(any(name.startswith('scion_sdk.connector_builder') for name in sys.modules))"
    )
    run = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert run.stdout.strip() == "False"


# spec: SCION-CONNECTOR-BUILDER-R045
def test_the_sdk_declares_its_skills_so_the_door_finds_them():
    from scion_sdk.connector import installed_connectors

    sdk = {c.name: c for c in installed_connectors()}["scion-sdk"]
    found = {path.parent.name for path in sdk.dirs.skills.glob("*/SKILL.md")}
    assert {"connector-builder", "scion-sdk-development"} <= found
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    groups = project["project"]["entry-points"]
    assert groups["scion_sdk.connector"] == {"scion-sdk": "scion_sdk"}
    assert "scion_sdk.skill_providers" not in groups


# spec: SCION-CONNECTOR-BUILDER-R040
def test_tool_runs_a_maintenance_tool_and_refuses_an_unknown_one(capsys):
    fleet = sorted(proposed_surfaces.PROPOSED_SURFACES)[0]
    assert cli.main(["tool", "proposed-surfaces", fleet]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [row["name"] for row in listed] == [
        row["name"] for row in proposed_surfaces.PROPOSED_SURFACES[fleet]
    ]
    assert cli.main(["tool", "no-such-tool"]) == 2
    assert "usage: scion-connector tool" in capsys.readouterr().err
    assert cli.main(["tool", "proposed-surfaces", "no-such-fleet"]) == 2


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.28")
def test_the_links_command_names_each_link_and_the_reason_for_none(monkeypatch, capsys):
    from scion_sdk.ingest import live_declaration
    from scion_sdk.manifest.sources import IngestSourceDeclaration

    declared = IngestSourceDeclaration.model_validate(
        {
            "connector": "tide-mcp",
            "sources": [
                {
                    "source_id": "tide-keepers",
                    "record_type": "User",
                    "tools": ["tide_list_keepers"],
                    "id_field": "id",
                }
            ],
            "schema_mappings": {
                "User": {"ontology_class": "User", "fields": {"email": "email"}}
            },
        }
    )
    monkeypatch.setattr(live_declaration, "load_declaration", lambda package: declared)
    assert cli.main(["links", ".", "--package", "tide_mcp"]) == 0
    told = capsys.readouterr().out
    assert "links: none declared: LINK_PROPOSED" in told
    assert "tide-keepers: User.email" in told and "identity-alias-links" in told
