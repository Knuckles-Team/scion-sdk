"""The actor a served MCP request carries, from the credential its transport holds.

The transport only supplies the credential; :func:`request_actor` turns it into
an actor (see :mod:`scion_sdk.mcp.actor_binding` for the middleware that binds
it). This module needs the ``[mcp]`` extra.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from typing import Any

from fastmcp.server.dependencies import get_access_token, get_http_request

from scion_sdk.config import csv_values, setting
from scion_sdk.identity import (
    ANONYMOUS_ACTOR,
    SYSTEM_ACTOR,
    ActorContext,
    ActorType,
)

__all__ = [
    "PRINCIPAL_GRANTS_SETTING",
    "announce_principal_grants",
    "request_actor",
    "token_actor",
]

#: Operator config granting capabilities to token principals, for example
#: ``7f1c2b9e=ssh:*;0a4d11c7=ssh:nas,ssh:lab``. A principal matches only the ``sub`` of
#: a token. The client in ``client_id`` or ``azp`` can act for any person, and a user
#: name, a mail address and a name can change hands, so they never give a right
#: (SCION-CONNECTOR-CONTROL-R025.12).
PRINCIPAL_GRANTS_SETTING = "CONNECTOR_PRINCIPAL_GRANTS"

_ROLE_KEYS = ("roles", "role")
_GROUP_KEYS = ("groups", "group")
_TENANT_KEYS = ("tenant_id", "tenant", "org_id", "tid", "org")
_SUBJECT_KEYS = ("sub", "client_id", "azp")
#: Claims that an old setting may name; they are compared only to say so.
_CHANGEABLE_KEYS = ("preferred_username", "email", "name", "username", "upn")
#: The program that asked for a token, not who holds it.
_CLIENT_KEYS = ("client_id", "azp")
_ACTION = "Action needed: write the sub of the service account"
_logger = logging.getLogger(__name__)
_told: set[str] = set()


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, Iterable) and not isinstance(value, Mapping):
        return [item for item in value if isinstance(item, str) and item.strip()]
    return []


def _roles(claims: Mapping[str, Any]) -> list[str]:
    roles = [role for key in _ROLE_KEYS for role in _strings(claims.get(key))]
    realm = claims.get("realm_access")
    if isinstance(realm, Mapping):
        roles.extend(_strings(realm.get("roles")))
    clients = claims.get("resource_access")
    if isinstance(clients, Mapping):
        for block in clients.values():
            if isinstance(block, Mapping):
                roles.extend(_strings(block.get("roles")))
    return roles


def _configured_grants(claims: Mapping[str, Any], client_id: object) -> list[str]:
    """The capabilities that the setting gives the ``sub`` of a token.

    The client is no caller: a person who signs in through it carries its id too.
    """
    names = set(_strings(claims.get("sub")))
    changeable = {str(client_id)} | {
        name
        for key in (*_CLIENT_KEYS, *_CHANGEABLE_KEYS)
        for name in _strings(claims.get(key))
    }
    grants: list[str] = []
    for principal, capabilities in _grant_entries():
        if principal in names:
            grants.extend(csv_values(capabilities))
        elif principal in changeable and principal not in _told:
            _told.add(principal)
            _logger.warning(
                "%s: the entry %r is the client, user name, mail or name of a caller and "
                "gives nothing. %s",
                PRINCIPAL_GRANTS_SETTING,
                principal,
                _ACTION,
            )
    return grants


def _grant_entries() -> list[tuple[str, str]]:
    """The principal and the capabilities of each entry of the setting."""
    entries = str(setting(PRINCIPAL_GRANTS_SETTING, "") or "").split(";")
    pairs = [entry.partition("=") for entry in entries]
    return [(name.strip(), given) for name, _, given in pairs if name.strip()]


def announce_principal_grants() -> None:
    """Warn once for each entry that no caller has matched, as at every start."""
    for principal, _ in _grant_entries():
        _logger.warning(
            "%s: the entry %r has matched no caller yet; it matches only the sub of a "
            "token. %s",
            PRINCIPAL_GRANTS_SETTING,
            principal,
            _ACTION,
        )


def token_actor(token: Any) -> ActorContext:
    """The authenticated actor a verified access token names.

    The only place a token becomes an actor: the served security profile and the
    request binding both read it, so they cannot disagree about who is calling.
    """
    claims = token.claims if isinstance(token.claims, Mapping) else {}
    subject = next(
        (claims[key] for key in _SUBJECT_KEYS if _strings(claims.get(key))),
        token.client_id,
    )
    tenant = next(
        (claims[key] for key in _TENANT_KEYS if _strings(claims.get(key))),
        claims.get("iss") or "",
    )
    groups = [
        group.strip("/") for key in _GROUP_KEYS for group in _strings(claims.get(key))
    ]
    return ActorContext(
        actor_id=str(subject).strip(),
        actor_type=ActorType.HUMAN,
        tenant_id=str(tenant).strip(),
        roles=tuple(
            dict.fromkeys(
                [*_roles(claims), *_configured_grants(claims, token.client_id)]
            )
        ),
        groups=tuple(dict.fromkeys(group for group in groups if group)),
        authenticated=True,
        issuer=str(claims.get("iss") or ""),
    )


def request_actor(*, no_auth: bool = False) -> ActorContext:
    """The actor for the current MCP request, from the credential its transport carries.

    Args:
        no_auth: The operator started the server with auth type ``none``: no
            request carries a credential, so each is the trusted local principal.
    """
    try:
        get_http_request()
    except RuntimeError:
        return SYSTEM_ACTOR
    token = get_access_token()
    if token is None:
        return SYSTEM_ACTOR if no_auth else ANONYMOUS_ACTOR
    return token_actor(token)
