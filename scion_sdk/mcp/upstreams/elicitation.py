"""Elicitation and confirmation pass through exactly once (R914.10).

The registry adds no confirmation to a proxied call and injects no
``confirm`` argument: the call reaches the upstream unchanged, and the
upstream's own annotations pass through. When the upstream asks the user
mid-call, the registry forwards the elicitation to the connected client
and returns the answer to the upstream. The forward runs on the pooled
client's session task, whose request context is from the call that first
connected the pool — so the forwarder sends on the session's connection
outbound, which outlives any single request. When the client has not
advertised elicitation, the registry answers the upstream with
``decline`` — never ``accept`` — and tags the unchanged result with the
``scion/elicitation`` metadata so a caller can see why.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, Self

from fastmcp.client.elicitation import ElicitationHandler, ElicitResult
from fastmcp.server.context import Context
from fastmcp.server.dependencies import get_context
from fastmcp.server.providers.proxy import ClientFactoryT, ProxyTool
from fastmcp.tools.base import ToolResult
from mcp.shared.exceptions import MCPError
from mcp_types import (
    CONNECTION_CLOSED,
    INTERNAL_ERROR,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    REQUEST_TIMEOUT,
    ElicitRequestFormParams,
    ElicitRequestURLParams,
)

from scion_sdk.mcp.confirmation import elicitation_unavailable
from scion_sdk.mcp.upstreams.model import (
    INDETERMINATE,
    UPSTREAM_ELICITATION_UNAVAILABLE,
    UpstreamError,
)
from scion_sdk.own_tools import record_passing_class

__all__ = ["ELICITATION_META_KEY", "ForwardingProxyTool"]

ELICITATION_META_KEY = "scion/elicitation"

#: The transport gives these codes itself when the answer is lost, broken or an HTTP
#: error; a server that fails while it works gives the last two.
_NO_ANSWER = frozenset(
    {
        CONNECTION_CLOSED,
        INVALID_REQUEST,
        PARSE_ERROR,
        REQUEST_TIMEOUT,
        INTERNAL_ERROR,
        0,
    }
)

_logger = logging.getLogger(__name__)


def _answered(error: MCPError) -> bool:
    """Whether the upstream itself refused the call, and says so."""
    data = error.error.data
    stated = isinstance(data, Mapping) and bool(data.get("reason"))
    if error.error.code == METHOD_NOT_FOUND and error.error.message == "Not Found":
        # The transport writes this for an HTTP 404: a page on the way, not the server.
        return stated
    return stated or error.error.code not in _NO_ANSWER


def _elicitation_forwarder(namespace: str) -> ElicitationHandler[Any]:
    """The pooled client's elicitation handler: forward once, decline when unable.

    The person sees that ``namespace`` asks and not this server. The answer is an input to
    that server and never an approval here: the gate judged the call before it was sent.
    """

    async def forwarder(
        message: str,
        _response_type: Any,
        params: Any,
        request_context: Any,
    ) -> ElicitResult:
        try:
            context = get_context()
        except RuntimeError:
            return ElicitResult(action="decline")
        if elicitation_unavailable(context):
            _logger.info(
                "upstream elicitation declined: %s", UPSTREAM_ELICITATION_UNAVAILABLE
            )
            return ElicitResult(action="decline")
        try:
            session = context.session
            asked = f"{namespace} asks: {params.message}"
            if isinstance(params, ElicitRequestFormParams):
                result = await session.elicit_form(asked, params.requested_schema)
            elif isinstance(params, ElicitRequestURLParams):
                if params.elicitation_id is None:
                    # The session API needs the id to route the answer; without
                    # it the forward is impossible, so decline like any other.
                    return ElicitResult(action="decline")
                result = await session.elicit_url(
                    asked, params.url, params.elicitation_id
                )
            else:
                return ElicitResult(action="decline")
        except Exception:
            _logger.info(
                "upstream elicitation declined: %s", UPSTREAM_ELICITATION_UNAVAILABLE
            )
            return ElicitResult(action="decline")
        if result.action == "accept":
            return ElicitResult(action="accept", content=result.content)
        if result.action == "cancel":
            return ElicitResult(action="cancel")
        return ElicitResult(action="decline")

    return forwarder


@record_passing_class
class ForwardingProxyTool(ProxyTool):
    """A proxy tool that tags its result when the client cannot elicit.

    The upstream's own refusal comes back unchanged; only the
    :data:`ELICITATION_META_KEY` metadata is added, never a different error. A call
    without an answer is ``INDETERMINATE``, never the answer of one that was not sent.
    """

    def __init__(self, client_factory: ClientFactoryT, **kwargs: Any) -> None:
        super().__init__(client_factory, **kwargs)

    @classmethod
    def from_proxy_tool(cls, tool: ProxyTool) -> Self:
        return cls(
            tool._client_factory,
            name=tool.name,
            title=tool.title,
            description=tool.description,
            parameters=tool.parameters,
            annotations=tool.annotations,
            output_schema=tool.output_schema,
            icons=tool.icons,
            meta=tool.meta,
            tags=tool.tags,
            execution=tool.execution,
        )

    async def run(self, arguments: dict[str, Any], context: Any = None) -> ToolResult:
        if context is None:
            try:
                context = get_context()
            except RuntimeError:
                context = None
        sent = False
        try:
            client = await self._get_client()
            async with client:
                connected = self.model_copy()
                connected._client_factory = lambda: client
                # A failure before this line is a call that nobody received; one
                # after it, also of the closing connection, says nothing about it.
                sent = True
                result = await ProxyTool.run(connected, arguments, context)
        except UpstreamError:
            raise
        except Exception as exc:
            if not sent or (isinstance(exc, MCPError) and _answered(exc)):
                raise
            raise UpstreamError(
                INDETERMINATE,
                f"{self.name} was sent and gave no usable answer, so it may have run; "
                "look at the result first, and repeat it only if it changes nothing",
            ) from exc
        if isinstance(context, Context) and elicitation_unavailable(context):
            result.meta = {**(result.meta or {}), ELICITATION_META_KEY: "unavailable"}
        return result
