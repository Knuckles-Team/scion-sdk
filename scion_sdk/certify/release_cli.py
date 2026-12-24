"""The ``connector-release-digest`` console script.

A wheel whose ontology holds a statement that the engine refuses, or that a server
would have to leave out, is refused (SCION-CONNECTOR-CONTROL-R993).

``connector-release-digest WHEEL [--sdist FILE]`` prints one JSON document for a
built connector wheel: the distribution, the version, the sha256 of the wheel
file, the sha256 of the sdist when given, the content digest the runner
verifies (SCION-CONNECTOR-CONTROL-R650.1.2) and ``artifact_digests``, the strings
a release record carries. No key and no secret take part.

Exit ``0``: printed. ``2``: refused, with the reason.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path

from scion_sdk.artifacts.delivered_pack import DeliveredPackError, wheel_pack_pins
from scion_sdk.links.stated_edges import stated_edge_faults
from scion_sdk.manifest.release_digest import ReleaseDigestError, wheel_release_evidence
from scion_sdk.ontology.served_ontology import ontology_faults, served_ontologies

__all__ = ["main"]

_logger = logging.getLogger(__name__)


def _file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wheel_faults(wheel: Path) -> list[str]:
    """The faults of the ``ontology/`` files a built wheel ships, package by package.

    The link edges that the source of the package states are judged against them.
    """
    packages: dict[str, dict[str, str]] = {}
    sources: dict[str, str] = {}
    faults: list[str] = []
    with zipfile.ZipFile(wheel) as archive:
        for name in sorted(archive.namelist()):
            package, inside, path = name.partition("/ontology/")
            ontology = inside and re.fullmatch(r"(?:shapes/)?[^/]+\.ttl", path)
            if not ontology and not name.endswith(".py"):
                continue
            try:
                text = archive.read(name).decode("utf-8")
            except UnicodeDecodeError:
                faults.append(f"NOT_UTF8: {name}")
                continue
            if ontology:
                packages.setdefault(package, {})[path] = text
            else:
                sources[name] = text
    for package, files in packages.items():
        found = ontology_faults(files)
        faults += found
        if not any(fault.startswith("NOT_TURTLE") for fault in found):
            own = {n: t for n, t in sources.items() if n.startswith(f"{package}/")}
            served = served_ontologies(package, files)
            texts = [t for n, t in served.items() if not n.startswith("shapes/")]
            faults += stated_edge_faults(package, own, texts)
    return faults


def main(argv: Sequence[str] | None = None) -> int:
    """Run ``connector-release-digest``; returns the process exit code."""
    logging.basicConfig(stream=sys.stderr, format="%(message)s", level=logging.INFO)
    parser = argparse.ArgumentParser(prog="connector-release-digest")
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--sdist", type=Path)
    args = parser.parse_args(sys.argv[1:] if argv is None else list(argv))
    try:
        evidence = wheel_release_evidence(args.wheel)
        wheel_sha256 = _file_digest(args.wheel)
        sdist_sha256 = _file_digest(args.sdist) if args.sdist else None
        findings = _wheel_faults(args.wheel)
        pack_pins = wheel_pack_pins(args.wheel)
    except (ReleaseDigestError, DeliveredPackError, OSError) as error:
        _logger.error("connector-release-digest: %s", error)
        return 2
    if findings:
        _logger.error("connector-release-digest: %s", "; ".join(findings))
        return 2
    digests = [f"sha256:{wheel_sha256}", evidence.pin, *pack_pins]
    if sdist_sha256 is not None:
        digests.append(f"sha256:{sdist_sha256}")
    print(
        json.dumps(
            {
                "distribution": evidence.distribution,
                "version": evidence.version,
                "wheel_sha256": wheel_sha256,
                "sdist_sha256": sdist_sha256,
                "content_sha256": evidence.content_sha256,
                "artifact_digests": sorted(digests),
            },
            sort_keys=True,
        )
    )
    return 0
