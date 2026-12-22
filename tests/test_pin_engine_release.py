"""One script names the engine release in all four places."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location(
    "pin_engine_release", ROOT / "scripts" / "pin_engine_release.py"
)
assert _SPEC is not None and _SPEC.loader is not None
pins = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pins)

PLACES = (pins.MANIFEST, pins.REVIEWED, pins.LOCK, pins.GRAPH, pins.PROVENANCE)


def _copy(root: Path) -> Path:
    for place in PLACES:
        (root / place).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / place, root / place)
    return root


@pytest.mark.spec("SCION-QUALITY-RELEASE-R020")
def test_the_repository_names_one_engine_release_everywhere() -> None:
    assert pins.check(ROOT) == pins.locked_wheel(ROOT)[0]
    assert pins.main(["--check"]) == 0


@pytest.mark.spec("SCION-QUALITY-RELEASE-R020")
@pytest.mark.parametrize("place", [pins.MANIFEST, pins.REVIEWED, pins.GRAPH])
def test_a_place_that_names_another_release_fails(tmp_path: Path, place: str) -> None:
    root = _copy(tmp_path)
    version = pins.locked_wheel(root)[0]
    text = (root / place).read_text(encoding="utf-8")
    (root / place).write_text(text.replace(version, "0.0.1"), encoding="utf-8")
    with pytest.raises(pins.PinError, match=place):
        pins.check(root)


@pytest.mark.spec("SCION-QUALITY-RELEASE-R020")
def test_the_pin_is_written_from_the_lock(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    pins.write_pin(root, "f" * 40)
    manifest = json.loads((root / pins.MANIFEST).read_text(encoding="utf-8"))
    assert manifest == pins.reviewed_pin(root)
    assert manifest["source_revision"] == "f" * 40
    assert pins.check(root) == manifest["version"]


@pytest.mark.spec("SCION-QUALITY-RELEASE-R020")
def test_a_new_release_is_locked_pinned_and_its_import_graph_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _copy(tmp_path)
    version = pins.locked_wheel(root)[0]
    commands: list[tuple[str, ...]] = []

    def run(*command: str) -> str:
        commands.append(command)
        tag = f"refs/tags/v{version}"
        return f"{'a' * 40}\t{tag}\n{'b' * 40}\t{tag}^{{}}\n"

    monkeypatch.setattr(pins, "ROOT", root)
    monkeypatch.setattr(pins, "_run", run)
    pins.pin(version)
    assert [c[:2] for c in commands] == [
        ("uv", "lock"),
        ("git", "ls-remote"),
        ("uv", "sync"),
        ("uv", "run"),
    ]
    assert commands[0][-1] == f"medulla=={version}"
    assert commands[2] == ("uv", "sync", "--frozen", "--inexact")
    assert commands[-1][-1] == "--record"
    assert pins.reviewed_pin(root)["source_revision"] == "b" * 40

    monkeypatch.setattr(pins, "_run", lambda *command: "")
    with pytest.raises(pins.PinError, match="no tag"):
        pins.pin(version)


def _git(repository: Path, *arguments: str) -> str:
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    identity = ("-c", "user.name=test", "-c", "user.email=test@example.invalid")
    unsigned = ("-c", "tag.gpgSign=false", "-c", "commit.gpgSign=false")
    return subprocess.run(
        ("git", *identity, *unsigned, *arguments),
        cwd=repository,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.mark.spec("SCION-QUALITY-RELEASE-R020")
@pytest.mark.parametrize("annotated", [True, False])
def test_only_the_tag_of_the_version_names_the_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, annotated: bool
) -> None:
    _git(tmp_path, "init", "-q")

    def tag(name: str) -> str:
        _git(tmp_path, "commit", "-q", "--allow-empty", "-m", name)
        options = ("-a", "-m", name) if annotated else ()
        _git(tmp_path, "tag", *options, name)
        return _git(tmp_path, "rev-parse", "HEAD")

    tag("v3.3.6-rc.1")
    tag("v3.3.6rc1")
    released = tag("v3.3.6")
    tag("v3.3.60")
    monkeypatch.setattr(pins, "ROOT", tmp_path)

    assert pins.tagged_commit(str(tmp_path), "3.3.6") == released
    with pytest.raises(pins.PinError, match=r"no tag v3\.3\.7"):
        pins.tagged_commit(str(tmp_path), "3.3.7")
    with pytest.raises(pins.PinError, match=r"no tag v3\.3$"):
        pins.tagged_commit(str(tmp_path), "3.3")
