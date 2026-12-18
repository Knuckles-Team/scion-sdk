"""SCION-QUALITY-RELEASE-R008: the release build exports one commit and checks what it packs."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import check_distribution_files as check  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.test",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "pkg" / "__init__.py").write_text("x = 1\n")
    _git(repo, "add", "--", "pkg/__init__.py")
    _git(repo, "commit", "-q", "-m", "c")
    return repo


def _wheel(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as wheel:
        for name in names:
            wheel.writestr(name, "x")
    return path


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
def test_a_tracked_file_and_the_build_metadata_pass(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    tracked = check.tracked_files("HEAD", repo)
    wheel = _wheel(
        tmp_path / "p-1-py3-none-any.whl",
        ["pkg/__init__.py", "p-1.dist-info/METADATA", "p-1.dist-info/RECORD"],
    )
    assert check.untracked_members(wheel, tracked) == []


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
def test_bytecode_and_an_unknown_file_are_reported(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    tracked = check.tracked_files("HEAD", repo)
    wheel = _wheel(
        tmp_path / "p-1-py3-none-any.whl",
        [
            "pkg/__init__.py",
            "pkg/__pycache__/__init__.cpython-314-pytest-9.pyc",
            "pkg/stray.py",
            "p-1.dist-info/__pycache__/x.pyc",
        ],
    )
    assert check.untracked_members(wheel, tracked) == [
        "p-1.dist-info/__pycache__/x.pyc",
        "pkg/__pycache__/__init__.cpython-314-pytest-9.pyc",
        "pkg/stray.py",
    ]


@pytest.mark.spec("SCION-QUALITY-RELEASE-R008")
@pytest.mark.heavy
def test_a_stray_bytecode_file_in_the_working_tree_never_reaches_the_wheel(
    tmp_path: Path,
) -> None:
    """The failure that shipped one: a pytest-compiled .pyc sat in an ignored directory."""
    stray_dir = ROOT / "scion_sdk" / "skills" / "__pycache__"
    stray = stray_dir / "zz_release_build_probe.cpython-314.pyc"
    stray_dir.mkdir(exist_ok=True)
    stray.write_bytes(b"\0")
    try:
        out = tmp_path / "dist"
        subprocess.run(
            ["bash", str(ROOT / "scripts" / "release_build.sh"), "HEAD", str(out)],
            check=True,
            cwd=ROOT,
            capture_output=True,
        )
        (wheel,) = out.glob("*.whl")
        with zipfile.ZipFile(wheel) as built:
            assert not [n for n in built.namelist() if n.endswith(".pyc")]
    finally:
        stray.unlink(missing_ok=True)
