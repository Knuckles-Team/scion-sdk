"""The key between a host and the connector that it starts on a local port.

The host makes a key for each start and hands it over in the environment. Every HTTP
request then has to carry it, except ``/health``, which tells nothing but that the
connector is alive. The key is no identity: sign-in, scopes, confirmation and approval
stay as they are without it.

It stops other users and closed sandboxes on the machine. It does not stop a process of
the same user, which can read the environment or the memory of the connector.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import threading
from typing import Any, Final

from scion_sdk.exposure import NetworkExposureError
from scion_sdk.mcp.http_boundary import _BoundaryMiddleware, _header_values, _is_health

__all__ = [
    "LISTENER_KEY_HEADER",
    "LISTENER_KEY_INVALID",
    "LISTENER_KEY_REFUSED",
    "LISTENER_KEY_SETTING",
    "take_listener_key",
]

#: The environment variable with the key. There is no command line option, because every
#: user of the machine can read a command line.
LISTENER_KEY_SETTING: Final = "MCP_LISTENER_KEY"
#: The header of each request that carries it.
LISTENER_KEY_HEADER: Final = "X-Scion-Listener-Key"
#: The body of the 401 for a missing and for a wrong key.
LISTENER_KEY_REFUSED: Final = "LISTENER_KEY_REFUSED"
#: The start is refused, because the variable holds no usable key.
LISTENER_KEY_INVALID: Final = "LISTENER_KEY_INVALID"

_FORM = re.compile(r"[A-Za-z0-9_-]{32,256}")
_lock = threading.Lock()
#: The digest of the key; ``_UNUSABLE`` when the variable held something else.
_taken: list[bytes] = []
_UNUSABLE = b""


def _digest(key: bytes) -> bytes:
    return hashlib.sha256(key).digest()


def _out_of_environment() -> None:
    """Keep the digest and drop the variable, so no tool and no process started by the
    connector gets the key. ``stdio`` needs no key, but drops it as well."""
    with _lock:
        key = os.environ.pop("MCP_LISTENER_KEY", None)
        if key is not None:
            usable = _FORM.fullmatch(key)
            _taken[:] = [_digest(key.encode("ascii")) if usable else _UNUSABLE]


def _equals_listener_key(key: str) -> bool:
    """Whether another secret of the host is this one, too."""
    _out_of_environment()
    return bool(_taken) and hmac.compare_digest(_taken[0], _digest(key.encode("utf-8")))


def take_listener_key() -> bytes | None:
    """The digest of the key of this process; ``None`` when the host gave none.

    Raises:
        NetworkExposureError: ``LISTENER_KEY_INVALID``; the text never holds the value.
    """
    _out_of_environment()
    if _taken == [_UNUSABLE]:
        raise NetworkExposureError(
            f"{LISTENER_KEY_INVALID}: {LISTENER_KEY_SETTING} needs 32 to 256 "
            "characters of A-Z, a-z, 0-9, _ and -"
        )
    return _taken[0] if _taken else None


class _ListenerKeyMiddleware(_BoundaryMiddleware):
    """Holds the digest only: a printed middleware or a traceback shows no key.

    The header ends here. A tool sees every header of its request, and a proxy sends
    them on to its upstream.
    """

    def __init__(self, app: Any, digest: bytes) -> None:
        name = LISTENER_KEY_HEADER.lower().encode("ascii")

        def admits(scope: Any) -> bool:
            values = _header_values(scope, name)
            sent = values[0] if len(values) == 1 else b""
            return hmac.compare_digest(_digest(sent), digest) or _is_health(scope)

        super().__init__(app, admits, status=401, reason=LISTENER_KEY_REFUSED)
        self._name = name

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if self._admits(scope) and "headers" in scope:
            kept = [pair for pair in scope["headers"] if pair[0].lower() != self._name]
            await self.app({**scope, "headers": kept}, receive, send)
            return
        await super().__call__(scope, receive, send)
