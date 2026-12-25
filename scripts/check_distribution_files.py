"""Fail when a built wheel or sdist holds a file that is neither tracked nor declared generated.

A build run from a working tree packs whatever sits there, including git-ignored bytecode left by a
test run. This check compares the distribution's files with the tracked files of one commit.

Usage: check_distribution_files.py <commit> <distribution>...
"""

from __future__ import annotations

import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

#: Files a build generates that no commit tracks, by name within the distribution root.
GENERATED = frozenset(
    {
        "PKG-INFO",
        "setup.cfg",
        "scion_sdk/content_pack.digest",
        "scion_sdk/content_pack.gz",
    }
)
#: Directories a build generates, by name of the directory that holds the metadata.
GENERATED_DIR_SUFFIXES = (".dist-info", ".egg-info")


def tracked_files(commit: str, repo: Path) -> set[str]:
    """Every path tracked at ``commit``."""
    out = subprocess.run(
        ["git", "-C", str(repo), "ls-tree", "-r", "--name-only", "-z", commit],
        check=True,
        capture_output=True,
    ).stdout.decode()
    return {name for name in out.split("\0") if name}


def _members(path: Path) -> list[str]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as wheel:
            return [n for n in wheel.namelist() if not n.endswith("/")]
    with tarfile.open(path) as sdist:
        # drop the "<name>-<version>/" root every sdist member sits under
        return [
            member.name.split("/", 1)[1]
            for member in sdist.getmembers()
            if member.isfile() and "/" in member.name
        ]


def _is_generated(name: str) -> bool:
    parts = name.split("/")
    if "__pycache__" in parts or name.endswith((".pyc", ".pyo")):
        return False
    return name in GENERATED or parts[0].endswith(GENERATED_DIR_SUFFIXES)


def untracked_members(distribution: Path, tracked: set[str]) -> list[str]:
    """Distribution files that no commit tracks and no rule declares generated."""
    root = "src/"  # a wheel and an sdist carry package files at their source paths
    return sorted(
        name
        for name in _members(distribution)
        if name not in tracked
        and root + name not in tracked
        and not _is_generated(name)
    )


def main(argv: list[str]) -> int:
    commit, distributions = argv[0], [Path(a) for a in argv[1:]]
    tracked = tracked_files(commit, Path.cwd())
    failed = False
    for distribution in distributions:
        extra = untracked_members(distribution, tracked)
        if extra:
            failed = True
            print(f"{distribution.name}: files that are not tracked at {commit}:")
            for name in extra:
                print(f"  {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
