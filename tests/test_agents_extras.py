"""The pydantic-ai stack is pinned once, in the SDK extras (R058)."""

from __future__ import annotations

import re
import tomllib
from importlib import import_module, metadata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STACK = ("pydantic-ai-slim", "pydantic-graph", "pydantic-ai-harness")
OWNERS = ("agents", "acp")


def _project() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _name(requirement: str) -> str:
    return re.split(r"[\[<>=!~; ]", requirement, maxsplit=1)[0].lower()


def _pins(requirements: list[str]) -> dict[str, str]:
    pins = {}
    for item in requirements:
        found = re.fullmatch(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([0-9][^;\s]*)", item)
        if found:
            pins[found.group(1).lower()] = found.group(2)
    return pins


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058.1")
def test_agents_and_acp_extras_pin_one_lockstep_release() -> None:
    extras = _project()["project"]["optional-dependencies"]
    agents = _pins(extras["agents"])
    assert set(agents) == set(STACK)
    assert agents["pydantic-ai-slim"] == agents["pydantic-graph"]
    slim = agents["pydantic-ai-slim"].split(".")
    assert agents["pydantic-ai-harness"] == f"0.{slim[1]}.{slim[2]}"
    assert "scion-sdk[agents]" in extras["acp"]
    assert _pins(extras["acp"])["pydantic-ai-harness"] == agents["pydantic-ai-harness"]
    assert any(i.startswith("pydantic-ai-harness[acp]") for i in extras["acp"])


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058.2")
@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058.4")
def test_no_other_section_pins_the_stack() -> None:
    data = _project()
    sections = {"dependencies": data["project"]["dependencies"]}
    for key, value in data["project"]["optional-dependencies"].items():
        if key not in OWNERS:
            sections[f"extra {key}"] = value
    for key, value in data["dependency-groups"].items():
        sections[f"group {key}"] = [v for v in value if isinstance(v, str)]
    offenders = [
        f"{where}: {item}"
        for where, items in sections.items()
        for item in items
        if _name(item) in STACK
    ]
    assert offenders == []


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058.5")
def test_lock_resolves_the_pinned_pair() -> None:
    extras = _project()["project"]["optional-dependencies"]
    wanted = _pins(extras["agents"])
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    locked = {p["name"]: p["version"] for p in lock["package"] if p["name"] in STACK}
    assert locked == wanted


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058")
@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058.3")
@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R058.6")
def test_installed_stack_matches_the_extra_and_the_acp_surface_imports() -> None:
    wanted = _pins(_project()["project"]["optional-dependencies"]["agents"])
    installed = {name: metadata.version(name) for name in STACK}
    assert installed == wanted
    acp = import_module("pydantic_ai_harness.experimental.acp")
    for name in ("InMemorySessionStore", "StoredSession", "default_coding_presenter"):
        assert hasattr(acp, name), name
