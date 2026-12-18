"""The whole-project tests run alone: the suite script splits them from the parallel step."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_heavy_marker_is_registered_and_the_suite_script_splits_on_it() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    markers = config["tool"]["pytest"]["ini_options"]["markers"]
    assert any(marker.startswith("heavy:") for marker in markers)
    script = (ROOT / "scripts/run_tests.sh").read_text(encoding="utf-8")
    assert '-m "not heavy"' in script and "-m heavy" in script
    assert "-n" not in script.split("-m heavy")[1], "the heavy step is never parallel"


def test_the_local_gate_runs_the_suite_through_the_script() -> None:
    hooks = (ROOT / ".config/pre-commit.yaml").read_text(encoding="utf-8")
    assert "bash scripts/run_tests.sh" in hooks
