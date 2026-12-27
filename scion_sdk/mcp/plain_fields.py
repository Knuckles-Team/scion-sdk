"""Fields with the name of a secret that hold a harmless identifier (R025.7.7).

Some systems call the identifier of a record or a file its token. The server would mask it,
and the other tools of the connector could not be called with it. So ``PLAIN_FIELDS`` of
``<package>.connector_contracts`` names each such field of each tool with the reason. The
mask of the server and the check of answers read this one table. It never uncovers a
value that has the form of a known secret.
"""

from __future__ import annotations

from collections.abc import Mapping

from scion_sdk.mcp.declared_effects import _declared_table
from scion_sdk.privacy_rules import field_name
from scion_sdk.secret_names import can_be_plain, is_secret_field

__all__ = ["declared_plain_fields"]


def declared_plain_fields(package: str) -> dict[str, dict[str, str]]:
    """The normalized fields of each tool in ``PLAIN_FIELDS`` with their reasons.

    Raises:
        ValueError: an entry names no tool, has no reason, or names a field that is
            never harmless or that nothing masks.
    """
    found: dict[str, dict[str, str]] = {}
    for tool, fields in _declared_table(package, "PLAIN_FIELDS").items():
        if not isinstance(fields, Mapping):
            raise ValueError(
                f"PLAIN_FIELDS: {tool!r} is no tool with its fields; write "
                "{tool: {field: reason}}"
            )
        for name, reason in fields.items():
            field, place = field_name(name), f"{name!r} of {tool!r}"
            if not isinstance(reason, str) or len(reason.split()) < 3:
                raise ValueError(
                    f"PLAIN_FIELDS says in half a sentence why {place} is no secret"
                )
            if not is_secret_field(field):
                raise ValueError(
                    f"PLAIN_FIELDS: nothing masks {place}; remove the entry"
                )
            if not can_be_plain(field):
                raise ValueError(f"PLAIN_FIELDS: {place} can open something")
            found.setdefault(tool, {})[field] = reason
    return found
