"""While a conformance check runs, no code of the connector reaches a backend.

Two parts that hold however a connector registers its operations
(SCION-CONNECTOR-CONTROL-R980):

* :func:`replaced_clients` replaces the client of every operation tool at the one
  place where the SDK asks for it, so a client that a connector passes in its own
  hook is replaced as well.
* :func:`no_backend` refuses each connection of the process that does not lead to a
  socket which the process itself has bound since, and each new process. It hears
  this from the interpreter (:func:`sys.addaudithook`), so it does not depend on the
  library that connects. Native code that opens its own sockets is not heard.
"""

from __future__ import annotations

import sys
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

__all__ = [
    "BackendRefused",
    "clients_are_replaceable",
    "no_backend",
    "replaced_clients",
]

_SDK = Path(__file__).resolve().parents[1]
_SENDS = frozenset({"socket.connect", "socket.sendto", "socket.sendmsg"})
_STARTS = frozenset({"os.exec", "os.posix_spawn", "os.system", "subprocess.Popen"})
_LOOPBACK = frozenset({"127.0.0.1", "::1"})
_WILDCARD = frozenset({"0.0.0.0", "::"})  # nosec B104 - compared with, never bound


class BackendRefused(ConnectionRefusedError):
    """A connector tried to leave the process while a check ran."""


class _Guard:
    """The one audit hook of the process; it does nothing while no check runs."""

    def __init__(self) -> None:
        self.running: list[list[str]] = []
        self._bound: list[weakref.ref[Any]] = []
        self._installed = False

    def install(self) -> None:
        # An audit hook cannot be taken away again, so there is only one.
        if not self._installed:
            self._installed = True
            sys.addaudithook(self._hear)

    def _hear(self, event: str, args: tuple[Any, ...]) -> None:
        if not self.running:
            return
        if event == "socket.bind":
            self._bound.append(weakref.ref(args[0]))
        elif event in _SENDS:
            address = args[1]
            # A send without an address goes where the socket is connected already.
            if address is not None and not self._is_own(address):
                self._refuse(f"a connection to {address!r}")
        elif event in _STARTS:
            self._refuse(f"a new process ({event})")

    def _refuse(self, what: str) -> None:
        self.running[-1].append(what)
        raise BackendRefused(f"a conformance check reaches no backend: {what}")

    def _is_own(self, address: Any) -> bool:
        for reference in self._bound:
            held = reference()
            if held is None:
                continue
            try:
                bound = held.getsockname()
            except OSError:
                continue
            if bound and bound == address:
                return True
            if isinstance(bound, tuple) and isinstance(address, tuple):
                local = address[0] in _LOOPBACK and bound[0] in _LOOPBACK | _WILDCARD
                if local and bound[1] == address[1]:
                    return True
        return False


_GUARD = _Guard()


@contextmanager
def no_backend() -> Iterator[list[str]]:
    """Refuse every way out of the process; yields what was refused."""
    _GUARD.install()
    refused: list[str] = []
    _GUARD.running.append(refused)
    try:
        yield refused
    finally:
        _GUARD.running.remove(refused)


@contextmanager
def replaced_clients(stand_in: Callable[[], Any]) -> Iterator[None]:
    """Give every operation tool ``stand_in()`` for its client."""
    from scion_sdk.config.instances import ConnectorInstances
    from scion_sdk.mcp import _method_invoke

    async def resolve(_get_client: Any) -> Any:
        return stand_in()

    with (
        patch.object(_method_invoke, "_resolve_client", resolve),
        patch.object(ConnectorInstances, "client_for", lambda *_: stand_in()),
    ):
        yield


def clients_are_replaceable(function: Any) -> bool:
    """Whether only code of the SDK stands between the caller and the client.

    A function that the connector put around an operation tool can hold a client of
    its own, which no stand-in replaces.
    """
    while function is not None:
        code = getattr(function, "__code__", None)
        if code is None or _SDK not in Path(code.co_filename).resolve().parents:
            return False
        function = getattr(function, "__wrapped__", None)
    return True
