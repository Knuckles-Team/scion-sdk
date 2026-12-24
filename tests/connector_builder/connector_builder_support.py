"""Shared steps of the scaffold tests that install a generated connector and run the gates on it."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path

import pytest

#: The range every generated connector declares: the installed SDK release up to its next minor line.
_RELEASE = version("scion-sdk").split(".")
SDK_RANGE = f"scion-sdk[mcp]>={'.'.join(_RELEASE[:3])},<0.{int(_RELEASE[1]) + 1}"
#: The range of a connector generated from a brief: it also declares the `integrity` extra.
SDK_RANGE_BRIEF = SDK_RANGE.replace("[mcp]", "[mcp,integrity]")

_PROBE = """
import json
from scion_sdk.connector import build_server
from scion_sdk.mcp.tool_surface import registered_tools
_, mcp = build_server("{package}", command_args=["--transport", "stdio"])
print(json.dumps({{name: {{"read": bool(tool.annotations.read_only_hint),
    "destructive": bool(tool.annotations.destructive_hint),
    "args": sorted(tool.parameters.get("properties", {{}}))}}
    for name, tool in registered_tools(mcp).items()}}))
"""


#: Where the workers of one run share what is built once; `conftest.py` sets it.
shared: Path | None = None

#: What every generated connector and its gates import, so the copies start with bytecode.
_WARM = (
    "import medulla.client, scion_sdk.certify.certification, scion_sdk.testing.plugin"
)


def built_once(name: str, make: Callable[[Path], None]) -> Path:
    """The folder `name` that the first of a run's workers fills with `make`."""
    assert shared is not None, "conftest.py names the folder of this run"
    place = shared / name
    with open(shared / f"{name}.lock", "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (shared / f"{name}.done").exists():
            shutil.rmtree(place, ignore_errors=True)
            place.mkdir()
            make(place)
            (shared / f"{name}.done").touch()
    return place


def blank_environment(env: Path) -> Path:
    """The interpreter of an empty environment with this interpreter's packages behind its own."""
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(env)], check=True
    )
    python = env / "bin" / "python"
    (_site(python) / "shared.pth").write_text(
        "import site; site.addsitedir(" + repr(sysconfig.get_path("purelib")) + ")\n",
        encoding="utf-8",
    )
    return python


def _site(python: Path) -> Path:
    printed = subprocess.check_output(
        [str(python), "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"],
        text=True,
    )
    return Path(printed.strip())


def _install(python: Path, target: str) -> None:
    subprocess.run(
        ["uv", "pip", "install", "--python", str(python), "-q", "-e", target],
        check=True,
        capture_output=True,
    )


def _sdk_environment(env: Path) -> None:
    """Install this checkout's SDK so the connector's pin is satisfied by the code under review.

    A generated suite certifies its declaration against the SDK that generated it; a
    release that predates that check would fail it for a reason that is not the tree's.
    """
    python = blank_environment(env)
    sdk = Path(__file__).resolve().parents[2]
    _install(python, f"{sdk}[mcp,integrity,testing]")
    subprocess.run([str(python), "-c", _WARM], check=True, capture_output=True)


def install_connector(connector: Path, base: Path) -> Path:
    """The interpreter of a throwaway environment holding the connector with its own dependencies.

    The SDK is installed once in a run. Each connector gets its own environment, whose
    packages are links to that installation; an installer replaces a file, it never
    writes into it, so no environment changes another.
    """
    if shutil.which("uv") is None:
        pytest.skip("uv is not installed")
    sdk = built_once("sdk-environment", _sdk_environment) / "bin" / "python"
    python = blank_environment(base / "venv")
    shutil.copytree(_site(sdk), _site(python), copy_function=_link, dirs_exist_ok=True)
    _install(python, str(connector))
    return python


def _link(source: str, target: str) -> None:
    if not os.path.exists(target):
        os.link(source, target)


def served_tools(python: Path, package: str, cwd: Path) -> dict[str, dict]:
    """The tools the installed connector serves: read and destructive hints and argument names."""
    run = subprocess.run(
        [str(python), "-c", _PROBE.format(package=package)],
        cwd=cwd,
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout.splitlines()[-1])


def committed_copy(connector: Path, base: Path, name: str = "repo") -> Path:
    """A committed copy of the generated repository, as the gates read it."""
    repo = base / name
    shutil.copytree(connector, repo)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t",
    }
    for step in (
        ["init", "-q", "-b", "main"],
        ["add", "--", "."],
        ["commit", "-q", "-m", "scaffold"],
    ):
        subprocess.run(
            ["git", *step], cwd=repo, check=True, env=env, capture_output=True
        )
    return repo


def assert_own_tests(python: Path, connector: Path) -> None:
    """The generated repository passes its own tests, the SDK surface check included."""
    own = subprocess.run(
        [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rA"],
        cwd=connector,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert own.returncode == 0, own.stdout[-3000:] + own.stderr[-2000:]
    assert (
        "skipped" not in own.stdout
        and "connector_conformance::surface_complete" in own.stdout
    )


def assert_gates(python: Path, connector: Path, base: Path) -> None:
    """The generated repository passes the shared gates."""
    pytest.importorskip("pipelines_hooks")
    repo = committed_copy(connector, base)
    hooks = [sys.executable, "-m", "pipelines_hooks.cli"]
    for gate in (
        ["connector-name", "--root", str(repo), "--strict"],
        ["connector-surface-audit", "--root", str(repo), "--strict"],
    ):
        done = subprocess.run([*hooks, *gate], cwd=repo, capture_output=True, text=True)
        assert done.returncode == 0, gate[0] + done.stdout + done.stderr
    for module in ("standard", "effects"):
        assert_module_gate(module, python, repo)


def assert_module_gate(module: str, python: Path, repo: Path) -> None:
    """One gate of the connector standard; the served server is built by ``python``."""
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys; from pipelines_hooks.connector import {module}; sys.exit({module}.main([]))",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        env={**os.environ, "PIPELINES_CONNECTOR_PYTHON": str(python)},
    )
    assert done.returncode == 0, module + done.stdout + done.stderr


def load_template(path: Path, name: str):
    """One `.py.tmpl` template of the builder loaded as a module under `name`."""
    import importlib.machinery
    import importlib.util

    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module
