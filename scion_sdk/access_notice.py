"""What a source says about access it was not told, and what it closed.

A source without a configured access list sends no ``_governance`` member, as
before, so the engine stores its records without an owner and only the engine's
system identity reads them directly. The connector status and one warning say so
(SCION-CONNECTOR-CONTROL-R014.13).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from scion_sdk.config import setting

if TYPE_CHECKING:
    from scion_sdk.contracts import ExternalAccess

__all__ = [
    "ACCESS_NOT_APPLIED",
    "ACCESS_NOT_CONFIGURED",
    "access_status",
    "configured_access",
    "note_restricted_without_list",
    "note_unconfigured_access",
]

ACCESS_NOT_CONFIGURED = (
    "access not configured: only the engine's system identity reads these "
    "records directly; an application that reads with it may show them to its users."
)

ACCESS_NOT_APPLIED = (
    "access configured but not applied: this source has no path to the engine yet"
)

_logger = logging.getLogger(__name__)
_UNCONFIGURED: set[str] = set()
_RESTRICTED: list[str] = []
_UNAPPLIED: set[str] = set()


def note_unconfigured_access(name: str) -> None:
    """Warn once that the setting ``name`` names no access list, and remember it."""
    # A connector-wide reader list applies to what no other setting names.
    if setting("CONNECTOR_READERS"):
        return
    if name not in _UNCONFIGURED:
        _UNCONFIGURED.add(name)
        _logger.warning("%s (setting: %s)", ACCESS_NOT_CONFIGURED, name)


def note_restricted_without_list(source: str) -> None:
    """Count a record its source calls restricted and names no readers for."""
    _RESTRICTED.append(source)


def configured_access(
    value: object, *, source: str, applied: bool = True
) -> ExternalAccess | None:
    """The access list of a source from its ``access`` setting.

    ``None`` is not configured and stays ``None``. A configured list that names
    nobody and is not public is quarantined. ``applied=False`` is for a source
    whose records have no path that carries the list to the engine: a configured
    list is then reported as not applied.
    """
    if value is None:
        note_unconfigured_access(f"{source}.access")
        return None
    # The contracts load the engine client's types; a server start must not.
    from scion_sdk.contracts import ExternalAccess

    access = ExternalAccess.model_validate(value)
    name = f"{source}.access"
    if not applied and name not in _UNAPPLIED:
        _UNAPPLIED.add(name)
        _logger.warning("%s (setting: %s)", ACCESS_NOT_APPLIED, name)
    named = access.user_emails or access.group_ids or access.read_roles
    if not (access.is_public or named or access.markings):
        return ExternalAccess.quarantined()
    return access


def access_status() -> dict[str, str]:
    """The access facts a connector status shows; empty when there are none."""
    status: dict[str, str] = {}
    if _UNCONFIGURED:
        settings = ", ".join(sorted(_UNCONFIGURED))
        status["access_not_configured"] = (
            f"{ACCESS_NOT_CONFIGURED} (setting: {settings})"
        )
    if _UNAPPLIED:
        settings = ", ".join(sorted(_UNAPPLIED))
        status["access_not_applied"] = f"{ACCESS_NOT_APPLIED} (setting: {settings})"
    if _RESTRICTED:
        status["access_quarantined_records"] = str(len(_RESTRICTED))
    return status
