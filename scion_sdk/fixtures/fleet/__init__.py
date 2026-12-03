"""The bundled fixture fleet: one profile per city role (SCION-CONNECTOR-CONTROL-R932).

``fleet/<role>/`` holds ``descriptor.json`` and the ``fixtures/`` directory of the
fixture mode. Profiles are authored data shipped as package data.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

__all__ = ["FLEET_ROOT", "load_descriptor", "load_descriptors", "profile_roles"]

FLEET_ROOT = Path(__file__).parent


def profile_roles() -> tuple[str, ...]:
    """The role keys that have a profile, sorted."""
    return tuple(
        sorted(
            path.name
            for path in FLEET_ROOT.iterdir()
            if (path / "descriptor.json").is_file()
        )
    )


def load_descriptor(role: str) -> dict[str, Any]:
    """The descriptor of one role; an unknown role raises ``KeyError``."""
    path = FLEET_ROOT / role / "descriptor.json"
    if role not in profile_roles():
        raise KeyError(role)
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def load_descriptors() -> dict[str, dict[str, Any]]:
    """Every descriptor by role key."""
    return {role: load_descriptor(role) for role in profile_roles()}
