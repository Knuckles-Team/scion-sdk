"""Fields with the name of a secret that hold a harmless identifier (R025.7.7).

Some systems call the identifier of a job or a file its token. The server would mask it,
and the other tools of the connector could not be called with it. So ``PLAIN_FIELDS`` of
``<package>.connector_contracts`` names each such field with the reason. The mask of the
server and the check of answers read this one table. It never uncovers a value that has
the form of a known secret.
"""

from __future__ import annotations

from scion_sdk.mcp.declared_effects import _declared_table
from scion_sdk.privacy_rules import field_name
from scion_sdk.secret_names import can_be_plain, is_secret_field

__all__ = ["declared_plain_fields"]


def declared_plain_fields(package: str) -> frozenset[str]:
    """The normalized names of ``PLAIN_FIELDS`` of the package; empty when absent.

    Raises:
        ValueError: an entry has no reason, or names a field that is never harmless or
            that nothing masks.
    """
    found = set()
    for name, reason in _declared_table(package, "PLAIN_FIELDS").items():
        field = field_name(name)
        if not isinstance(reason, str) or len(reason.split()) < 3:
            raise ValueError(
                f"PLAIN_FIELDS says in half a sentence why {name!r} is no secret"
            )
        if not is_secret_field(field):
            raise ValueError(f"PLAIN_FIELDS: nothing masks {name!r}; remove the entry")
        if not can_be_plain(field):
            raise ValueError(f"PLAIN_FIELDS: {name!r} always names a secret")
        found.add(field)
    return frozenset(found)
