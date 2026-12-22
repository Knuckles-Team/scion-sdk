"""What a source says about access it was not told, and what it closed.

A source without a configured access list sends no ``_governance`` member, as
before, so the engine stores its records without an owner and only the engine's
system identity reads them directly. The connector status and one warning say so
(SCION-CONNECTOR-CONTROL-R014.13).
"""

from __future__ import annotations

import logging

from scion_sdk.contracts import ExternalAccess, default_external_access

__all__ = [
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

_logger = logging.getLogger(__name__)
_UNCONFIGURED: set[str] = set()
_RESTRICTED: list[str] = []


def note_unconfigured_access(source: str) -> None:
    """Warn once that ``source`` has no access list, and remember it."""
    setting = f"{source}.access"
    if setting not in _UNCONFIGURED:
        _UNCONFIGURED.add(setting)
        _logger.warning("%s (setting: %s)", ACCESS_NOT_CONFIGURED, setting)


def note_restricted_without_list(source: str) -> None:
    """Count a record its source calls restricted and names no readers for."""
    _RESTRICTED.append(source)


def configured_access(value: object, *, source: str) -> ExternalAccess:
    """The access list of a source from its ``access`` setting.

    ``None`` is not configured. A configured list that names nobody and is not
    public is quarantined.
    """
    if value is None:
        note_unconfigured_access(source)
        return default_external_access()
    access = ExternalAccess.model_validate(value)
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
    if _RESTRICTED:
        status["access_quarantined_records"] = str(len(_RESTRICTED))
    return status
