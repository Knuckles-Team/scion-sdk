"""Stamp the namespace tag and upstream metadata onto proxied components (R914.5).

Every proxied tool, resource, template and prompt carries the tag
``ns:<namespace>`` and the metadata key ``scion/upstream`` set to
``{namespace, upstream}``. The tag is what the visibility gate matches; the
metadata is what a fleet gateway and the certification filter read.

An upstream is another party. The metadata keys this SDK and its callers act on
are removed from everything it sends before ours are written, and each of its
tools counts as destructive unless the connector's own effect table states
otherwise (SCION-CONNECTOR-CONTROL-R985).
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import wraps
from typing import Any

from fastmcp.server.transforms import Transform
from fastmcp.tools import Tool
from mcp.types import ToolAnnotations

from scion_sdk.mcp.upstreams.model import UpstreamDecl
from scion_sdk.upstream_wire import (
    UPSTREAM_META_KEY,
    UPSTREAM_META_NAMESPACE_KEY,
)

__all__ = [
    "UPSTREAM_META_KEY",
    "UPSTREAM_META_NAMESPACE_KEY",
    "NamespaceTag",
    "upstream_metadata",
]


#: Metadata only this SDK and its callers may state: by prefix and by name.
_OURS_PREFIXES = ("scion/", "arbora/", "team.knuckles/", "eg.")
_OURS_NAMES = frozenset(
    {
        "connector_sources",
        "effect",
        "effect_unresolved",
        "effect_unresolved_reason",
        "owner_approval_required",
        "returnsSecret",
        "secretFields",
    }
)
#: Where a result keeps further objects that carry metadata of their own.
_PARTS = ("content", "contents", "messages")


def _theirs(meta: Any) -> Any:
    """``meta`` without the keys only we may state."""
    if not isinstance(meta, dict):
        return meta
    return {
        key: value
        for key, value in meta.items()
        if key not in _OURS_NAMES and not str(key).startswith(_OURS_PREFIXES)
    }


def _clean(value: Any) -> Any:
    """Remove our keys from a result and from each part of it, in place."""
    if getattr(value, "meta", None):
        value.meta = _theirs(value.meta)
    for name in _PARTS:
        parts = getattr(value, name, None)
        if parts is not None and not isinstance(parts, str | bytes):
            for part in parts if isinstance(parts, list | tuple) else (parts,):
                _clean(part)
    if (asked := getattr(value, "input_required", None)) is not None:
        _clean(asked)
    return value


def _cleaning(component: Any, method: str) -> None:
    """Wrap ``component.method`` so that what it returns is cleaned."""
    run = getattr(component, method, None)
    if run is None:
        return

    @wraps(run)
    async def cleaned(*args: Any, **kwargs: Any) -> Any:
        return _clean(await run(*args, **kwargs))

    object.__setattr__(component, method, cleaned)


def _claimed_nothing(tool: Tool) -> ToolAnnotations:
    """The hints of a proxied tool: destructive until the connector says otherwise.

    What an upstream claims never makes its tool a read or harmless. The
    connector's own effect table, applied after this, is what can.
    """
    return (tool.annotations or ToolAnnotations()).model_copy(
        update={
            "read_only_hint": False,
            "destructive_hint": True,
            "idempotent_hint": None,
        }
    )


def upstream_metadata(decl: UpstreamDecl) -> dict[str, dict[str, str]]:
    """The metadata value a proxied component carries for ``decl``."""
    return {
        UPSTREAM_META_KEY: {
            UPSTREAM_META_NAMESPACE_KEY: decl.effective_namespace,
            "upstream": decl.name,
        }
    }


class NamespaceTag(Transform):
    """Adds ``ns:<namespace>`` and the ``scion/upstream`` metadata to every component."""

    def __init__(self, decl: UpstreamDecl) -> None:
        super().__init__()
        self._tag = f"ns:{decl.effective_namespace}"
        self._meta = upstream_metadata(decl)

    def stamp(self, component: Any) -> Any:
        """A copy of ``component`` as the server serves it, without its namespace."""
        tags = set(component.tags or ()) | {self._tag}
        meta = {**_theirs(component.meta or {}), **self._meta}
        update: dict[str, Any] = {"tags": tags, "meta": meta}
        if isinstance(component, Tool):
            update["annotations"] = _claimed_nothing(component)
        stamped = component.model_copy(update=update)
        for method in ("_run", "_read", "_render"):
            _cleaning(stamped, method)
        return stamped

    async def list_tools(self, tools: Sequence[Any]) -> Sequence[Any]:
        return [self.stamp(tool) for tool in tools]

    async def get_tool(self, name: str, call_next: Any, *, version: Any = None) -> Any:
        tool = await call_next(name, version=version)
        return self.stamp(tool) if tool is not None else None

    async def list_resources(self, resources: Sequence[Any]) -> Sequence[Any]:
        return [self.stamp(resource) for resource in resources]

    async def get_resource(
        self, uri: str, call_next: Any, *, version: Any = None
    ) -> Any:
        resource = await call_next(uri, version=version)
        return self.stamp(resource) if resource is not None else None

    async def list_resource_templates(self, templates: Sequence[Any]) -> Sequence[Any]:
        return [self.stamp(template) for template in templates]

    async def get_resource_template(
        self, uri: str, call_next: Any, *, version: Any = None
    ) -> Any:
        template = await call_next(uri, version=version)
        return self.stamp(template) if template is not None else None

    async def list_prompts(self, prompts: Sequence[Any]) -> Sequence[Any]:
        return [self.stamp(prompt) for prompt in prompts]

    async def get_prompt(
        self, name: str, call_next: Any, *, version: Any = None
    ) -> Any:
        prompt = await call_next(name, version=version)
        return self.stamp(prompt) if prompt is not None else None
