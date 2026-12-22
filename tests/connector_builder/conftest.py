"""The generated repositories lock against the SDK of this tree.

A new version pins itself in what it generates, before any index serves it. The
wheel of this tree is one more place where uv looks; the package index stays in use.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def _wheel_of_this_tree() -> Iterator[None]:
    """Give uv the wheel of this tree, beside the places the caller names."""
    uv = shutil.which("uv")
    if uv is None:
        yield
        return
    # The lock names this folder, and a generated file may hold no user name.
    shared = next((path for path in ("/tmp", "/var/tmp") if Path(path).is_dir()), None)
    with tempfile.TemporaryDirectory(prefix="sdk-wheel-", dir=shared) as wheels:
        subprocess.run(
            [uv, "build", "--quiet", "--wheel", "--out-dir", wheels, str(ROOT)],
            check=True,
        )
        places = [wheels, os.environ.get("UV_FIND_LINKS", "")]
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv("UV_FIND_LINKS", ",".join(filter(None, places)))
            yield
