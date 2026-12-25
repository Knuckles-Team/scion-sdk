"""Read a published API description from a file, or from a folder that belongs together.

A description is data. It is read from the disk only: nothing is fetched, and a
reference that leaves the folder of the description refuses. A description that is
split over several files becomes one document, so that one digest pins all of it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from .api_surface import SurfaceError

__all__ = ["read_description"]

#: The most a description may hold, over all of its files.
_LIMIT = 16 * 1024 * 1024
#: Where the parts of other files are kept in the one document.
_PARTS = "x-parts"


class _Folder:
    """The files of one description, each read once and never outside the folder."""

    def __init__(self, main: Path) -> None:
        self.main = main.resolve()
        self.root = self.main.parent
        self.left = _LIMIT
        self.parts: dict[str, Any] = {}

    def read(self, path: Path) -> Any:
        try:
            data = path.read_bytes()
        except OSError as error:
            raise SurfaceError(
                "SURFACE_UNREADABLE", f"{path.name}: {error.strerror}"
            ) from None
        self.left -= len(data)
        if self.left < 0:
            raise SurfaceError(
                "SURFACE_UNREADABLE", f"{path.name}: larger than {_LIMIT} bytes"
            )
        return _parsed(data, path.name)

    def link(self, reference: str, base: Path) -> str:
        """The reference to a file beside the description, as one inside the document."""
        name, _, fragment = reference.partition("#")
        if re.match(r"[a-z][a-z0-9+.-]*:", name, re.IGNORECASE):
            raise SurfaceError(
                "SURFACE_EXTERNAL_REF", f"{reference}: nothing is fetched"
            )
        target = (base.parent / name).resolve()
        if not target.is_relative_to(self.root):
            raise SurfaceError(
                "SURFACE_EXTERNAL_REF", f"{reference}: outside the folder"
            )
        if target == self.main:
            return f"#{fragment}"
        key = target.relative_to(self.root).as_posix()
        if key not in self.parts:
            self.parts[key] = None  # a file that refers back to itself ends here
            self.parts[key] = self.inline(self.read(target), target)
        pointer = key.replace("~", "~0").replace("/", "~1")
        return f"#/{_PARTS}/{pointer}{fragment}"

    def inline(self, node: Any, base: Path) -> Any:
        if isinstance(node, list):
            return [self.inline(item, base) for item in node]
        if not isinstance(node, dict):
            return node
        return {
            key: self._reference(value, base)
            if key == "$ref" and isinstance(value, str)
            else self.inline(value, base)
            for key, value in node.items()
        }

    def _reference(self, reference: str, base: Path) -> str:
        if not reference.startswith("#"):
            return self.link(reference, base)
        return (
            reference if base == self.main else self.link(base.name + reference, base)
        )


def _parsed(data: bytes, name: str) -> Any:
    """JSON first: a tab is legal there and is an error in YAML."""
    try:
        return json.loads(data)
    except ValueError:
        pass
    try:
        return yaml.safe_load(data)
    except (yaml.YAMLError, UnicodeError) as error:
        raise SurfaceError("SURFACE_UNREADABLE", f"{name}: {error}") from None


def read_description(source: Path) -> tuple[dict[str, Any] | list[Any], bool]:
    """The description at ``source``, and whether other files were joined into it."""
    folder = _Folder(source)
    document = folder.read(folder.main)
    if not isinstance(document, dict | list):
        raise SurfaceError(
            "SURFACE_UNREADABLE",
            f"{source.name}: expected an OpenAPI document or an operation list",
        )
    joined = folder.inline(document, folder.main)
    if folder.parts:
        joined[_PARTS] = folder.parts
    return joined, bool(folder.parts)
