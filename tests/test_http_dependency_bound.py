"""The HTTP client dependency stays below its next major release."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.spec("SCION-QUALITY-RELEASE-R022")
def test_the_project_and_the_lock_bound_httpx_below_one() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    declared = [
        requirement
        for group in (
            project["dependencies"],
            *project["optional-dependencies"].values(),
        )
        for requirement in map(Requirement, group)
        if requirement.name == "httpx"
    ]
    assert declared
    for requirement in declared:
        assert "1.0.dev6" not in requirement.specifier
        assert requirement.specifier.contains("1.0.0", prereleases=True) is False
    assert 'name = "httpx", specifier = ">=0.29.0,<1"' in (ROOT / "uv.lock").read_text()
