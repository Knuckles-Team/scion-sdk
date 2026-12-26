"""Build a connector's client beside the event loop, once at a time and with an end.

A client can ask its system for something while it is built, such as whether its token is
good. On the event loop a system that never answers would then stop the whole connector:
no other caller gets a list, and the health check fails. So the client is built on a
worker thread, like the call that follows (SCION-CONNECTOR-CONTROL-R984.4).
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import threading
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import (
    AbstractAsyncContextManager,
    AbstractContextManager,
    asynccontextmanager,
)
from typing import Any
from weakref import WeakKeyDictionary

import anyio

from scion_sdk.exceptions import RefusalError

__all__ = ["CLIENT_BUILD_SECONDS", "build_client", "build_dependencies_beside_the_loop"]

#: How long a client may take to be built, its first question to the system included.
CLIENT_BUILD_SECONDS = 10.0
_REACHED = frozenset(
    {"ConnectError", "ConnectTimeout", "ConnectionError", "ReadTimeout"}
)
_BESIDE = "__scion_built_beside_the_loop__"


def _not_reachable(detail: str) -> RefusalError:
    return RefusalError(
        "UPSTREAM_UNAVAILABLE",
        f"the system is not reachable: {detail}; nothing was sent",
    )


class _Building:
    """The builds of one factory: one after the other, and those that never came back."""

    def __init__(self) -> None:
        self.turn = threading.Lock()
        self._lock = threading.Lock()
        self._runs: set[object] = set()
        self._lost: set[object] = set()

    def start(self, build: object) -> None:
        with self._lock:
            self._runs.add(build)

    def lose(self, build: object) -> None:
        with self._lock:
            self._lost |= {build} & self._runs

    def end(self, build: object) -> None:
        with self._lock:
            self._runs.discard(build)
            self._lost.discard(build)

    @property
    def hangs(self) -> bool:
        with self._lock:
            return bool(self._lost)


@functools.lru_cache(maxsize=256)
def _building(factory: Callable[..., Any]) -> _Building:
    return _Building()


_LIMITERS: WeakKeyDictionary[Any, anyio.CapacityLimiter] = WeakKeyDictionary()


def _threads() -> anyio.CapacityLimiter:
    """Threads for building only, so that a build that waits takes none from the calls."""
    loop = asyncio.get_running_loop()
    if loop not in _LIMITERS:
        _LIMITERS[loop] = anyio.CapacityLimiter(8)
    return _LIMITERS[loop]


async def build_client(factory: Callable[[], Any], *, key: Any = None) -> Any:
    """The client of ``factory``, which may be sync or async.

    A factory that is no coroutine function runs on a worker thread, one build at a time,
    because it may keep the client it made. ``key`` stands for the factory when each call
    makes a new one.

    Raises:
        RefusalError: ``UPSTREAM_UNAVAILABLE`` when the system does not answer in
            :data:`CLIENT_BUILD_SECONDS`, or cannot be connected to. While a build hangs,
            the next one is refused at once and takes no thread.
    """
    if inspect.iscoroutinefunction(factory):
        return await factory()
    state = _building(key or factory)
    if state.hangs:
        raise _not_reachable("an earlier attempt still waits for it")
    build = object()

    def run() -> Any:
        state.start(build)
        try:
            with state.turn:
                return factory()
        finally:
            state.end(build)

    try:
        with anyio.fail_after(CLIENT_BUILD_SECONDS):
            client = await anyio.to_thread.run_sync(
                run, abandon_on_cancel=True, limiter=_threads()
            )
    except TimeoutError:
        state.lose(build)
        raise _not_reachable(f"no answer in {CLIENT_BUILD_SECONDS:g} seconds") from None
    except RuntimeError as error:
        if "event loop" not in str(error):
            raise
        # An asynchronous library makes its client only where a loop runs.
        client = factory()
    except Exception as error:
        if _REACHED.isdisjoint(each.__name__ for each in type(error).__mro__):
            raise
        raise _not_reachable(type(error).__name__) from error
    return await client if inspect.isawaitable(client) else client


def build_dependencies_beside_the_loop(tools: Iterable[Any], package: str) -> None:
    """Let each ``Depends(factory)`` of ``package`` build its client by :func:`build_client`."""
    from uncalled_for import get_dependency_parameters

    for tool in tools:
        function = getattr(tool, "fn", None)
        if function is None:
            continue
        for dependency in get_dependency_parameters(function).values():
            factory = getattr(dependency, "factory", None)
            module = str(getattr(factory, "__module__", ""))
            if (
                factory is None
                or getattr(factory, _BESIDE, False)
                or module.partition(".")[0] != package
                or inspect.iscoroutinefunction(factory)
                or inspect.isgeneratorfunction(inspect.unwrap(factory))
                or inspect.isasyncgenfunction(inspect.unwrap(factory))
                or inspect.signature(factory).parameters
            ):
                continue
            dependency.factory = _beside(factory)  # type: ignore[attr-defined]


@functools.lru_cache(maxsize=256)
def _beside(factory: Callable[[], Any]) -> Callable[[], Any]:
    @asynccontextmanager
    async def built() -> AsyncIterator[Any]:
        client = await build_client(factory)
        # What FastMCP does with the value of a plain factory.
        if isinstance(client, AbstractAsyncContextManager):
            async with client as entered:
                yield entered
        elif isinstance(client, AbstractContextManager):
            with client as entered:
                yield entered
        else:
            yield client

    setattr(built, _BESIDE, True)
    built.__dict__["__scion_factory__"] = factory
    return built
