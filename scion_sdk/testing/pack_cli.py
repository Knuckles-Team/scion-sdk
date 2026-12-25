"""The ``connector-release-pack`` console script.

``connector-release-pack TREE`` runs in the connector's own locked environment before
the wheel is built. It builds the pack and writes it into the package folder of the tree,
where the wheel takes it from; the file is never committed. ``--check`` builds the pack
again and compares it with the file: run it on a second Python version. The digests are
printed as one JSON document (SCION-CONNECTOR-CONTROL-R650.1.6).

``connector-release-pack TREE --content`` builds the pack of a package's skills, prompts
and ontologies alone, with its digest beside it. That is the pack that a host reads at its
start; in a source checkout run it after each change of the content. With a wheel in place
of the tree it reads the content pack of the wheel as a start does
(SCION-CONNECTOR-CONTROL-R650.1.8).

Exit ``0``: written, or equal. ``2``: refused, with the reason.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import tomllib
from collections.abc import Sequence
from pathlib import Path

from scion_sdk.artifacts.content_pack import (
    CONTENT_PACK_DIGEST_FILE,
    CONTENT_PACK_FILE,
)
from scion_sdk.artifacts.delivered_pack import (
    CONTENT_PIN,
    PACK_FILE,
    DeliveredPack,
    DeliveredPackError,
    content_digest,
    document_pin,
    pack_file,
    read_pack_document,
    read_pack_file,
)
from scion_sdk.connector_identity import ConnectorIdentityError
from scion_sdk.testing.release_pack import PackBuildError, build_release_pack

__all__ = ["main"]

_logger = logging.getLogger(__name__)


class _Refused(Exception):
    pass


_REFUSALS = (
    _Refused,
    PackBuildError,
    DeliveredPackError,
    ConnectorIdentityError,
    OSError,
)


def _package(tree: Path) -> str:
    """The package that the tree declares as its connector."""
    try:
        project = tomllib.loads((tree / "pyproject.toml").read_text("utf-8"))
        points = project["project"]["entry-points"]["scion_sdk.connector"]
        (point,) = points.values()
    except (OSError, ValueError, KeyError):
        raise _Refused(f"{tree} declares no connector") from None
    return str(point).partition(":")[0].partition(".")[0]


def _content_folder(tree: Path, package: str) -> Path:
    """Where the content of the package lies in the tree, as the server reads it."""
    from scion_sdk.connector import resolve_connector
    from scion_sdk.testing.conformance_run import package_folder

    installed = package_folder(package)
    inside = resolve_connector(package).dirs.content.relative_to(installed)
    folder = tree / package / inside
    if not folder.is_dir():
        raise _Refused(f"{tree} holds no folder {package}/{inside}")
    return folder


def _ship(tree: Path, file: Path) -> None:
    """Name the file for the wheel; the tree of a release is not committed."""
    manifest, line = tree / "MANIFEST.in", f"include {file.relative_to(tree)}\n"
    stands = manifest.read_text("utf-8") if manifest.is_file() else ""
    if line not in stands:
        gap = "\n" if stands and not stands.endswith("\n") else ""
        manifest.write_text(stands + gap + line, "utf-8")


def _first_difference(built: DeliveredPack, stands: DeliveredPack) -> str:
    if built.conditions != stands.conditions:
        return "the settings that tools need"
    if built.made_with != stands.made_with:
        return f"made with {dict(built.made_with)}, not {dict(stands.made_with)}"
    ours, theirs = (
        {
            e.uri: e.model_dump(exclude={"body": {"offset"}})
            for e in d.pack.archive.entries
        }
        for d in (built, stands)
    )
    uris = sorted(
        u for u in ours.keys() | theirs.keys() if ours.get(u) != theirs.get(u)
    )
    return ", ".join(uris[:10]) or "the order or the server entry"


def _compare(document: bytes, file: Path) -> None:
    if not file.is_file():
        raise _Refused(f"{file} is missing; build it first")
    stands = read_pack_file(file.read_bytes())
    if stands != document:
        found = _first_difference(
            read_pack_document(document), read_pack_document(stands)
        )
        raise _Refused(
            f"PACK_NOT_REPRODUCIBLE: another build gives another pack: {found}"
        )


def _served(tree: Path) -> tuple[Path, bytes]:
    """Where the pack of the tree's connector goes, and the pack."""
    package = _package(tree)
    file = _content_folder(tree, package) / PACK_FILE
    return file, build_release_pack(package)


def _content(tree: Path) -> tuple[Path, bytes]:
    """Where the pack of the tree's content goes, and the pack."""
    from scion_sdk.testing.content_release import build_content_document, tree_content

    content = tree_content(tree)
    return content.package_root / CONTENT_PACK_FILE, build_content_document(content)


def _run(tree: Path, *, check: bool, content: bool) -> dict[str, object]:
    file, document = (_content if content else _served)(tree)
    if check:
        _compare(document, file)
    else:
        file.write_bytes(pack_file(document))
    if content and not check:
        # The project names the files for its wheel, and the check of the wheel says so.
        beside = file.with_name(CONTENT_PACK_DIGEST_FILE)
        beside.write_text(document_pin(document) + "\n", "utf-8")
    elif not check:
        _ship(tree, file)
    delivered = read_pack_document(document)
    return {
        "file": str(file.relative_to(tree)),
        "bytes": len(document),
        "compressed": file.stat().st_size,
        "entries": len(delivered.pack.archive.entries),
        "conditions": {t: list(s) for t, s in delivered.conditions.items()},
        "made_with": dict(delivered.made_with),
        "digests": [
            document_pin(document),
            CONTENT_PIN + content_digest(delivered.pack),
        ],
    }


def _read_wheel(wheel: Path) -> dict[str, object]:
    from scion_sdk.testing.content_release import read_wheel_content

    pack = read_wheel_content(wheel)
    return {
        "file": wheel.name,
        "entries": len(pack.archive.entries),
        "digests": [CONTENT_PIN + content_digest(pack)],
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Run ``connector-release-pack``; returns the process exit code."""
    logging.basicConfig(stream=sys.stderr, format="%(message)s", level=logging.INFO)
    parser = argparse.ArgumentParser(prog="connector-release-pack")
    parser.add_argument("tree", type=Path, help="the project, or a wheel of content")
    parser.add_argument("--check", action="store_true", help="build again and compare")
    parser.add_argument(
        "--content", action="store_true", help="the content alone, without a server"
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    try:
        place = args.tree.resolve()
        if place.suffix == ".whl":
            report = _read_wheel(place)
        else:
            report = _run(place, check=args.check, content=args.content)
    except _REFUSALS as error:
        _logger.error("connector-release-pack: %s", error)
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0
