"""The finished pack of a package's content, as its release built it.

A package of skills, prompts and ontologies brings its pack in the wheel, beside a file
with the digest of the pack. A start reads both and builds nothing
(SCION-CONNECTOR-CONTROL-R650.1.8). It never builds instead: a pack that is missing or
does not fit is refused by name.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from typing import TYPE_CHECKING

from scion_sdk.artifacts.delivered_pack import (
    MAX_FILE_BYTES,
    DeliveredPack,
    DeliveredPackError,
    document_pin,
    read_pack_document,
    read_pack_file,
)
from scion_sdk.ports.sink import CapturedConnectorPack

if TYPE_CHECKING:
    from scion_sdk.mcp.content import ConnectorContent

__all__ = [
    "CONTENT_PACK_DIGEST_FILE",
    "CONTENT_PACK_FILE",
    "content_files",
    "read_content_pack",
    "source_digest",
]

#: The files in the package folder: the pack, and the digest of its document.
CONTENT_PACK_FILE = "content_pack.gz"
CONTENT_PACK_DIGEST_FILE = "content_pack.digest"
#: What the content of a package consists of.
_FOLDERS = ("ontology", "prompts", "seed", "skills")
_MODULES = ("connector_contracts.py",)


def content_files(root: Path) -> Iterator[Path]:
    """The content files of the package at ``root``, in a fixed order; no bytecode."""
    for name in _MODULES:
        if (root / name).is_file():
            yield root / name
    for name in _FOLDERS:
        for folder, inside, files in os.walk(root / name):
            inside[:] = sorted(each for each in inside if each != "__pycache__")
            for file in sorted(files):
                if not file.endswith((".pyc", ".pyo")):
                    yield Path(folder, file)


def source_digest(root: Path) -> str:
    """The digest of the content files: their places and their bytes."""
    whole = hashlib.sha256()
    for path in content_files(root):
        place = path.relative_to(root).as_posix()
        body = hashlib.sha256(path.read_bytes()).hexdigest()
        whole.update(f"{place}\0{body}\n".encode())
    return whole.hexdigest()


def _refused(code: str, content: ConnectorContent, why: str) -> DeliveredPackError:
    return DeliveredPackError(
        code,
        f"{content.connector}: {why}. A release brings the pack in its wheel; in a "
        "source checkout build it with `connector-release-pack TREE --content`",
    )


def _checked_document(content: ConnectorContent) -> bytes:
    """The bytes of the pack, which agree with the digest beside it."""
    file = content.package_root / CONTENT_PACK_FILE
    beside = content.package_root / CONTENT_PACK_DIGEST_FILE
    if not (file.is_file() and beside.is_file()):
        raise _refused("PACK_MISSING", content, "the package holds no finished pack")
    if file.stat().st_size > MAX_FILE_BYTES:
        raise _refused("PACK_TOO_LARGE", content, "the file is over the bound")
    document = read_pack_file(file.read_bytes())
    if document_pin(document) != beside.read_text("utf-8").strip():
        raise _refused(
            "PACK_DIGEST_MISMATCH", content, "the pack does not have its digest"
        )
    return document


def _is_installed(content: ConnectorContent) -> bool:
    """Whether an installer put the package there from a wheel that held the pack.

    Its files and its pack come from one build then, which compared them. An editable
    installation and a checkout on the import path are somewhere else than their record
    says, or have none.
    """
    try:
        found = distribution(content.distribution or content.connector)
    except (PackageNotFoundError, ValueError):
        return False
    place = f"{content.package_root.name}/{CONTENT_PACK_FILE}"
    if f"\n{place}," not in "\n" + (found.read_text("RECORD") or ""):
        return False
    return Path(str(found.locate_file(place))).resolve() == (
        content.package_root.resolve() / CONTENT_PACK_FILE
    )


def _require_own(content: ConnectorContent, delivered: DeliveredPack) -> None:
    """The pack is of this package, in this version, made from these files.

    The files of an installed wheel are not read: thousands of them take seconds on a
    disk that has not read them yet, and the release compared them.
    """
    pack, version = delivered.pack, content.package_version
    if pack.connector != content.connector:
        raise _refused(
            "PACK_OWNER_MISMATCH", content, f"the pack is of {pack.connector!r}"
        )
    if pack.server_package_version != version:
        raise _refused(
            "PACK_VERSION_MISMATCH",
            content,
            f"the pack is of version {pack.server_package_version}, "
            f"the package of {version}",
        )
    if _is_installed(content):
        return
    if delivered.sources != source_digest(content.package_root):
        raise _refused(
            "PACK_STALE", content, "the content files are not those of the pack"
        )


def read_content_pack(content: ConnectorContent) -> CapturedConnectorPack:
    """The finished pack of ``content``, checked and not built.

    The versions that the document names say where it comes from. They decide nothing: a
    newer SDK or engine reads the pack as long as it knows the format.

    Raises:
        DeliveredPackError: ``PACK_MISSING``, ``PACK_DIGEST_MISMATCH``,
            ``PACK_OWNER_MISMATCH``, ``PACK_VERSION_MISMATCH``, ``PACK_STALE``,
            ``PACK_FORMAT_UNKNOWN``, ``PACK_INVALID`` or ``PACK_TOO_LARGE``.
    """
    delivered = read_pack_document(_checked_document(content))
    _require_own(content, delivered)
    return delivered.pack
