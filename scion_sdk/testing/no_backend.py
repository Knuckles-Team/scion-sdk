"""While a conformance check runs, no Python code of the connector reaches a backend.

The second layer of a conformance run, inside the process that
:mod:`scion_sdk.testing.conformance_run` starts. Two parts that hold however a
connector registers its operations (SCION-CONNECTOR-CONTROL-R980):

* :func:`replaced_clients` replaces the client of every operation tool at the one
  place where the SDK asks for it, so a client that a connector passes in its own
  hook is replaced as well.
* :func:`no_backend` refuses each connection of the process that does not lead to a
  socket which the process itself has bound since, each name lookup of another host
  and each new process. It hears
  this from the interpreter (:func:`sys.addaudithook`), so it does not depend on the
  library that connects. Native code that opens its own sockets is not heard. The
  known event loops of that kind (:data:`_NATIVE_LOOPS`) cannot be created meanwhile;
  a driver in native code finds only the test values of the run.
"""

from __future__ import annotations

import importlib
import sys
import weakref
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from ipaddress import ip_address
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
#: A new process would run without this guard.
_STARTS = frozenset(
    {
        "os.exec",
        "os.fork",
        "os.forkpty",
        "os.posix_spawn",
        "os.system",
        "subprocess.Popen",
    }
)
#: From a name to a number: a number is answered without another machine.
_LOOKUPS = frozenset({"socket.getaddrinfo", "socket.gethostbyname"})
#: From a number to a name: only the own machine is answered without another.
_REVERSE_LOOKUPS = frozenset({"socket.gethostbyaddr", "socket.getnameinfo"})
#: Starts below the calls that the interpreter reports: ``multiprocessing``, and a
#: second interpreter in this process, which has audit hooks of its own.
_SILENT_STARTS = {
    "_posixsubprocess": "fork_exec",
    "_interpreters": "create",
    "_xxsubinterpreters": "create",
}
#: Event loops that connect in native code, which the interpreter does not report.
_NATIVE_LOOPS = ("uvloop", "zuvloop", "winloop", "rloop")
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
            if address is not None and not self._is_own(args[0], address):
                self.refuse(f"a connection to {address!r}")
        elif event in _LOOKUPS:
            if not _is_number_or_local(args[0]):
                self.refuse(f"a lookup of {args[0]!r}")
        elif event in _REVERSE_LOOKUPS:
            host = args[0][0] if isinstance(args[0], tuple) else args[0]
            if host not in _LOOPBACK:
                self.refuse(f"a lookup of {host!r}")
        elif event in _STARTS:
            self.refuse(f"a new process ({event})")

    def refuse(self, what: str) -> None:
        self.running[-1].append(what)
        raise BackendRefused(f"a conformance check reaches no backend: {what}")

    def _is_own(self, sender: Any, address: Any) -> bool:
        for reference in self._bound:
            held = reference()
            if held is None or (held.family, held.type) != (sender.family, sender.type):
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


def _is_number_or_local(host: Any) -> bool:
    """Whether a lookup of this host asks no other machine."""
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if not host or host == "localhost":
        return True
    try:
        ip_address(str(host).partition("%")[0])
    except ValueError:
        return False
    return True


_GUARD = _Guard()


@contextmanager
def _no_native_loops() -> Iterator[None]:
    with ExitStack() as patched:
        for name in _NATIVE_LOOPS:
            try:
                module = importlib.import_module(name)
            except ImportError:
                continue

            def refuse(*_: Any, _name: str = name, **__: Any) -> None:
                _GUARD.refuse(
                    f"an event loop of {_name}, whose connections are unheard"
                )

            # The policy and the runner of such a library ask for these by name.
            for place in (module, getattr(module, "loop", None)):
                for made in ("Loop", "new_event_loop"):
                    if hasattr(place, made):
                        patched.enter_context(patch.object(place, made, refuse))
        yield


@contextmanager
def _no_silent_starts() -> Iterator[None]:
    with ExitStack() as patched:
        for name, start in _SILENT_STARTS.items():
            try:
                module = importlib.import_module(name)
            except ImportError:  # another system or version starts nothing this way
                continue

            def refuse(*_: Any, _what: str = f"{name}.{start}", **__: Any) -> None:
                _GUARD.refuse(f"a new process or interpreter ({_what})")

            patched.enter_context(patch.object(module, start, refuse))
        yield


@contextmanager
def no_backend() -> Iterator[list[str]]:
    """Refuse every way out of the process; yields what was refused."""
    _GUARD.install()
    refused: list[str] = []
    _GUARD.running.append(refused)
    try:
        with _no_native_loops(), _no_silent_starts():
            yield refused
    finally:
        # By identity: two lists of nothing are equal, and the outer guard stays on.
        _GUARD.running[:] = [each for each in _GUARD.running if each is not refused]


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
