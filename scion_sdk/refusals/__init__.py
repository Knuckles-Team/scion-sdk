"""The refusal registry (SCION-CONNECTOR-CONTROL-R025.10).

``registry.json`` holds every refusal code of the workspace and IDE work with its
owner, emitters, meaning and class. :func:`lookup` reads it once. The class is data
for callers to branch on; it is never an authorization decision.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

__all__ = ["CLASSES", "RefusalEntry", "load_registry", "lookup"]

CLASSES = frozenset(
    {"not_found", "denied", "conflict", "invalid", "limit", "state", "unavailable"}
)


@dataclass(frozen=True)
class RefusalEntry:
    code: str
    owner: str
    emitters: tuple[str, ...]
    meaning: str
    refusal_class: str


@cache
def load_registry() -> dict[str, Any]:
    """The packaged registry document."""
    text = (resources.files(__package__) / "registry.json").read_text("utf-8")
    document: dict[str, Any] = json.loads(text)
    return document


@cache
def _entries() -> dict[str, RefusalEntry]:
    return {
        row["code"]: RefusalEntry(
            row["code"],
            row["owner"],
            tuple(row["emitters"]),
            row["meaning"],
            row["class"],
        )
        for row in load_registry()["codes"]
    }


def lookup(code: object) -> RefusalEntry | None:
    """The entry of a registered code; ``None`` for any other code (``ERR_*`` included)."""
    return _entries().get(code) if isinstance(code, str) else None
