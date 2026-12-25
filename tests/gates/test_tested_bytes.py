"""SCION-QUALITY-RELEASE-R010: a release publishes only the bytes that were tested."""

from __future__ import annotations

import hashlib
import importlib
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
tested_bytes = importlib.import_module("tested_bytes")

pytestmark = pytest.mark.spec("SCION-QUALITY-RELEASE-R010")
NAMES = ("p-1.0-py3-none-any.whl", "p-1.0.tar.gz")


def _built(folder: Path) -> list[Path]:
    paths = [folder / name for name in NAMES]
    for path in paths:
        path.write_bytes(path.name.encode())
    return paths


def _sums(paths: list[Path]) -> str:
    rows = [(hashlib.sha256(p.read_bytes()).hexdigest(), p.name) for p in paths]
    return "".join(f"{digest}  {name}\n" for digest, name in rows)


def test_only_the_tested_wheel_and_sdist_pass(tmp_path: Path) -> None:
    built = _built(tmp_path)
    tested = tmp_path / "package.sha256"
    tested.write_text(_sums(built))
    arguments = [str(tested), *map(str, built)]
    assert tested_bytes.main(arguments) == 0
    # One of the two is missing, or an untested one comes along.
    assert tested_bytes.main(arguments[:2]) == 1
    stray = tmp_path / "q-1.0-py3-none-any.whl"
    stray.write_bytes(b"q")
    assert tested_bytes.main([*arguments, str(stray)]) == 1
    built[0].write_bytes(b"another build")
    refused = tested_bytes.problem(tested.read_text(), built)
    assert refused == f"TESTED_BYTES_MISMATCH: not the tested bytes: {NAMES[0]}"
    with pytest.raises(SystemExit):
        tested_bytes.main([str(tested)])


@pytest.mark.parametrize("text", ["", "Not Found\n", "abc  p-1.0.tar.gz\n"])
def test_a_file_that_names_no_digest_is_refused(tmp_path: Path, text: str) -> None:
    refused = tested_bytes.problem(text, _built(tmp_path))
    assert refused is not None and refused.startswith("TESTED_BYTES_INVALID")


def test_the_workflow_compares_before_it_publishes() -> None:
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    steps = yaml.safe_load(text)["jobs"]["publish-pypi"]["steps"]
    runs = [str(step.get("run", "")) for step in steps]
    compares = next(i for i, run in enumerate(runs) if "scripts/tested_bytes.py" in run)
    publishes = next(i for i, run in enumerate(runs) if "uv publish" in run)
    assert "package.sha256" in runs[compares] and compares < publishes
    script = (ROOT / "scripts/release_build.sh").read_text(encoding="utf-8")
    assert script.count("uv build") == script.count("--require-hashes")
    assert "package.sha256" in script
