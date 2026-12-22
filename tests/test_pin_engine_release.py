"""One script names the engine release in all four places."""

from __future__ import annotations

import importlib.util
import json
import shutil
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
    assert commands[-1][-1] == "--record"
    assert pins.reviewed_pin(root)["source_revision"] == "b" * 40

    monkeypatch.setattr(pins, "_run", lambda *command: "")
    with pytest.raises(pins.PinError, match="no tag"):
        pins.pin(version)
