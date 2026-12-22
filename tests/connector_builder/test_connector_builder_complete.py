"""A generated connector meets every standard applied to connectors.

Rows: R022 (the README front-door header and the door shape), R046 (the typed
declaration and its certification test) and R040 (`check` runs every validator on
every repository). The trees are rendered in memory and written to disk only to
run the validators; the generated suite's own runtime proof is
`test_a_brief_generated_repository_passes_its_own_gates_with_zero_hand_edits`.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

import pytest
from test_connector_builder_brief import (
    CATALOG,
    _cli_tree,
    _free_name_lookups,  # noqa: F401 - the autouse fixture of the brief tests
    _rest_tree,
)

from scion_sdk.connector_builder import (
    check_connector_contract,
    scaffold_connector,
    scaffold_readme,
)
from scion_sdk.connector_builder.api_surface import SurfaceError


def _recipe_tree() -> dict[str, str]:
    return scaffold_connector.tree("demo-recipe-connector", catalog=CATALOG)


def _wrapped_tree() -> dict[str, str]:
    return scaffold_connector.tree(
        "demo-wrap-connector", wrap_mcp="https://example.invalid/mcp", catalog=CATALOG
    )


def _write(tmp_path: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return tmp_path


def _package(files: dict[str, str]) -> str:
    return next(rel.split("/")[0] for rel in files if rel.endswith("/__init__.py"))


def _trees(tmp_path: Path) -> dict[str, dict[str, str]]:
    return {
        "rest": _rest_tree(tmp_path),
        "cli": _cli_tree(tmp_path),
        "recipe": _recipe_tree(),
        "wrapped": _wrapped_tree(),
    }


# spec: SCION-CONNECTOR-BUILDER-R040
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R040")
def test_every_generated_tree_passes_every_contract_validator(tmp_path):
    for name, files in _trees(tmp_path).items():
        root = _write(tmp_path / name, files)
        package = _package(files)
        found = [
            *check_connector_contract.check_project(root, package),
            *check_connector_contract.check_sdk_rules(root, package),
        ]
        assert found == [], (name, found)


# spec: SCION-CONNECTOR-BUILDER-R040
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R040")
def test_the_contract_validator_still_refuses_what_the_trees_no_longer_carry(tmp_path):
    files = dict(_rest_tree(tmp_path))
    for rel in ("scripts/bootstrap.sh", "tests/test_connector_declaration.py"):
        files.pop(rel)
    files["AGENTS.md"] = files["AGENTS.md"].replace("<!-- agent-contract:start -->", "")
    files["pyproject.toml"] = files["pyproject.toml"].replace(
        "scion-sdk[mcp,integrity]", 'httpx>=0.29", "rdflib>=7.6", "scion-sdk[mcp]'
    )
    package = _package(files)
    files.pop(f"{package}/connector_declaration.py")
    root = _write(tmp_path / "bad", files)
    found = "\n".join(
        [
            *check_connector_contract.check_project(root, package),
            *check_connector_contract.check_sdk_rules(root, package),
        ]
    )
    for marker in (
        "pins httpx",
        "pins rdflib",
        "scripts/bootstrap.sh",
        "agent-contract",
        "connector_declaration.py",
    ):
        assert marker in found, marker


# spec: SCION-CONNECTOR-BUILDER-R040
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R040")
def test_a_pre_commit_file_with_the_pipelines_hooks_missing_is_refused(tmp_path):
    files = dict(_cli_tree(tmp_path))
    files[".pre-commit-config.yaml"] = files[".pre-commit-config.yaml"].replace(
        "  - id: secrets\n", ""
    )
    root = _write(tmp_path / "hooks", files)
    found = check_connector_contract._hook_violations(root)
    assert any("secrets" in line for line in found), found


def _fleet(readme: str) -> str:
    return re.search(
        r"\]\(https://knuckles-team\.github\.io/([a-z0-9-]+)/\)", readme
    ).group(1)


# spec: SCION-CONNECTOR-BUILDER-R022
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R022")
def test_every_generated_readme_opens_with_the_three_front_door_pointers(tmp_path):
    for name, files in _trees(tmp_path).items():
        readme = files["README.md"]
        fleet = _fleet(readme)
        block = readme.split("\n\n")[1]
        assert f"](https://knuckles-team.github.io/{fleet}/)" in block, name
        assert (
            f"](https://knuckles-team.github.io/architecture/#repo={fleet})" in block
        ), name
        assert "](https://knuckles-team.github.io/)" in block, name
        assert "/.github/" not in readme, name
        scaffold_readme.check_front_door(readme, fleet)


# spec: SCION-CONNECTOR-BUILDER-R022
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R022")
def test_a_readme_without_the_header_is_refused_missing(tmp_path):
    text = "# demo-connector\n\n![PyPI - Version](https://img.shields.io/pypi/v/demo)\n"
    with pytest.raises(SurfaceError) as refusal:
        scaffold_readme.check_front_door(text, "demo-connector")
    assert refusal.value.code == "README_HEADER_MISSING"
    with pytest.raises(SurfaceError) as untitled:
        scaffold_readme.check_front_door("no title", "demo-connector")
    assert untitled.value.code == "README_HEADER_MISSING"


# spec: SCION-CONNECTOR-BUILDER-R022
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R022")
def test_a_header_that_lost_a_pointer_is_refused_incomplete_and_names_it(tmp_path):
    text = _rest_tree(tmp_path)["README.md"]
    fleet = _fleet(text)
    broken = text.replace(
        f"[Canopy](https://knuckles-team.github.io/architecture/#repo={fleet})",
        "Canopy",
    )
    with pytest.raises(SurfaceError) as refusal:
        scaffold_readme.check_front_door(broken, fleet)
    assert refusal.value.code == "README_HEADER_INCOMPLETE"
    assert "canopy" in str(refusal.value)
    root = _write(tmp_path / "repo", {"README.md": broken})
    found = check_connector_contract._readme_violations(root, {"name": fleet})
    assert found and "README_HEADER_INCOMPLETE" in found[0]


APPROVED_HEADINGS = [
    "What you can ask",
    "Use it through Arbora",
    "Example",
    "Tools by purpose",
    "Settings",
    "Development",
    "License",
]


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_every_generated_readme_has_exactly_the_approved_structure(tmp_path):
    for name, files in _trees(tmp_path).items():
        readme = files["README.md"]
        assert [
            line[3:] for line in readme.splitlines() if line.startswith("## ")
        ] == APPROVED_HEADINGS, name
        assert readme.splitlines()[0].startswith("# "), name
        assert len([x for x in readme.splitlines() if x.startswith("[![")]) == 1, name
        assert readme.count("img.shields.io") <= 3 + 0, name
        assert 'op="fleet.call"' in readme and "action=" not in readme, name
        assert "and 2" not in readme and " more" not in readme, name
        for harness in ("claude-code", "opencode", "codex", "grok"):
            assert f"`{harness}`" in readme, (name, harness)
        assert "not enabled in your Arbora yet" in readme, name
        for setting in re.findall(r"^\| `([A-Z0-9_]+)` \| yes \|", readme, re.M):
            assert f"{setting}=" in readme.split("## Example")[0], (name, setting)


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_tools_table_lists_every_changing_tool_and_names_none_otherwise(tmp_path):
    rest = _rest_tree(tmp_path)["README.md"]
    table = rest.split("## Tools by purpose")[1].split("## Settings")[0]
    assert "| Purpose | What you can do | Tools that change or remove data |" in table
    assert "`ncei_delete_event`" in table
    assert "`ndbc_get_station`" not in table.split("|---|---|---|")[1]
    cli = _cli_tree(tmp_path)["README.md"]
    assert "| none |" in cli.split("## Tools by purpose")[1]


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_a_served_tool_with_no_declared_effect_refuses_the_readme(tmp_path):
    from scion_sdk.connector_builder.readme_render import ToolRecord, render_readme
    from scion_sdk.manifest.connector_profile import (
        ConnectorProfile,
        ProfileExample,
        ProfilePurpose,
    )

    profile = ConnectorProfile(
        sentence="Demo.",
        asks=("a?", "b?", "c?"),
        example=ProfileExample(tool="demo_get", text="Show it."),
        purposes=(
            ProfilePurpose(purpose="All", can_do="Everything.", tools=("demo_*",)),
        ),
    )
    tools = [ToolRecord("demo_get", "Get", "read"), ToolRecord("demo_run", "Run", None)]
    with pytest.raises(SurfaceError) as refusal:
        render_readme(title="Demo", dist="demo-connector", profile=profile, tools=tools)
    assert refusal.value.code == "README_EFFECT_UNDECLARED"
    assert "demo_run" in str(refusal.value)
    unplaced = [*tools[:1], ToolRecord("other_run", "Run", "write")]
    with pytest.raises(SurfaceError) as stray:
        render_readme(
            title="Demo", dist="demo-connector", profile=profile, tools=unplaced
        )
    assert stray.value.code == "README_PROFILE_CONTRADICTS_TOOLS"
    assert "other_run" in str(stray.value)


# spec: SCION-CONNECTOR-BUILDER-R046
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R046")
def test_every_tree_ships_a_typed_declaration_that_provides_nothing(tmp_path):
    for name, files in _trees(tmp_path).items():
        package = _package(files)
        module = ast.parse(files[f"{package}/connector_declaration.py"])
        bound = [
            node
            for node in module.body
            if isinstance(node, ast.Assign)
            and any(getattr(t, "id", "") == "DECLARATION" for t in node.targets)
        ]
        assert len(bound) == 1, name
        call = ast.unparse(bound[0].value)
        assert call.startswith("ConnectorDeclaration.provides_nothing(title="), name
        title = re.search(r"title=['\"]([^'\"]+)", call)
        assert title and title.group(1)[0].isupper(), name


# spec: SCION-CONNECTOR-BUILDER-R046
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R046")
def test_the_generated_declaration_test_certifies_the_served_connector(tmp_path):
    for name, files in _trees(tmp_path).items():
        text = files["tests/test_connector_declaration.py"]
        ast.parse(text)
        assert "certify_connector" in text and "declaration_defects == ()" in text, name
        assert "build_server(PACKAGE" in text, name
        sid = re.search(r'mark\.spec\("([^"]+)"\)', text)
        assert sid, name
        rows = "".join(
            body
            for rel, body in files.items()
            if rel.startswith("specs/") and rel.endswith("/requirements.md")
        )
        assert f"`{sid.group(1)}`" in rows, name


# spec: SCION-CONNECTOR-BUILDER-R046
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R046")
def test_a_generated_pyproject_declares_the_integrity_extra_and_pins_nothing_else(
    tmp_path,
):
    project = tomllib.loads(_rest_tree(tmp_path)["pyproject.toml"])["project"]
    assert len(project["dependencies"]) == 1
    assert project["dependencies"][0].startswith("scion-sdk[mcp,integrity]>=")


# spec: SCION-CONNECTOR-BUILDER-R046
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R046")
def test_a_declared_source_reads_its_typed_tool_by_arguments(tmp_path):
    """Certification pins `params_json` on a source unless the preset says `args`; the typed tools take none."""
    for name, files in _trees(tmp_path).items():
        sources = files[f"{_package(files)}/connector_sources.py"]
        if "source_meta(" in sources:
            assert '"params_style": "args"' in sources, name


def _demo_profile(**changes):
    from scion_sdk.manifest.connector_profile import (
        ConnectorProfile,
        ProfileExample,
        ProfilePurpose,
        ProfileSetting,
    )

    fields = {
        "sentence": "Demo.",
        "asks": ("a?", "b?", "c?"),
        "example": ProfileExample(
            tool="demo_get", arguments={"item_id": "1"}, text="Show it."
        ),
        "purposes": (
            ProfilePurpose(purpose="Items", can_do="Read.", tools=("demo_get",)),
        ),
        "settings": (
            ProfileSetting(
                name="DEMO_TOKEN", required=True, meaning="x", example="..."
            ),
        ),
    }
    return ConnectorProfile(**{**fields, **changes})


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_profile_refuses_what_a_reader_could_not_follow():
    from pydantic import ValidationError

    from scion_sdk.manifest.connector_profile import ProfileSetting, profile_problems

    with pytest.raises(ValidationError):
        _demo_profile(asks=("only one?",))
    with pytest.raises(ValidationError):
        ProfileSetting(name="DEMO_TOKEN", required=True, meaning="x")
    profile = _demo_profile()
    assert profile_problems(profile, {"demo_get": ("item_id",)}) == ()
    problems = " ".join(profile_problems(profile, {"demo_get": ("item_id", "other")}))
    assert "other" in problems
    problems = " ".join(profile_problems(profile, {"demo_list": ()}))
    assert "demo_get" in problems and "demo_list" in problems


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_declared_profile_is_served_and_read_back():
    from scion_sdk.manifest.connector_declaration import ConnectorDeclaration

    profile = _demo_profile()
    declaration = ConnectorDeclaration.provides_nothing(title="Demo", profile=profile)
    assert declaration.profile == profile
    assert declaration.served_fields()["profile"]["sentence"] == "Demo."


def _written_rest_tree(tmp_path, monkeypatch):
    files = _rest_tree(tmp_path)
    root = _write(tmp_path / "repo", files)
    package = _package(files)
    monkeypatch.syspath_prepend(str(root))
    for name in [m for m in sys.modules if m.split(".")[0] == package]:
        monkeypatch.delitem(sys.modules, name)
    return root, package


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_committed_readme_equals_the_render_from_the_served_tools(
    tmp_path, monkeypatch
):
    from scion_sdk.connector_builder.readme_check import check_readme, rendered_readme

    root, package = _written_rest_tree(tmp_path, monkeypatch)
    try:
        assert rendered_readme(root, package) == (root / "README.md").read_text(
            encoding="utf-8"
        )
        check_readme(root, package)
        (root / "README.md").write_text("# Edited by hand\n", encoding="utf-8")
        with pytest.raises(SurfaceError) as drift:
            check_readme(root, package)
        assert drift.value.code == "README_DRIFT"
        declaration = root / package / "connector_declaration.py"
        declaration.write_text(
            re.sub(
                r"PROFILE = ConnectorProfile\(.*?\n\)\n",
                "",
                declaration.read_text(encoding="utf-8"),
                flags=re.S,
            ).replace("profile=PROFILE,", ""),
            encoding="utf-8",
        )
        for name in [m for m in sys.modules if m.split(".")[0] == package]:
            sys.modules.pop(name)
        with pytest.raises(SurfaceError) as missing:
            check_readme(root, package)
        assert missing.value.code == "README_PROFILE_MISSING"
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] == package]:
            sys.modules.pop(name)


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_readme_command_prints_and_writes_the_render(tmp_path, monkeypatch, capsys):
    from scion_sdk.connector_builder import cli

    root, package = _written_rest_tree(tmp_path, monkeypatch)
    committed = (root / "README.md").read_text(encoding="utf-8")
    try:
        assert cli.main(["readme", str(root)]) == 0
        assert capsys.readouterr().out == committed
        (root / "README.md").write_text("old\n", encoding="utf-8")
        assert cli.main(["readme", str(root), "--write"]) == 0
        assert (root / "README.md").read_text(encoding="utf-8") == committed
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] == package]:
            sys.modules.pop(name)


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_static_tools_equal_the_served_tools_and_the_profile_round_trips(
    tmp_path, monkeypatch
):
    from scion_sdk.connector_builder import readme_profile, readme_render, readme_tools

    files = _recipe_tree()
    root = _write(tmp_path / "recipe", files)
    package = _package(files)
    monkeypatch.syspath_prepend(str(root))
    try:
        prefix = package
        static = {
            tool.name: tool.effect
            for tool in readme_tools.static_api_tools(
                (root / package / "api/api_client_operations.py").read_text(
                    encoding="utf-8"
                ),
                prefix,
            )
        }
        live = {tool.name: tool.effect for tool in readme_tools.live_tools(package)}
        assert static == live and set(live.values()) == {"read", "destructive"}
        names = scaffold_connector._names("demo-recipe-connector")
        names["short_snake"] = names["short"].replace("-", "_")
        readme, declaration = scaffold_readme.front_page(
            names,
            files,
            wrap=False,
            proxy=False,
        )
        assert readme == files["README.md"]
        assert declaration == files[f"{package}/connector_declaration.py"]
        assert (
            readme_tools.static_operation_tool(
                "remove", "DELETE", "Remove it", declared_destructive=True
            ).effect
            == "destructive"
        )
        assert scaffold_readme.CANOPY_PAGE in readme
        assert scaffold_readme.ORG_PAGE in readme
        profile = readme_profile.default_profile(
            title="Demo",
            summary="Demo.",
            short=prefix,
            tools=readme_tools.live_tools(package),
            settings=readme_profile.profile_settings(
                [("DEMO_TOKEN", "Credential (server-side only)", "The token.")]
            ),
        )
        module = readme_profile.declaration_module("CONN-DEMO-R010", "Demo", profile)
        namespace: dict[str, object] = {}
        exec(compile(module, "connector_declaration.py", "exec"), namespace)
        assert namespace["PROFILE"] == profile
        assert {"claude-code", "opencode", "codex", "grok"} == set(
            readme_render.HARNESSES
        )
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] == package]:
            sys.modules.pop(name)


# spec: SCION-CONNECTOR-BUILDER-R047
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R047")
def test_the_install_line_names_the_package_only_once_it_is_published(tmp_path):
    from scion_sdk.connector_builder import readme_check
    from scion_sdk.connector_builder.readme_render import ToolRecord, render_readme
    from scion_sdk.manifest.connector_profile import (
        ConnectorProfile,
        ProfileExample,
        ProfilePurpose,
    )

    source = 'pip install "git+https://github.com/Knuckles-Team/demo-recipe-connector"'
    by_name = "pip install demo-recipe-connector\n"
    files = _recipe_tree()
    assert source in files["README.md"] and by_name not in files["README.md"]
    record = tmp_path / "CHANGELOG.md"
    assert not readme_check._published(tmp_path)
    record.write_text("## [Unreleased]\n", encoding="utf-8")
    assert not readme_check._published(tmp_path)
    record.write_text("## [1.0.0] - 2026-01-02\n", encoding="utf-8")
    assert readme_check._published(tmp_path)
    profile = ConnectorProfile(
        sentence="Demo.",
        asks=("a?", "b?", "c?"),
        example=ProfileExample(tool="demo_get", text="Show it."),
        purposes=(
            ProfilePurpose(purpose="All", can_do="Everything.", tools=("demo_*",)),
        ),
    )
    published = render_readme(
        title="Demo",
        dist="demo-recipe-connector",
        profile=profile,
        tools=[ToolRecord("demo_get", "Get", "read")],
        published=True,
    )
    assert by_name in published and source not in published
