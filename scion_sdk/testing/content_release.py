"""Build the pack of a package's content the way its release does.

The function that a host uses for content without a pack builds it, once, at the release
(SCION-CONNECTOR-CONTROL-R650.1.8). It reads a clean copy of the package in a process of
its own, so bytecode, the place of the checkout, the home and the settings of the caller
do not get into the pack.
"""

from __future__ import annotations

import ast
import asyncio
import configparser
import os
import shutil
import sys
import tempfile
import tomllib
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from email.parser import Parser
from pathlib import Path
from typing import Any

from scion_sdk.artifacts.content_pack import (
    CONTENT_PACK_DIGEST_FILE,
    CONTENT_PACK_FILE,
    read_content_pack,
    source_digest,
)
from scion_sdk.artifacts.delivered_pack import (
    DeliveredPack,
    DeliveredPackError,
    pack_document,
    read_pack_document,
)
from scion_sdk.connector_identity import CONNECTOR_ENTRY_POINT_GROUP
from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.testing.conformance_run import run_apart
from scion_sdk.testing.no_backend import no_backend
from scion_sdk.testing.release_pack import (
    PackBuildError,
    made_with,
    require_current_addresses,
)
from scion_sdk.testing.test_values import bare_environment

__all__ = ["build_content_document", "read_wheel_content", "tree_content"]

_START = (
    "import json,sys; run=json.loads(sys.stdin.readline()); sys.path[:]=run['path'];"
    "from scion_sdk.testing.content_release import child; child(run)"
)
_NOT_CONTENT = shutil.ignore_patterns(
    "__pycache__", "*.pyc", "*.pyo", CONTENT_PACK_FILE, CONTENT_PACK_DIGEST_FILE
)


@dataclass(frozen=True)
class _Declared:
    """What a project says about itself."""

    distribution: str
    version: str
    #: Connector name to package; empty for a host, which is no served connector.
    connectors: Mapping[str, str]

    def content(self, folder: Path) -> ConnectorContent:
        """The content of this project, whose package lies in ``folder``."""
        plain = {self.distribution: self.distribution.replace("-", "_")}
        ((name, target),) = (self.connectors or plain).items()
        package = target.partition(":")[0].partition(".")[0]
        return ConnectorContent(name, folder / package, self.version, self.distribution)


def _version(tree: Path, settings: Mapping[str, Any]) -> str:
    """The version of a project; one in a module is read there and not imported."""
    project = settings["project"]
    if "version" in project:
        return str(project["version"])
    place = settings["tool"]["setuptools"]["dynamic"]["version"]["attr"]
    module, _, name = place.rpartition(".")
    source = (tree / f"{module.replace('.', '/')}.py").read_text("utf-8")
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and name in map(ast.unparse, node.targets):
            return str(ast.literal_eval(node.value))
    raise KeyError(name)


def tree_content(tree: Path) -> ConnectorContent:
    """The content of the project at ``tree``.

    Raises:
        PackBuildError: the tree is no project with one package of content.
    """
    try:
        settings = tomllib.loads((tree / "pyproject.toml").read_text("utf-8"))
        project = settings["project"]
        points = project.get("entry-points", {}).get(CONNECTOR_ENTRY_POINT_GROUP, {})
        declared = _Declared(project["name"], _version(tree, settings), points)
        content = declared.content(tree)
    except (OSError, ValueError, KeyError, AttributeError):
        raise PackBuildError(f"{tree} declares no package of content") from None
    if not content.package_root.is_dir():
        raise PackBuildError(f"{tree} holds no folder {content.package_root.name}")
    return content


def build_content_document(content: ConnectorContent) -> bytes:
    """The document of the pack of ``content``.

    Raises:
        PackBuildError: an entry is malformed, the seed cannot be built, or an address
            is retired.
    """
    with tempfile.TemporaryDirectory(
        prefix="content-pack-", ignore_cleanup_errors=True
    ) as folder:
        home, result = Path(folder), Path(folder) / "pack"
        copy = home / "source" / content.package_root.name
        shutil.copytree(content.package_root, copy, ignore=_NOT_CONTENT)
        order = {
            "content": [content.connector, str(copy), content.package_version],
            "distribution": content.distribution,
            "result": str(result),
        }
        ended, said = run_apart(_START, order, bare_environment(home), home)
        if not result.is_file():
            raise PackBuildError(f"{content.connector} gave no pack: {ended}\n{said}")
        document = result.read_bytes()
    require_current_addresses(read_pack_document(document).pack)
    return document


def child(run: dict[str, Any]) -> None:
    """The program of the child: no connection, and the package from the copy."""
    connector, root, version = run["content"]
    content = ConnectorContent(connector, Path(root), version, run["distribution"])
    sys.path.insert(0, str(content.package_root.parent))
    with no_backend():
        from scion_sdk.artifacts.pack import build_connector_content_pack

        pack = asyncio.run(build_connector_content_pack(content))
    delivered = DeliveredPack(
        pack, made_with=made_with(), sources=source_digest(content.package_root)
    )
    target = Path(run["result"])
    target.with_suffix(".part").write_bytes(pack_document(delivered))
    target.with_suffix(".part").replace(target)
    os._exit(0)


def _wheel_declares(archive: zipfile.ZipFile) -> _Declared:
    """What the metadata of a wheel says about it."""
    texts = {
        name.partition("/")[2]: archive.read(name).decode("utf-8")
        for name in archive.namelist()
        if ".dist-info/" in name and name.count("/") == 1
    }
    said = Parser().parsestr(texts["METADATA"])
    points = configparser.ConfigParser(delimiters=("=",), interpolation=None)
    points.optionxform = str  # type: ignore[assignment,method-assign]
    points.read_string(texts.get("entry_points.txt", ""))
    group = CONNECTOR_ENTRY_POINT_GROUP
    connectors = dict(points[group]) if points.has_section(group) else {}
    return _Declared(said["Name"], said["Version"], connectors)


def read_wheel_content(wheel: Path) -> CapturedConnectorPack:
    """The content pack of a built wheel, read as a start reads the installed package.

    Raises:
        DeliveredPackError: the wheel brings no pack, or one that does not fit.
        PackBuildError: the file is no wheel of one package.
    """
    try:
        with (
            tempfile.TemporaryDirectory(prefix="content-wheel-") as folder,
            zipfile.ZipFile(wheel) as archive,
        ):
            archive.extractall(folder)  # nosec B202 - the wheel that was just built
            return read_content_pack(_wheel_declares(archive).content(Path(folder)))
    except DeliveredPackError:
        raise
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        raise PackBuildError(f"{wheel.name} is no wheel of one package") from None
