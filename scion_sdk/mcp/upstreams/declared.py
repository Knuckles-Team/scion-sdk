"""An upstream whose tool list the connector states (R914.14).

A pinned release of an upstream always serves the same tools, so the connector can
state them. The server then lists them from its first moment, whether the upstream
runs, starts or is absent, and the pack of the connector holds them. The upstream
starts by itself beside the others. A call waits for it, bounded, and then gets the
result or a refusal with a code. A tool that the running upstream no longer serves, or
serves with another schema, is refused: its effect was stated for the declared one.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import (
    AsyncGenerator,
    Awaitable,
    Callable,
    Iterable,
    Mapping,
    Sequence,
)
from contextlib import asynccontextmanager
from typing import Any, Protocol, runtime_checkable
from weakref import WeakKeyDictionary

from fastmcp.server.providers import ProxyProvider
from fastmcp.server.providers.proxy import ProxyTool
from fastmcp.tools import Tool

from scion_sdk.mcp.upstreams.model import (
    UPSTREAM_SPAWN_FAILED,
    UPSTREAM_WARMING,
    UpstreamDecl,
    UpstreamError,
)
from scion_sdk.mcp.upstreams.tagging import NamespaceTag

__all__ = [
    "DeclaredProvider",
    "StatesTools",
    "declared_tools",
    "failure_code",
    "open_prefixes",
    "state_tools",
    "state_upstreams",
    "upstream_provider",
]

_NOT_SENT = "the call was not sent"


@runtime_checkable
class StatesTools(Protocol):
    """A provider of a connector that knows its tools without a running upstream."""

    def stated_tools(self) -> Mapping[str, Tool]:
        """Each tool by its served name."""


#: The declared tools of the upstreams of a server, by served name.
_STATED: WeakKeyDictionary[Any, dict[str, Tool]] = WeakKeyDictionary()
#: The one provider of all upstreams of a server, and the name prefixes that no
#: declaration lists: ``True`` for an upstream that is switched on.
_UPSTREAMS: WeakKeyDictionary[Any, tuple[Any, dict[str, bool]]] = WeakKeyDictionary()


def state_upstreams(
    server: Any, provider: Any, declarations: Iterable[UpstreamDecl]
) -> None:
    """Record ``provider``, which serves the upstreams ``declarations`` of ``server``."""
    unlisted = {
        f"{decl.effective_namespace}_": decl.enabled
        for decl in declarations
        if not decl.enabled or decl.declared_tools is None
    }
    _UPSTREAMS[server] = (provider, unlisted)


def upstream_provider(server: Any) -> Any:
    """The provider of the upstreams of ``server``; ``None`` without one."""
    return _UPSTREAMS.get(server, (None, {}))[0]


def open_prefixes(server: Any) -> dict[str, bool]:
    """The prefix of each upstream whose tools no declaration lists; ``True`` when on."""
    return dict(_UPSTREAMS.get(server, (None, {}))[1])


def state_tools(server: Any, decl: UpstreamDecl, tools: Iterable[Tool]) -> None:
    """Record the declared ``tools`` of ``decl`` as ``server`` serves them."""
    tag = NamespaceTag(decl)
    stated = _STATED.setdefault(server, {})
    for tool in tools:
        name = f"{decl.effective_namespace}_{tool.name}"
        stated[name] = tag.stamp(tool).model_copy(update={"name": name})


def declared_tools(server: Any) -> dict[str, Tool]:
    """Every tool that ``server`` serves from a declaration, by its served name.

    Needs no event loop, no session and no running upstream: it holds the declared
    tools of the enabled upstreams and those of each provider that states its own.
    The annotations are the served ones, before the effect table of the connector.
    """
    found = dict(_STATED.get(server, {}))
    for provider in server.providers:
        if isinstance(provider, StatesTools):
            found.update(provider.stated_tools())
    return found


def failure_code(exc: BaseException) -> str:
    """The refusal code a failure records: a token, never error text."""
    code = getattr(exc, "code", None)
    return code if isinstance(code, str) else UPSTREAM_SPAWN_FAILED


class DeclaredProvider(ProxyProvider):
    """Lists the declared tools; a call reaches the upstream once it answers."""

    def __init__(
        self,
        factory: Callable[[], Awaitable[Any]],
        decl: UpstreamDecl,
        *,
        registry: Any,
        wait_s: float,
        cache_ttl: float,
    ) -> None:
        super().__init__(factory, cache_ttl=cache_ttl)
        self._decl = decl
        self._registry = registry
        self._wait_s = wait_s
        self._start: asyncio.Task[str | None] | None = None
        # The process of an upstream that asks for a principal starts with its call.
        self._shared = decl.effective_pool_scope == "server"

        def client_for(name: str) -> Callable[[], Awaitable[Any]]:
            async def ready_client() -> Any:
                await self._require_ready(name)
                client = await factory()
                if not self._shared:
                    await self._require_declared(client, name)
                return client

            return ready_client

        self._declared = {
            tool.name: ProxyTool.from_mcp_tool(client_for(tool.name), tool)
            for tool in decl.declared_tools or ()
        }

    @property
    def tools(self) -> Sequence[ProxyTool]:
        """The declared tools under their own names."""
        return tuple(self._declared.values())

    # -- what the server lists -------------------------------------------------

    async def _list_tools(self) -> Sequence[Any]:
        return self.tools

    async def _get_tool(self, name: str, version: Any = None) -> Any:
        tool = self._declared.get(name)
        if tool is None or (version and not version.matches(tool.version)):
            return None
        return tool

    async def _list_resources(self) -> Sequence[Any]:
        return await super()._list_resources() if self._answers() else []

    async def _list_resource_templates(self) -> Sequence[Any]:
        return await super()._list_resource_templates() if self._answers() else []

    async def _list_prompts(self) -> Sequence[Any]:
        return await super()._list_prompts() if self._answers() else []

    # -- the running upstream --------------------------------------------------

    async def live_tools(self) -> Sequence[Any]:
        """What the running upstream lists, to compare it with the declaration."""
        return await super()._list_tools()

    def _answers(self) -> bool:
        status = self._registry.status(self._decl.effective_namespace)
        return status.last_ok_at is not None and status.last_error_code is None

    async def _listen(self) -> str | None:
        """Start the upstream and record what it lists; the code of a failure."""
        try:
            tools = await self.live_tools()
        except Exception as exc:
            code = failure_code(exc)
            await self._registry.note_failure(self._decl, code)
            return code
        await self._registry.note_listed(self._decl, tools)
        return None

    def _starting(self) -> asyncio.Task[str | None]:
        """The one start under way; a new one when the last has ended."""
        if self._start is None or self._start.done():
            self._start = asyncio.get_running_loop().create_task(self._listen())
        return self._start

    def _refuse_changed(self, tool: str, listed: Sequence[Any] | None = None) -> None:
        namespace = self._decl.effective_namespace
        if code := self._registry.declared_tool_refusal(namespace, tool, listed):
            raise UpstreamError(
                code,
                f"the running {namespace} does not serve {tool} as declared; "
                f"{_NOT_SENT}; see registry_status",
            )

    async def _require_declared(self, client: Any, tool: str) -> None:
        """Compare what the process of this principal lists, before its call."""
        try:
            async with client:
                listed = await client.list_tools()
        except Exception as exc:
            raise UpstreamError(
                failure_code(exc),
                f"{self._decl.effective_namespace} does not list its tools; {_NOT_SENT}",
            ) from exc
        self._refuse_changed(tool, listed)

    async def _require_ready(self, tool: str) -> None:
        """Wait for an upstream that does not answer yet, no longer than ``wait_s``.

        Every refusal here comes before the call is sent, and says so.

        Raises:
            UpstreamError: ``UPSTREAM_WARMING`` when it still starts, which may be
                repeated, the code of its failure, ``UPSTREAM_TOOL_REMOVED`` when it
                no longer serves ``tool``, or ``UPSTREAM_DRIFT_REFUSED`` when it
                serves ``tool`` with another schema than the declared one.
        """
        if not self._shared:
            return
        namespace = self._decl.effective_namespace
        if not self._answers():
            start = self._starting()
            done, _ = await asyncio.wait({start}, timeout=self._wait_s)
            if not done:
                raise UpstreamError(
                    UPSTREAM_WARMING,
                    f"{namespace} is still starting; {_NOT_SENT}, repeat it",
                )
            if code := start.result():
                raise UpstreamError(
                    code, f"{namespace} does not run; {_NOT_SENT}; see registry_status"
                )
        self._refuse_changed(tool)

    @asynccontextmanager
    async def lifespan(self) -> AsyncGenerator[None, None]:
        if self._shared:
            self._starting()
        try:
            async with super().lifespan():
                yield
        finally:
            if self._start is not None:
                self._start.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._start
