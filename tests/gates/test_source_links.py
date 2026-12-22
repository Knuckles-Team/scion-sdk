"""SCION-QUALITY-RELEASE-R009: a built distribution names the commit it was built from."""

from __future__ import annotations

import importlib
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

source_links = importlib.import_module("source_links")

SOURCE = "https://github.com/example/demo"
COMMIT = "a" * 40
LINKS = {
    "Commit": f"{SOURCE}/commit/{COMMIT}",
    "Source": SOURCE,
    "Tag": f"{SOURCE}/releases/tag/v1.2.3",
}
pytestmark = pytest.mark.spec("SCION-QUALITY-RELEASE-R009")


def _wheel(path: Path, links: list[tuple[str, str]], body: str = "") -> Path:
    lines = "".join(f"Project-URL: {label}, {url}\n" for label, url in links)
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr("demo-1.2.3.dist-info/METADATA", f"Name: demo\n{lines}\n{body}")
    return path


@pytest.mark.heavy
def test_a_built_wheel_and_sdist_name_the_commit(tmp_path: Path) -> None:
    tree, out = tmp_path / "tree", tmp_path / "out"
    (tree / "demo").mkdir(parents=True)
    (tree / "demo" / "__init__.py").write_text("")
    (tree / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools"]\nbuild-backend = "setuptools.build_meta"\n'
        '[project]\nname = "demo"\nversion = "1.2.3"\n\n'
        f'[project.urls]\nHomepage = "{SOURCE}"\n\n[tool.setuptools]\npackages = ["demo"]\n'
    )
    assert source_links.main(["stamp", str(tree), COMMIT]) == 0
    subprocess.run(["uv", "build", "-q", "--out-dir", str(out), str(tree)], check=True)
    built = sorted(str(p) for p in out.iterdir() if p.suffix in {".whl", ".gz"})
    assert len(built) == 2
    assert source_links.main(["check", COMMIT, *built]) == 0
    assert source_links.main(["check", "b" * 40, *built]) == 1
    # The tree already names a commit, so a second stamp refuses.
    with pytest.raises(SystemExit, match="cannot stamp"):
        source_links.main(["stamp", str(tree), COMMIT])


def test_a_missing_or_foreign_link_fails(tmp_path: Path) -> None:
    wheel = tmp_path / "demo-1.2.3-py3-none-any.whl"
    assert source_links.problems(_wheel(wheel, list(LINKS.items())), COMMIT) == []
    for label in LINKS:
        rest = [item for item in LINKS.items() if item[0] != label]
        assert source_links.problems(_wheel(wheel, rest), COMMIT) == [
            f"{label}: expected one link, found 0"
        ]
        # A link in the description is not metadata.
        text = f"Project-URL: {label}, {LINKS[label]}\n"
        assert source_links.problems(_wheel(wheel, rest, text), COMMIT)
        twice = [*LINKS.items(), (label, LINKS[label])]
        assert source_links.problems(_wheel(wheel, twice), COMMIT)
    foreign = {**LINKS, "Commit": f"https://github.com/other/demo/commit/{COMMIT}"}
    assert source_links.problems(_wheel(wheel, list(foreign.items())), COMMIT)


def test_both_builds_stamp_before_and_check_after() -> None:
    text = (ROOT / "scripts/release_build.sh").read_text(encoding="utf-8")
    stamp, check = text.index("source_links.py"), text.rindex("source_links.py")
    assert "stamp" in text[stamp : stamp + 30]
    assert text[check:].startswith("source_links.py check")
    assert stamp < text.index("uv build --wheel") < text.rindex("uv build --sdist")
    assert text.rindex("uv build --sdist") < check
    # The workflow builds only through that script, and uploads what it checked.
    workflow = (ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8")
    assert "uv build" not in workflow
    assert workflow.index("scripts/release_build.sh") < workflow.index(
        "upload-artifact"
    )
