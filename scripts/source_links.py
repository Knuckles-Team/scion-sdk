"""Name the source commit in the release metadata, and refuse a distribution that does not.

Arbora records a release from its wheel alone: the metadata must hold one ``Source`` and one
``Commit`` link, or the record is refused and nothing that serves the release is admitted.

Usage:
  source_links.py stamp <tree> <commit>            write the links into <tree>/pyproject.toml
  source_links.py check <commit> <distribution>... fail unless each distribution names <commit>
"""

from __future__ import annotations

import re
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

LABELS = ("Commit", "Source", "Tag")
_TABLE = "[project.urls]\n"
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_LINK = re.compile(r"^Project-URL:[ \t]*([^,]+),[ \t]*(\S+)[ \t]*$", re.MULTILINE)


def expected_links(project: dict, commit: str) -> dict[str, str]:
    """The three links of ``project`` (the parsed ``[project]`` table) built from ``commit``."""
    if not _COMMIT.fullmatch(commit):
        raise SystemExit(f"not a full commit digest: {commit!r}")
    source = project["urls"]["Homepage"]
    return {
        "Commit": f"{source}/commit/{commit}",
        "Source": source,
        "Tag": f"{source}/releases/tag/v{project['version']}",
    }


def stamp(tree: Path, commit: str) -> None:
    """Write the links into the build tree; the committed file must not hold them already."""
    path = tree / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    project = tomllib.loads(text)["project"]
    held = [label for label in LABELS if label in project["urls"]]
    if held or text.count(_TABLE) != 1:
        raise SystemExit(
            f"cannot stamp {path}: {held or 'no single [project.urls] table'}"
        )
    lines = "".join(
        f'{k} = "{v}"\n' for k, v in expected_links(project, commit).items()
    )
    path.write_text(text.replace(_TABLE, _TABLE + lines), encoding="utf-8")


def _metadata(distribution: Path) -> str:
    """The one core-metadata file of a wheel or a source distribution."""
    if distribution.suffix == ".whl":
        with zipfile.ZipFile(distribution) as wheel:
            names = [n for n in wheel.namelist() if n.endswith(".dist-info/METADATA")]
            return wheel.read(names[0]).decode("utf-8") if len(names) == 1 else ""
    with tarfile.open(distribution) as sdist:
        names = [n for n in sdist.getnames() if re.fullmatch(r"[^/]+/PKG-INFO", n)]
        member = sdist.extractfile(names[0]) if len(names) == 1 else None
        return member.read().decode("utf-8") if member else ""


def problems(distribution: Path, commit: str) -> list[str]:
    """Why Arbora could not record ``distribution`` as built from ``commit``."""
    links: dict[str, list[str]] = {}
    for label, url in _LINK.findall(_metadata(distribution).partition("\n\n")[0]):
        links.setdefault(label.strip(), []).append(url)
    found = [
        f"{label}: expected one link, found {len(links.get(label, []))}"
        for label in LABELS
        if len(links.get(label, [])) != 1
    ]
    if found:
        return found
    source, named = links["Source"][0], links["Commit"][0]
    if named != f"{source}/commit/{commit}":
        found.append(f"Commit: {named} is not {source}/commit/{commit}")
    return found


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] == "stamp":
        stamp(Path(argv[1]), argv[2])
        return 0
    if len(argv) < 3 or argv[0] != "check":
        raise SystemExit(__doc__)
    failed = False
    for distribution in map(Path, argv[2:]):
        for problem in problems(distribution, argv[1]):
            failed = True
            print(f"{distribution.name}: {problem}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
