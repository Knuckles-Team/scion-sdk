#!/usr/bin/env python3
"""Print what changed in the consequence table since the last release.

SCION-CONNECTOR-CONTROL-R974.2. The build of a release runs it. A row that no longer states
``money``, or that is gone, stops the release until a person confirms that one operation.
A confirmation is a line in ``confirmed_consequence_changes.txt``: the last release, the
operation, the person and the reason, separated by ``|``. It counts for the changes since
that release only. A release that had this check had a table, so a folder that is not
there has another name now, and the build stops.

Usage: ``python3 scripts/check_consequence_changes.py [--since TAG]``
"""

from __future__ import annotations

import argparse
import subprocess  # nosec B404
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER = "scion_sdk/mcp/consequences"
CONFIRMED = ROOT / "scripts" / "confirmed_consequence_changes.txt"


def _git(*arguments: str) -> str:
    done = subprocess.run(  # nosec B603 B607
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout


def _released(tag: str) -> Iterator[tuple[str, str]]:
    for path in _git("ls-tree", "--name-only", tag, f"{FOLDER}/").splitlines():
        if path.endswith(".json"):
            yield Path(path).name, _git("show", f"{tag}:{path}")


def _had_a_table(tag: str, names: Iterable[str]) -> bool:
    """Whether the release had the table, in whatever folder."""
    files = _git("ls-tree", "-r", "--name-only", tag).splitlines()
    wanted = {*names, Path(__file__).name}
    return any(Path(each).name in wanted for each in files)


def confirmed(lines: Iterable[str], since: str) -> set[str]:
    """The operations confirmed for the changes since ``since``.

    Raises:
        ValueError: a line without a release, an operation, a person and a reason.
    """
    found = set()
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 4 or not all(parts):
            raise ValueError(f"release | operation | person | reason: {line.strip()!r}")
        if parts[0] == since:
            found.add(parts[1])
    return found


def main(argv: list[str] | None = None) -> int:
    """Print the changes; 1 when an operation lost ``money`` without a confirmation."""
    sys.path.insert(0, str(ROOT))
    from scion_sdk.mcp.consequences import consequence_table, read_table, row_changes

    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--since", help="the release to compare with")
    since = parser.parse_args(argv).since
    since = since or _git("describe", "--tags", "--abbrev=0", "HEAD^").strip()
    released = list(_released(since))
    now = [path.name for path in (ROOT / FOLDER).glob("*.json")]
    if not now or (not released and _had_a_table(since, now)):
        print(
            f"CONSEQUENCE_TABLE_MOVED: no table in {FOLDER} of {since} or of this "
            "release, so nothing can be compared",
            file=sys.stderr,
        )
        return 1
    changes, lost = row_changes(read_table(released), consequence_table())
    print(f"consequence rows changed since {since}: {len(changes)}")
    print("\n".join(changes))
    allowed = confirmed(CONFIRMED.read_text(encoding="utf-8").splitlines(), since)
    open_changes = [name for name in lost if name not in allowed]
    for name in open_changes:
        print(f"CONSEQUENCE_REMOVED: {name}: no longer states money", file=sys.stderr)
    return 1 if open_changes else 0


if __name__ == "__main__":
    raise SystemExit(main())
