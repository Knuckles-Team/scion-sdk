"""The settings by which an operator turned certificate checks off.

A connector status names them, so that nobody has to guess whether a running
connector checks certificates (SCION-CONNECTOR-CONTROL-R780.15).
"""

from __future__ import annotations

__all__ = ["note_unverified", "unverified_settings"]

_SETTINGS: set[str] = set()


def note_unverified(setting: str) -> None:
    """Record that ``setting`` turned certificate checks off in this process."""
    _SETTINGS.add(setting)


def unverified_settings() -> list[str]:
    """The recorded settings, sorted."""
    return sorted(_SETTINGS)
