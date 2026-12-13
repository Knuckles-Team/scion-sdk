"""Register a connector's MCP tool surface: one condensed tool per resource.

The one entry point a connector's server module calls
(SCION-CONNECTOR-CONTROL-R940). Given the connector's API client (``client_cls``
and ``get_client``), it registers the condensed surface — one tool per resource
with a ``method`` parameter, generated deterministically from the client's
operations by :func:`scion_sdk.mcp.condensed_surface.register_condensed_surface`.
A fleet gateway scales the catalog through lazy ``find`` and load; every tool
is tagged :data:`GATED_TAG` so it is revealed on demand.

Registrars (``tool_registry``, ``tools_module`` or ``registrars``) still run
for tools that are not generated from the client: KG ingest tools, GraphQL
tools and hand-written action-routed tools. A registrar tool is preserved
exactly as registered — the condensed surface never splits or renames a
hand-written tool (SCION-CONNECTOR-CONTROL-R940.5). No environment mode
selects the surface; ``MCP_TOOL_MODE`` does not exist (R940.6).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from mcp.types import ToolAnnotations

from scion_sdk.config import setting
from scion_sdk.config.instances import ConnectorInstances
from scion_sdk.connector_identity import operation_prefix
from scion_sdk.mcp._tool_surface_base import (
    GATED_TOOLS_ATTRIBUTE,
    _gate_operations,
    gated_tool_names,
    registered_tools,
)
from scion_sdk.mcp._tool_surface_sources import (
    _package_root,
    _register_declared_sources,
)
from scion_sdk.mcp.actor_binding import ACTOR_REQUIRED_META
from scion_sdk.mcp.condensed_surface import (
    GATED_TAG,
    GRANULAR_TAG,
    register_condensed_surface,
)
from scion_sdk.mcp.content import install_pending_seed
from scion_sdk.mcp.credential_context import CredentialBinder, bind_credential_context
from scion_sdk.mcp.destructive import declared_destructive_actions

__all__ = [
    "GATED_TAG",
    "GATED_TOOLS_ATTRIBUTE",
    "GRANULAR_TAG",
    "CondensedEntry",
    "gated_tool_names",
    "operation_prefix",
    "register_action_tools",
    "register_tool_surface",
    "registered_tools",
]

#: ``(tag, toggle_setting, register_fn)`` for one tool registrar entry.
CondensedEntry = tuple[str, str, Callable[[Any], Any]]

_TOGGLES_ATTRIBUTE = "_condensed_tool_toggles"
_REGISTRAR_NAME = re.compile(r"register_(.+)_tools")


def _entry(item: Any) -> CondensedEntry:
    if isinstance(item, tuple | list):
        if len(item) != 3 or not callable(item[2]):
            raise ValueError(
                "a registrar entry must be (tag, toggle_setting, register_fn)"
            )
        return str(item[0]), str(item[1]), item[2]
    if not callable(item):
        raise ValueError("a registrar must be callable or a (tag, setting, fn) entry")
    match = _REGISTRAR_NAME.fullmatch(getattr(item, "__name__", ""))
    tag = match.group(1) if match else str(getattr(item, "__name__", "tools"))
    return tag, f"{tag.upper()}TOOL", item


def _condensed_entries(
    tool_registry: list[Any] | None, tools_module: Any, registrars: list[Any] | None
) -> list[CondensedEntry]:
    if tool_registry:
        return [_entry(item) for item in tool_registry]
    if tools_module is None:
        return [_entry(item) for item in registrars or []]
    return [
        _entry(getattr(tools_module, name))
        for name in sorted(vars(tools_module))
        if _REGISTRAR_NAME.fullmatch(name)
        and name != "register_tool_surface"
        and callable(getattr(tools_module, name))
    ]


def _stamp_declaration(tool: Any) -> None:
    """The destructive declaration becomes the tool's ``destructiveHint``.

    A preserved hand-written tool keeps its registered name, schema and
    routing (R940.5); the stamp only carries the safety annotation the
    gateway reads (R930).
    """
    annotations = tool.annotations
    tool.annotations = (
        ToolAnnotations(destructive_hint=True)
        if annotations is None
        else annotations.model_copy(update={"destructive_hint": True})
    )


def _register_condensed(mcp: Any, entries: list[CondensedEntry]) -> list[str]:
    toggles: dict[str, str] = getattr(mcp, _TOGGLES_ATTRIBUTE, {})
    gated: set[str] = getattr(mcp, GATED_TOOLS_ATTRIBUTE, set())
    registered_tags: list[str] = []
    for tag, toggle, register_fn in entries:
        if not setting(toggle, True):
            continue
        before = set(registered_tools(mcp))
        register_fn(mcp)
        added = {
            name: tool
            for name, tool in registered_tools(mcp).items()
            if name not in before
        }
        for name, tool in added.items():
            tool.tags.update({tag, GRANULAR_TAG, GATED_TAG})
            fn = getattr(tool, "fn", None)
            if fn is not None and declared_destructive_actions(fn):
                _stamp_declaration(tool)
            toggles[name] = toggle
        gated.update(added)
        registered_tags.append(tag)
    setattr(mcp, _TOGGLES_ATTRIBUTE, toggles)
    setattr(mcp, GATED_TOOLS_ATTRIBUTE, gated)
    return registered_tags


def register_tool_surface(
    mcp: Any,
    *,
    service: str,
    client_cls: type | None = None,
    get_client: Any = None,
    tool_registry: list[Any] | None = None,
    tools_module: Any = None,
    registrars: list[Any] | None = None,
    manifest: list[dict[str, Any]] | None = None,
    tool_prefix: str | None = None,
    result_coercer: Callable[[Any], Any] | None = None,
    package_root: Path | None = None,
    instances: ConnectorInstances | None = None,
    credential_binder: CredentialBinder | None = None,
    actor_required: frozenset[str] = frozenset(),
) -> list[str]:
    """Register the condensed surface plus the connector's other tools.

    The condensed surface: one tool per resource with a ``method`` parameter,
    generated from the public methods of ``client_cls`` (resolved per call
    through ``get_client``) and named ``<prefix>_<resource>`` where ``prefix``
    is ``tool_prefix`` or derived from ``service`` (:func:`operation_prefix`).
    ``manifest`` carries the operation entries for ``client_cls``. The served
    server carries the surface census (:func:`scion_sdk.mcp.condensed_surface
    .condensed_census`).

    ``credential_binder``, when given, binds the host-granted credential
    binding to each tool call (SCION-CONNECTOR-CONTROL-R035.3).

    ``instances``, when given, advertises an optional ``instance`` argument
    on every generated tool; a named instance resolves its client through the
    connector's :class:`~scion_sdk.config.instances.ConnectorInstances`
    instead of the default client (SCION-CENTRALIZED-CAPABILITIES-R050).

    Registrar tools come from exactly one of ``tool_registry``
    (``[(tag, toggle_setting, fn)]``), ``tools_module`` (every
    ``register_<tag>_tools`` callable on it) or ``registrars``; each runs
    unless its ``<TAG>TOOL`` setting is false, and each tool it registers is
    preserved exactly as registered. With no client, registrar tools are the
    whole surface. Every generated tool is tagged :data:`GRANULAR_TAG` and
    :data:`GATED_TAG`.

    A package that ships ``ontology/ingest_sources.json`` also serves its
    declared sources as the read-only ``<prefix>_ingest_sources`` tool
    (SCION-SOURCE-INGEST-R004.21). ``package_root`` names that package; it
    defaults to the top-level package of ``client_cls`` or ``tools_module``.

    Returns:
        The registrar tags that registered.

    Raises:
        ValueError: a registrar entry is malformed, an operation's path is
            unknown (``CONNECTOR_OPERATION_PATH_MISSING``), the census finds
            a duplicate or uncovered operation (``SURFACE_REACHABILITY``), or
            two tools share a name.
    """
    if credential_binder is not None:
        bind_credential_context(mcp, credential_binder)
    tags = _register_condensed(
        mcp, _condensed_entries(tool_registry, tools_module, registrars)
    )
    prefix = operation_prefix(service, tool_prefix)
    operations: list[str] = []
    if client_cls is not None and get_client is not None:
        operations = register_condensed_surface(
            mcp,
            client_cls=client_cls,
            get_client=get_client,
            prefix=prefix,
            manifest=manifest,
            result_coercer=result_coercer,
            instances=instances,
        )
    _gate_operations(mcp, operations)
    _register_declared_sources(
        mcp, prefix, package_root or _package_root(client_cls or tools_module)
    )
    _mark_actor_required(mcp, actor_required)
    install_pending_seed(mcp)
    return tags


def _mark_actor_required(mcp: Any, names: frozenset[str]) -> None:
    """Set the actor-required ``_meta`` key on each named tool (R902.1)."""
    if not names:
        return
    tools = registered_tools(mcp)
    unknown = sorted(names - set(tools))
    if unknown:
        raise ValueError(f"actor_required names unregistered tools: {unknown}")
    for name in names:
        tool = tools[name]
        tool.meta = {**(tool.meta or {}), ACTOR_REQUIRED_META: True}


def register_action_tools(mcp: Any, entries: Sequence[CondensedEntry]) -> list[str]:
    """Run action-routed registrars and serve their tools exactly as registered.

    Each ``(tag, toggle_setting, registrar)`` entry runs unless its setting is
    false (SCION-CONNECTOR-CONTROL-R019.2). The condensed surface never splits
    or renames a hand-written tool (SCION-CONNECTOR-CONTROL-R940.5).

    Returns:
        The tags that registered.
    """
    return _register_condensed(mcp, list(entries))
