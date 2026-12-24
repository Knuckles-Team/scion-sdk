"""A FastMCP client presented as an :class:`~scion_sdk.ports.session.McpSession`."""

from __future__ import annotations

import base64
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import anyio
import mcp_types
from anyio.abc import TaskGroup
from fastmcp import Client

from scion_sdk.contracts import ServerIdentity
from scion_sdk.httpsupport.rate_limit import RateLimiter
from scion_sdk.ports.change_source import ChangeEvent
from scion_sdk.ports.errors import McpTransportError
from scion_sdk.transports._mcp_results import decode_tool_result
from scion_sdk.transports.mcp_changes import (
    ChangeFeed,
    forward_listen_events,
)

__all__ = [
    "McpClientSession",
    "McpTransportError",
    "decode_tool_result",
]


@dataclass(eq=False, repr=False)
class McpClientSession:
    """An open FastMCP client exposing exactly the operations the ports need.

    Args:
        client: The connected client.
        feed: Collects the change notifications the client receives.
        tasks: The task group that runs listen streams for this session;
            without one :meth:`watch` cannot subscribe.
        request_limiter: Optional minimum-interval pacing for MCP requests.
    """

    client: Client[Any] = field(repr=False)
    feed: ChangeFeed = field(kw_only=True, repr=False)
    tasks: TaskGroup | None = field(default=None, kw_only=True, repr=False)
    request_limiter: RateLimiter | None = field(default=None, kw_only=True, repr=False)
    _listen: anyio.CancelScope | None = field(default=None, init=False, repr=False)

    async def _pace_request(self) -> None:
        """Honor the endpoint's optional MCP request interval."""
        if self.request_limiter is not None:
            await self.request_limiter.wait()

    async def watch(self, resource_uris: Sequence[str]) -> bool:
        """Open a ``subscriptions/listen`` stream, replacing an earlier one.

        The new stream is acknowledged before the earlier one is closed, so no
        event published during the switch is lost.
        """
        if self.tasks is None:
            return False
        previous = self._listen
        self._listen = await self.tasks.start(
            forward_listen_events,
            self.client.session,
            self.feed,
            tuple(resource_uris),
        )
        if previous is not None:
            previous.cancel()
        return self._listen is not None

    async def next_changes(self) -> frozenset[ChangeEvent]:
        """Wait for at least one change and return every change pending."""
        return await self.feed.next_changes()

    async def server_identity(self) -> ServerIdentity:
        """Name and version from the server's discovery metadata."""
        info = self.client.server_info
        name, version = getattr(info, "name", ""), getattr(info, "version", "")
        if not name or not version:
            raise McpTransportError("MCP server did not report a name and version")
        return ServerIdentity(name=str(name), version=str(version))

    async def list_tools(self) -> Sequence[Any]:
        """``tools/list``."""
        await self._pace_request()
        return await self.client.list_tools()

    async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """``tools/call``; a tool error is raised as :class:`McpTransportError`."""
        await self._pace_request()
        try:
            result = await self.client.call_tool(name, dict(arguments))
        except Exception as exc:
            raise McpTransportError(f"MCP tools/call failed for {name!r}") from exc
        return decode_tool_result(result)

    async def list_prompts(self) -> Sequence[Any]:
        """``prompts/list``."""
        await self._pace_request()
        return await self.client.list_prompts()

    async def get_prompt(
        self, name: str, arguments: Mapping[str, str]
    ) -> mcp_types.GetPromptResult:
        """``prompts/get``; failures name the operation without source content."""
        await self._pace_request()
        try:
            result = await self.client.get_prompt(name, dict(arguments))
            return mcp_types.GetPromptResult.model_validate(result)
        except Exception as exc:
            raise McpTransportError(f"MCP prompts/get failed for {name!r}") from exc

    async def list_resources(self) -> Sequence[Any]:
        """``resources/list``."""
        await self._pace_request()
        return await self.client.list_resources()

    async def read_resource(self, uri: str) -> str:
        """``resources/read``; raises when the resource has no text content."""
        await self._pace_request()
        contents = await self.client.read_resource(uri)
        texts = [getattr(block, "text", None) for block in contents]
        if not texts or not all(isinstance(text, str) for text in texts):
            raise McpTransportError(f"MCP resource {uri!r} has no text content")
        return "".join(str(text) for text in texts)

    async def read_resource_bytes(self, uri: str, max_bytes: int) -> bytes:
        """``resources/read`` of one binary content; raises for any other answer."""
        await self._pace_request()
        contents = await self.client.read_resource(uri)
        blob = getattr(contents[0], "blob", None) if len(contents) == 1 else None
        if not isinstance(blob, str):
            raise McpTransportError(f"MCP resource {uri!r} is not one binary content")
        if len(blob) > (max_bytes + 2) // 3 * 4:
            raise McpTransportError(f"MCP resource {uri!r} is over {max_bytes} bytes")
        try:
            return base64.b64decode(blob, validate=True)
        except ValueError:
            raise McpTransportError(f"MCP resource {uri!r} is not base64") from None
