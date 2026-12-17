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


# spec: SCION-CONNECTOR-BUILDER-R022
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R022")
def test_every_generated_readme_opens_with_the_three_front_door_pointers(tmp_path):
    for name, files in _trees(tmp_path).items():
        lines = files["README.md"].splitlines()
        fleet = lines[0].removeprefix("# ")
        block = files["README.md"].split("\n\n")[1]
        assert f"](https://knuckles-team.github.io/{fleet}/)" in block, name
        assert (
            f"](https://knuckles-team.github.io/.github/architecture/#repo={fleet})"
            in block
        ), name
        assert "](https://knuckles-team.github.io/)" in block, name
        scaffold_readme.check_front_door(files["README.md"], fleet)


# spec: SCION-CONNECTOR-BUILDER-R022
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R022")
def test_the_header_names_the_regeneration_command_only_where_a_brief_exists(tmp_path):
    rest = _rest_tree(tmp_path)["README.md"]
    recipe = _recipe_tree()["README.md"]
    assert "scion-connector regenerate ." in rest
    header = scaffold_readme.front_door_header("demo-connector", brief=True)
    assert header.splitlines()[0].count("](") == 3
    assert "scion-connector regenerate" not in recipe
    assert "scion-connector check ." in recipe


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
    fleet = text.splitlines()[0].removeprefix("# ")
    broken = text.replace(
        f"[Canopy](https://knuckles-team.github.io/.github/architecture/#repo={fleet})",
        "Canopy",
    )
    with pytest.raises(SurfaceError) as refusal:
        scaffold_readme.check_front_door(broken, fleet)
    assert refusal.value.code == "README_HEADER_INCOMPLETE"
    assert "canopy" in str(refusal.value)
    root = _write(tmp_path / "repo", {"README.md": broken})
    found = check_connector_contract._readme_violations(root, {"name": fleet})
    assert found and "README_HEADER_INCOMPLETE" in found[0]


# spec: SCION-CONNECTOR-BUILDER-R022
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R022")
def test_a_generated_readme_calls_a_tool_with_the_current_door_shape(tmp_path):
    section = scaffold_readme.door_section("demo-connector", "`demo_get`")
    assert 'op="fleet.call"' in section and '"tool": "demo_get"' in section
    for name, files in _trees(tmp_path).items():
        readme = files["README.md"]
        assert 'op="fleet.call"' in readme, name
        assert "action=" not in readme, name
        assert "find(action=" not in readme, name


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
