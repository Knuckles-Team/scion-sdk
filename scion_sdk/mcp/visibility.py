"""The FastMCP transform that applies :class:`VisibilityPolicy` per request."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from fastmcp.server.transforms import Transform

from scion_sdk.manifest.resource_descriptor import RESOURCES_URI
from scion_sdk.mcp._described import _Described
from scion_sdk.mcp.visibility_policy import VisibilityPolicy
from scion_sdk.pack_place import SERVER_URIS

__all__ = ["VisibilityTransform"]


def _describes(resource: Any) -> bool:
    """The connector's four own addresses, and what the SDK registered to describe it."""
    uri = str(getattr(resource, "uri", ""))
    own = uri in SERVER_URIS or uri == RESOURCES_URI
    return own or isinstance(resource, _Described)


class VisibilityTransform(Transform):
    """Filters every tool, resource, template and prompt listing and lookup.

    What describes the connector itself is never hidden: a host reads it before it
    knows any tool (SCION-CONNECTOR-CONTROL-R650.1.7).
    """

    def __init__(self, policy: VisibilityPolicy) -> None:
        super().__init__()
        self._policy = policy

    async def list_tools(self, tools: Sequence[Any]) -> Sequence[Any]:
        """Visible tools."""
        return self._policy.for_current_request().visible(tools)

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        """A tool only when visible."""
        found = await call_next(name, version=version)
        return self._policy.for_current_request().visible_one(found)

    async def list_resources(self, resources: Sequence[Any]) -> Sequence[Any]:
        """Visible resources, and always those that describe the connector."""
        policy = self._policy.for_current_request()
        return [r for r in resources if _describes(r) or policy.permits(r)]

    async def get_resource(
        self, uri: str, call_next: Any, *, version: Any = None
    ) -> Any:
        """A resource only when visible, or when it describes the connector."""
        found = await call_next(uri, version=version)
        if _describes(found):
            return found
        return self._policy.for_current_request().visible_one(found)

    async def list_resource_templates(self, templates: Sequence[Any]) -> Sequence[Any]:
        """Visible resource templates."""
        return self._policy.for_current_request().visible(templates)

    async def get_resource_template(
        self, uri: str, call_next: Any, *, version: Any = None
    ) -> Any:
        """A resource template only when visible."""
        found = await call_next(uri, version=version)
        return self._policy.for_current_request().visible_one(found)

    async def list_prompts(self, prompts: Sequence[Any]) -> Sequence[Any]:
        """Visible prompts."""
        return self._policy.for_current_request().visible(prompts)

    async def get_prompt(
        self, name: str, call_next: Any, *, version: Any = None
    ) -> Any:
        """A prompt only when visible."""
        found = await call_next(name, version=version)
        return self._policy.for_current_request().visible_one(found)
