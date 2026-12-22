#!/usr/bin/env python3
"""Move every place that names the engine release to one version, or check them.

Four places name the engine release: ``scripts/engine_release.json``, the
reviewed pin in ``scripts/medulla_wheel_provenance.py``, ``uv.lock`` and
the recorded import graph under ``tests/fixtures``.

    python scripts/pin_engine_release.py 3.4.0   # after the engine is published
    python scripts/pin_engine_release.py --check
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "scripts/engine_release.json"
REVIEWED = "scripts/medulla_wheel_provenance.py"
LOCK = "uv.lock"
GRAPH = "tests/fixtures/pinned_import_graph.txt"
PROVENANCE = "tests/fixtures/pinned_import_graph.provenance.json"
PLATFORM = "-manylinux_2_28_x86_64.whl"
_PIN = re.compile(r"^EXPECTED = \{.*?^\}\n", re.MULTILINE | re.DOTALL)


class PinError(RuntimeError):
    """A place names another engine release, or the release cannot be read."""


def locked_wheel(root: Path) -> tuple[str, str, str]:
    """The engine version in ``uv.lock`` and its pinned wheel's URL and digest."""
    packages = tomllib.loads((root / LOCK).read_text(encoding="utf-8"))["package"]
    engine = next(p for p in packages if p["name"] == "medulla")
    for wheel in engine.get("wheels", ()):
        if str(wheel.get("url", "")).endswith(PLATFORM):
            return engine["version"], wheel["url"], wheel["hash"].partition(":")[2]
    raise PinError(f"{LOCK} pins no {PLATFORM} wheel of the engine")


def reviewed_pin(root: Path) -> dict[str, str]:
    found = _PIN.search((root / REVIEWED).read_text(encoding="utf-8"))
    if found is None:
        raise PinError(f"{REVIEWED} has no EXPECTED pin")
    return ast.literal_eval(found.group(0).partition("=")[2].strip())


def check(root: Path = ROOT) -> str:
    """The one version all four places name, or a ``PinError`` naming the other."""
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    version, url, digest = locked_wheel(root)
    graph = (root / GRAPH).read_text(encoding="utf-8").split()
    recorded = json.loads((root / PROVENANCE).read_text(encoding="utf-8"))
    wrong = [
        place
        for place, agrees in (
            (
                MANIFEST,
                (manifest["version"], manifest["wheel_url"], manifest["wheel_sha256"])
                == (version, url, digest),
            ),
            (REVIEWED, reviewed_pin(root) == manifest),
            (GRAPH, f"medulla=={version}" in graph),
            (PROVENANCE, f"medulla=={version}" in recorded["installed_distributions"]),
        )
        if not agrees
    ]
    if wrong:
        raise PinError(f"{LOCK} pins {version}; these name another: {', '.join(wrong)}")
    return version


def write_pin(root: Path, revision: str) -> None:
    """Write the manifest and the reviewed pin from what ``uv.lock`` pins."""
    version, url, digest = locked_wheel(root)
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    manifest.update(
        version=version,
        source_revision=revision,
        release_tag=f"v{version}",
        wheel_filename=url.rsplit("/", 1)[-1],
        wheel_asset_id=f"pypi:medulla=={version}",
        wheel_url=url,
        wheel_sha256=digest,
    )
    text = json.dumps(manifest, indent=2) + "\n"
    (root / MANIFEST).write_text(text, encoding="utf-8")
    pin = "EXPECTED = " + json.dumps(manifest, indent=4)[:-2] + ",\n}\n"
    reviewed = (root / REVIEWED).read_text(encoding="utf-8")
    (root / REVIEWED).write_text(
        _PIN.sub(lambda _: pin, reviewed, count=1), encoding="utf-8"
    )


def _run(*command: str) -> str:
    return subprocess.run(
        command, cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout


def tagged_commit(remote: str, version: str) -> str:
    """The commit of the tag ``v<version>``, never of a tag that starts like it."""
    tag = f"refs/tags/v{version}"
    peeled = f"{tag}^{{}}"  # what an annotated tag points at
    listed = _run("git", "ls-remote", remote, tag, peeled)
    found = {
        name: commit
        for commit, name in (line.split("\t", 1) for line in listed.splitlines())
    }
    commit = found.get(peeled) or found.get(tag)
    if commit is None:
        raise PinError(f"the engine repository has no tag v{version}")
    return commit


def pin(version: str) -> None:
    """Lock ``version`` from the registry and bring the other places along."""
    _run("uv", "lock", "--upgrade-package", f"medulla=={version}")
    remote = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))["source_remote"]
    write_pin(ROOT, tagged_commit(remote, version))
    # not every extra: some build against system libraries, and the graph has none
    _run("uv", "sync", "--frozen", "--inexact")
    _run(
        "uv",
        "run",
        "--frozen",
        "--no-sync",
        "python",
        "scripts/check_import_graph_reproducibility.py",
        "--record",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("version", nargs="?", help="the published engine version")
    parser.add_argument("--check", action="store_true", help="only compare")
    args = parser.parse_args(argv)
    if bool(args.version) == args.check:
        parser.error("give a version, or --check")
    try:
        if args.version:
            pin(args.version)
        print(f"engine release {check()} is named in all four places")
    except PinError as error:
        print(f"pin_engine_release: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
