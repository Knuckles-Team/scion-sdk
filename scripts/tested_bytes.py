"""Publish only the bytes that were tested (SCION-QUALITY-RELEASE-R010).

The release of a tag is made with ``package.sha256``: the names and the SHA-256 of the wheel and of
the source distribution that were tested, as ``scripts/release_build.sh`` wrote them. The release
workflow builds both again from the tagged commit and compares them here before it publishes.

Usage: tested_bytes.py <package.sha256> <distribution>...

Exit ``0``: each distribution is a tested one, and none is missing. ``1``: refused, with
``TESTED_BYTES_INVALID`` or ``TESTED_BYTES_MISMATCH``.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

_LINE = re.compile(r"([0-9a-f]{64})[ ][ *]([A-Za-z0-9_.+-]+\.(?:whl|tar\.gz))")


def problem(tested: str, built: list[Path]) -> str | None:
    """Why the built files are not the tested ones; ``None`` when they are."""
    found = [_LINE.fullmatch(line) for line in tested.splitlines()]
    named = {match[2]: match[1] for match in found if match}
    if not named or len(named) != len(found):
        return "TESTED_BYTES_INVALID: the file does not name one sha256 for each distribution"
    made = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in built}
    if other := sorted(
        name for name in named | made if named.get(name) != made.get(name)
    ):
        return f"TESTED_BYTES_MISMATCH: not the tested bytes: {', '.join(other)}"
    return None


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        raise SystemExit(__doc__)
    refused = problem(
        Path(argv[0]).read_text(encoding="utf-8"), [Path(name) for name in argv[1:]]
    )
    print(f"::error::{refused}. Nothing published." if refused else "the tested bytes")
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
