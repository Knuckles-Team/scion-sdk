"""Run a command that executes connector code in an environment of its own.

Importing a connector runs its code, and that code reads settings. The child process has
no variable of the caller but the search path for programs, a new and empty home, and no
agent socket or cluster configuration (SCION-CONNECTOR-BUILDER-R062.7).
"""

from __future__ import annotations

import os
import subprocess  # nosec B404
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

import scion_sdk

__all__ = ["is_own", "run_again"]

_PREFIX = "scion-connector-home-"
_ALLOWED = frozenset(
    {
        "HOME",
        "LANG",
        "LC_CTYPE",
        "PATH",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONPATH",
        "TMPDIR",
    }
)


def is_own(environment: Mapping[str, str]) -> bool:
    """Whether this process already has nothing of the caller."""
    home = Path(environment.get("HOME", "")).name
    return set(environment) <= _ALLOWED and home.startswith(_PREFIX)


def run_again(module: str, arguments: Sequence[str]) -> int:
    """Run ``python -m module`` with ``arguments`` in the new environment."""
    with tempfile.TemporaryDirectory(prefix=_PREFIX) as home:
        done = subprocess.run(  # nosec B603
            [sys.executable, "-m", module, *arguments],
            env={
                "HOME": home,
                "LANG": "C.UTF-8",
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPATH": str(Path(scion_sdk.__file__).parent.parent),
                "TMPDIR": home,
            },
            check=False,
        )
    return done.returncode
