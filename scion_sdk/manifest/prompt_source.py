"""Read one declared prompt blueprint file; shared by serving and packing."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

__all__ = [
    "BLUEPRINT_META_KEY",
    "BLUEPRINT_SCHEMA_VERSION",
    "MAX_BLUEPRINT_BYTES",
    "ContentError",
    "completed_blueprint",
    "composed_text",
    "prompt_document",
    "served_blueprint",
    "task_slug",
]

BLUEPRINT_SCHEMA_VERSION = "1.0"
#: ``_meta`` key under which a served prompt carries its own blueprint body.
BLUEPRINT_META_KEY = "scion/blueprint"
#: The largest blueprint a connector serves and a packer accepts.
MAX_BLUEPRINT_BYTES = 64 * 1024

_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")
_NOT_SLUG = re.compile(r"[^a-z0-9]+")
#: Connectors whose derived tasks were already logged.
_derived: set[str] = set()
_logger = logging.getLogger(__name__)


class ContentError(ValueError):
    """A connector content file is malformed or missing."""


def prompt_document(path: Path) -> dict[str, Any]:
    """The JSON object a prompt file declares."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContentError(f"prompt {path.name} is not readable JSON") from exc
    if not isinstance(document, dict):
        raise ContentError(f"prompt {path.name} has no instructions.core_directive")
    return document


def composed_text(path: Path, document: dict[str, Any]) -> str:
    """The prompt body, which lives only in ``instructions.core_directive``."""
    instructions = document.get("instructions")
    directive = (
        instructions.get("core_directive") if isinstance(instructions, dict) else None
    )
    if not isinstance(directive, str) or not directive.strip():
        raise ContentError(f"prompt {path.name} has no instructions.core_directive")
    return directive


def task_slug(name: str) -> str:
    """The slug form of a prompt name: what a ``task`` is derived as."""
    return _NOT_SLUG.sub("-", name.lower()).strip("-")


def _task_from(name: str, connector: str) -> str:
    """The slug of the prompt name, for a file whose ``task`` is not one.

    The engine takes only a slug. Said once for each connector, so that the
    change is visible and not repeated for every prompt.
    """
    if connector not in _derived:
        _derived.add(connector)
        _logger.warning(
            "%s: a prompt task is not a slug; it is derived from the prompt name",
            connector,
        )
    return task_slug(name)


def completed_blueprint(
    name: str,
    path: Path,
    *,
    connector: str,
    document: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The declared file with the envelope fields it leaves out, not yet validated.

    ``document`` is what the file says with exact names, when the file names a group.
    """
    document = dict(prompt_document(path) if document is None else document)
    composed_text(path, document)
    document.setdefault("schema_version", BLUEPRINT_SCHEMA_VERSION)
    task = document.get("task")
    if not (isinstance(task, str) and _SLUG.fullmatch(task)):
        document["task"] = _task_from(name, connector)
    document.setdefault("type", "prompt")
    document.setdefault("source", f"{connector}/prompts/{path.name}")
    return document


def served_blueprint(
    path: Path, *, connector: str, document: Mapping[str, Any] | None = None
) -> str:
    """The pack body of the package's own prompt file, or empty when too large.

    Carried in the listing so a packer with no access to the files reads it over
    the same connection; the caller names no path.
    """
    document = completed_blueprint(
        path.stem, path, connector=connector, document=document
    )
    body = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return body if len(body) <= MAX_BLUEPRINT_BYTES else ""
