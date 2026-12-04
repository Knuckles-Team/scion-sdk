"""Shared dependencies are declared once, in the SDK extras (R059)."""

from __future__ import annotations

import re
import tomllib
from importlib import metadata
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
#: The extras that group the packages two or more ecosystem repositories declare.
SHARED_EXTRAS = (
    "requests", "integrity", "mcp", "server", "auth", "a2a", "agents", "acp",
    "feeds", "dataprep", "dataframes", "db", "mssql", "graphql", "market",
    "stream", "vector", "workspace", "validation", "system", "terminal",
    "graph", "browser", "media", "observability", "testing",
    "testing-randomized", "lint", "release", "docs",
)  # fmt: skip


def _project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirements(extra: str) -> list[Requirement]:
    items = _project()["project"]["optional-dependencies"][extra]
    return [Requirement(item) for item in items]


def _own(requirement: Requirement) -> bool:
    return _norm(requirement.name) == "scion-sdk"


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.1")
def test_every_shared_group_is_an_extra() -> None:
    extras = _project()["project"]["optional-dependencies"]
    assert [name for name in SHARED_EXTRAS if name not in extras] == []


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.2")
def test_a_package_in_two_extras_carries_one_specifier() -> None:
    seen: dict[str, dict[str, str]] = {}
    for extra in _project()["project"]["optional-dependencies"]:
        for requirement in _requirements(extra):
            if _own(requirement):
                continue
            seen.setdefault(_norm(requirement.name), {})[extra] = str(
                requirement.specifier
            )
    split = {
        name: where for name, where in seen.items() if len(set(where.values())) > 1
    }
    assert split == {}


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.2")
def test_a_dependency_group_names_no_package_an_extra_carries() -> None:
    data = _project()
    carried = {
        _norm(req.name)
        for extra in data["project"]["optional-dependencies"]
        for req in _requirements(extra)
        if not _own(req)
    }
    declared = {
        f"{group}: {item}"
        for group, items in data["dependency-groups"].items()
        for item in items
        if isinstance(item, str) and _norm(Requirement(item).name) in carried
    }
    assert declared == set()


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.3")
def test_testing_randomized_adds_order_plugins_to_testing() -> None:
    extras = _project()["project"]["optional-dependencies"]
    assert "scion-sdk[testing]" in extras["testing-randomized"]
    names = {_norm(req.name) for req in _requirements("testing")}
    assert {
        "pytest",
        "pytest-asyncio",
        "pytest-timeout",
        "pytest-xdist",
        "pytest-cov",
    } <= names
    assert not {"pytest-randomly", "pytest-repeat"} & names


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.4")
def test_the_lock_resolves_every_floor() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked: dict[str, set[Version]] = {}
    for package in lock["package"]:
        if "version" in package:
            locked.setdefault(_norm(package["name"]), set()).add(
                Version(package["version"])
            )
    below: list[str] = []
    for extra in SHARED_EXTRAS:
        for requirement in _requirements(extra):
            if _own(requirement) or (
                requirement.marker is not None and "win32" in str(requirement.marker)
            ):
                continue
            versions = locked.get(_norm(requirement.name), set())
            if not any(
                requirement.specifier.contains(v, prereleases=True) for v in versions
            ):
                below.append(f"{extra}: {requirement}")
    assert below == []


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059")
@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.5")
def test_the_installed_testing_stack_satisfies_the_extra() -> None:
    wrong: list[str] = []
    for requirement in _requirements("testing"):
        installed = metadata.version(requirement.name)
        if not requirement.specifier.contains(installed, prereleases=True):
            wrong.append(
                f"{requirement.name} {installed} not in {requirement.specifier}"
            )
    assert wrong == []
    import pytest_asyncio  # noqa: F401
    import pytest_cov  # noqa: F401
    import pytest_timeout  # noqa: F401
    import xdist  # noqa: F401


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R059.6")
def test_the_sdk_groups_install_the_shared_tools_through_its_own_extras() -> None:
    groups = _project()["dependency-groups"]
    declared = {
        group: next(
            item
            for item in items
            if isinstance(item, str) and item.startswith("scion-sdk[")
        )
        for group, items in groups.items()
        if group in {"test", "typecheck", "docs"}
    }
    assert set(declared) == {"test", "typecheck", "docs"}
    assert "testing" in declared["test"].split("[")[1].rstrip("]").split(",")
    assert "lint" in declared["typecheck"].split("[")[1].rstrip("]").split(",")
    assert declared["docs"] == "scion-sdk[docs]"
