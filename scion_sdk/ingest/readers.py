"""Who may read the records of a connector that names no readers itself.

``CONNECTOR_READERS`` is a comma separated list of entries as the engine holds
them (``idm:<role>``, a registered role, ``group:<id>``, ``usr:<id>``), passed on
unchanged, or ``everybody`` alone. It is applied where a record has no
``_governance`` of its own (SCION-CONNECTOR-CONTROL-R014.35).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from scion_sdk.access_notice import (
    note_restricted_without_list,
    note_unconfigured_access,
)
from scion_sdk.config import setting
from scion_sdk.contracts import CONNECTOR_UNCONFIGURED_MARKING
from scion_sdk.ingest.errors import IngestError

__all__ = ["READERS_SETTING", "configured_readers", "with_readers"]

READERS_SETTING = "CONNECTOR_READERS"
#: Everybody who signs in holds this role.
_EVERYBODY = "idm:person"
_MAX_ENTRIES = 256


def configured_readers() -> tuple[str, ...] | None:
    """The entries of ``CONNECTOR_READERS``; ``None`` when it is not set."""
    raw = setting("CONNECTOR_READERS")
    if raw is None:
        return None
    entries = tuple(part.strip() for part in str(raw).split(","))
    if not all(entries) or len(entries) > _MAX_ENTRIES:
        raise IngestError(f"{READERS_SETTING} holds a blank entry or more than 256")
    if "everybody" not in entries:
        return entries
    if len(entries) > 1:
        raise IngestError(f"{READERS_SETTING}: everybody stands alone")
    return (_EVERYBODY,)


def _member(
    classification: str, roles: tuple[str, ...], markings: tuple[str, ...] = ()
) -> dict[str, Any]:
    return {
        "classification": classification,
        "access_public": False,
        "access_read_roles": list(roles),
        "access_markings": list(markings),
    }


def with_readers(
    properties: Mapping[str, Any], readers: tuple[str, ...] | None
) -> Mapping[str, Any]:
    """``properties`` with the access member the record is sent with.

    A record's own ``_governance`` wins. One that cannot be read, and a record
    called confidential or restricted when only the default would apply, is
    quarantined. With no readers configured a record without the member is
    unchanged.
    """
    closed = _member("restricted", (), (CONNECTOR_UNCONFIGURED_MARKING,))
    if "_governance" in properties:
        if isinstance(properties["_governance"], Mapping):
            return properties
        note_restricted_without_list("unreadable access list")
        return {**properties, "_governance": closed}
    if readers is None:
        note_unconfigured_access(READERS_SETTING)
        return properties
    if str(properties.get("classification")).lower() in ("confidential", "restricted"):
        note_restricted_without_list("classified record without a list")
        return {**properties, "_governance": closed}
    return {**properties, "_governance": _member("internal", readers)}
