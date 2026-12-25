"""A real wheel install without extras starts pytest and loads its entry points.

The SDK registers a pytest plugin, so every pytest run in an environment that has
the SDK loads it. It must load without the ``mcp`` extra
(SCION-CONNECTOR-CONTROL-R014.17).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NEEDS_EXTRA = 'install "scion-sdk[mcp]"'
#: The entry points that are the MCP feature itself.
MCP_ONLY = ["scion_sdk.transports:mcp"]

COMMANDS = """
from importlib.metadata import distribution
for ep in distribution("scion-sdk").entry_points:
    if ep.group == "console_scripts":
        print(ep.name)
"""
LOADS = """
from importlib.metadata import entry_points
for ep in entry_points():
    if ep.dist.name != "scion-sdk":
        continue
    try:
        ep.load()
    except ImportError as error:
        assert 'install "scion-sdk[mcp]"' in str(error), error
        print(f"{ep.group}:{ep.name}")
"""


def _run(*command: str | Path, cwd: Path) -> subprocess.CompletedProcess[str]:
    drop = ("PYTEST_", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
    env = {k: v for k, v in os.environ.items() if not k.startswith(drop)}
    return subprocess.run(
        [str(part) for part in command],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )


def _done(*command: str | Path, cwd: Path) -> str:
    result = _run(*command, cwd=cwd)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


@pytest.mark.heavy
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R014.17")
def test_a_base_wheel_install_starts_pytest_and_names_the_missing_extra(
    tmp_path: Path,
) -> None:
    uv = shutil.which("uv")
    assert uv, "uv builds and installs the wheel"
    venv = tmp_path / "venv"
    python = venv / "bin" / "python"
    _done(uv, "build", "--wheel", "--out-dir", tmp_path / "dist", ROOT, cwd=tmp_path)
    (wheel,) = (tmp_path / "dist").glob("*.whl")
    _done(uv, "venv", "--python", sys.executable, venv, cwd=tmp_path)
    _done(uv, "pip", "install", "--python", python, wheel, "pytest", cwd=tmp_path)

    project = tmp_path / "project"
    project.mkdir()
    (project / "test_plain.py").write_text("def test_plain():\n    pass\n")
    _done(python, "-I", "-m", "pytest", "-q", cwd=project)

    (project / "test_plain.py").write_text(
        "def test_approval(approval_verifier):\n    pass\n"
    )
    result = _run(python, "-I", "-m", "pytest", "-q", cwd=project)
    assert result.returncode == 1 and NEEDS_EXTRA in result.stdout, result.stdout

    assert _done(python, "-I", "-c", LOADS, cwd=project).split() == MCP_ONLY
    commands = _done(python, "-I", "-c", COMMANDS, cwd=project).split()
    assert "connector-release-pack" in commands
    for command in commands:
        assert "usage:" in _done(venv / "bin" / command, "--help", cwd=project)
