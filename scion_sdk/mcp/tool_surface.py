"""Register a connector's MCP tool surface: one tool per API operation.

The one entry point a connector's server module calls
(SCION-CONNECTOR-CONTROL-R020). Given the connector's API client (``client_cls``
and ``get_client``, plus one ``verbose_targets`` entry per further client),
it registers one typed, annotated tool per client operation through
:func:`scion_sdk.mcp.method_tools.register_method_tools`. A fleet
gateway scales the catalog through lazy ``find`` and load; every tool is
tagged :data:`GATED_TAG` so it is revealed on demand.

Registrars (``tool_registry``, ``tools_module`` or ``registrars``) still run
for tools that are not client-method wrappers, such as KG ingest or GraphQL
tools. A registrar tool that routes an ``action`` string is never dropped: when the
operation tools register, it is split into one typed tool per action
(:mod:`scion_sdk.mcp.action_split`), except actions a per-operation
tool already serves (same name, same client method or same table entry); the
operation tool wins and the decision is in the registration report
(:func:`scion_sdk.mcp.action_split.action_split_report`). The caller
may opt in with ``action_dispatch=True`` to keep it whole for compatibility.
No environment mode selects the surface; ``MCP_TOOL_MODE`` does not exist.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from scion_sdk.config import setting
from scion_sdk.config.instances import ConnectorInstances
from scion_sdk.connector_identity import operation_prefix
from scion_sdk.mcp._tool_surface_actions import _operation_methods, _settle_action_tools
from scion_sdk.mcp._tool_surface_base import (
    ACTION_DISPATCH_TAG,
    GATED_TOOLS_ATTRIBUTE,
    _gate_operations,
    _is_action_dispatch,
    _run_verbose_register,
    _split_registered,
    gated_tool_names,
    registered_tools,
)
from scion_sdk.mcp._tool_surface_sources import (
    _package_root,
    _register_declared_sources,
)
from scion_sdk.mcp.actor_binding import ACTOR_REQUIRED_META
from scion_sdk.mcp.content import install_pending_seed
from scion_sdk.mcp.credential_context import CredentialBinder, bind_credential_context
from scion_sdk.mcp.method_tools import (
    GATED_TAG,
    GRANULAR_TAG,
    register_method_tools,
)

__all__ = [
    "ACTION_DISPATCH_TAG",
    "GATED_TAG",
    "GATED_TOOLS_ATTRIBUTE",
    "GRANULAR_TAG",
    "CondensedEntry",
    "gated_tool_names",
    "operation_prefix",
    "register_action_tools",
    "register_tool_surface",
    "registered_tools",
    "switched_off_registrars",
]

#: ``(tag, toggle_setting, register_fn)`` for one condensed tool registrar.
CondensedEntry = tuple[str, str, Callable[[Any], Any]]

_TOGGLES_ATTRIBUTE = "_condensed_tool_toggles"
_SWITCHED_OFF = "_switched_off_registrars"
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


def switched_off_registrars(
    mcp: Any,
) -> list[tuple[str, Callable[[Any], Any], Mapping[str, str]]]:
    """Each registrar that a setting kept from running, with that setting and prefixes."""
    return list(getattr(mcp, _SWITCHED_OFF, ()))


def _register_condensed(
    mcp: Any,
    entries: list[CondensedEntry],
    prefixes: Mapping[str, str] | None = None,
) -> list[str]:
    toggles: dict[str, str] = getattr(mcp, _TOGGLES_ATTRIBUTE, {})
    gated: set[str] = getattr(mcp, GATED_TOOLS_ATTRIBUTE, set())
    registered_tags: list[str] = []
    for tag, toggle, register_fn in entries:
        if not setting(toggle, True):
            off = (toggle, register_fn, prefixes or {})
            setattr(mcp, _SWITCHED_OFF, [*switched_off_registrars(mcp), off])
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
            toggles[name] = toggle
        gated.update(added)
        registered_tags.append(tag)
    setattr(mcp, _TOGGLES_ATTRIBUTE, toggles)
    setattr(mcp, GATED_TOOLS_ATTRIBUTE, gated)
    return registered_tags


def _register_operations(
    mcp: Any,
    *,
    prefix: str,
    client_cls: type | None,
    get_client: Any,
    manifest: list[dict[str, Any]] | None,
    verbose_targets: list[dict[str, Any]] | None,
    result_coercer: Callable[[Any], Any] | None,
    instances: ConnectorInstances | None = None,
) -> list[str]:
    targets: list[dict[str, Any]] = []
    if client_cls is not None and get_client is not None:
        targets.append(
            {"client_cls": client_cls, "get_client": get_client, "manifest": manifest}
        )
    targets.extend(verbose_targets or [])
    names: list[str] = []
    for target in targets:
        if "client_cls" not in target or "get_client" not in target:
            raise ValueError("a verbose target needs 'client_cls' and 'get_client'")
        names += register_method_tools(
            mcp,
            target["client_cls"],
            target["get_client"],
            prefix=str(target.get("prefix") or prefix),
            manifest=target.get("manifest"),
            result_coercer=target.get("result_coercer", result_coercer),
            instances=instances,
        )
    return names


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
    verbose_targets: list[dict[str, Any]] | None = None,
    verbose_register: Callable[[Any], None] | None = None,
    action_providers: dict[str, Any] | None = None,
    action_dispatch: bool = False,
    result_coercer: Callable[[Any], Any] | None = None,
    package_root: Path | None = None,
    instances: ConnectorInstances | None = None,
    credential_binder: CredentialBinder | None = None,
    actor_required: frozenset[str] = frozenset(),
) -> list[str]:
    """Register one tool per API operation, plus the connector's other tools.

    Operation tools: one per public method of ``client_cls`` (resolved per call
    through ``get_client``) and of each ``verbose_targets`` entry
    (``{client_cls, get_client, prefix?, manifest?, result_coercer?}``), named
    ``<prefix>_<operation>`` where ``prefix`` is ``tool_prefix`` or derived
    from ``service`` (:func:`operation_prefix`). ``manifest`` carries the
    OpenAPI operation entries for ``client_cls``.

    ``credential_binder``, when given, binds the host-granted credential
    binding to each tool call (SCION-CONNECTOR-CONTROL-R035.3).

    ``instances``, when given, advertises an optional ``instance`` argument
    on every operation tool; a named instance resolves its client through the
    connector's :class:`~scion_sdk.config.instances.ConnectorInstances`
    instead of the default client (SCION-CENTRALIZED-CAPABILITIES-R050).

    Registrar tools come from exactly one of ``tool_registry``
    (``[(tag, toggle_setting, fn)]``), ``tools_module`` (every
    ``register_<tag>_tools`` callable on it) or ``registrars``; each runs
    unless its ``<TAG>TOOL`` setting is false. A registrar tool with an
    ``action`` input is an action-dispatch tool: when operation tools
    register it is split into one typed ``<tool>_<action>`` tool per action
    (an action whose split name is an operation tool's name, or that resolves
    to a served client method, is covered by that operation tool and listed
    in the registration report instead of raising),
    or kept whole with a warning when its actions cannot be enumerated;
    ``action_dispatch=True`` keeps it whole, tagged :data:`ACTION_DISPATCH_TAG`. With no client, registrar tools are the whole
    surface. Every tool is tagged :data:`GRANULAR_TAG` and :data:`GATED_TAG`.

    A package that ships ``ontology/ingest_sources.json`` also serves its
    declared sources as the read-only ``<prefix>_ingest_sources`` tool
    (SCION-SOURCE-INGEST-R004.21). ``package_root`` names that package; it
    defaults to the top-level package of ``client_cls`` or ``tools_module``.

    ``verbose_register``, when given, runs last (SCION-CONNECTOR-CONTROL-R032)
    and must not replace a registered name. ``action_providers`` is accepted
    and ignored.

    Returns:
        The registrar tags that registered.

    Raises:
        ValueError: a registrar entry is malformed, or two different tools
            (neither a covered split) share a name.
    """
    del action_providers
    if credential_binder is not None:
        bind_credential_context(mcp, credential_binder)
    tags = _register_condensed(
        mcp, _condensed_entries(tool_registry, tools_module, registrars)
    )
    has_client = (client_cls is not None and get_client is not None) or bool(
        verbose_targets
    )
    prefix = operation_prefix(service, tool_prefix)
    if has_client:
        # Split action-routed tools first so an operation may reuse a name.
        _settle_action_tools(
            mcp,
            clients=_operation_methods(
                prefix=prefix,
                client_cls=client_cls,
                get_client=get_client,
                manifest=manifest,
                verbose_targets=verbose_targets,
            ),
            keep=action_dispatch,
        )
    operations = _register_operations(
        mcp,
        prefix=prefix,
        client_cls=client_cls,
        get_client=get_client,
        manifest=manifest,
        verbose_targets=verbose_targets,
        result_coercer=result_coercer,
        instances=instances,
    )
    _gate_operations(mcp, operations)
    _register_declared_sources(
        mcp, prefix, package_root or _package_root(client_cls or tools_module)
    )
    if verbose_register is not None:
        _run_verbose_register(mcp, verbose_register)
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


def register_action_tools(
    mcp: Any,
    entries: Sequence[CondensedEntry],
    *,
    prefixes: Mapping[str, str] | None = None,
) -> list[str]:
    """Run action-routed registrars and serve each action as its own typed tool.

    Each ``(tag, toggle_setting, registrar)`` entry runs unless its setting is
    false (SCION-CONNECTOR-CONTROL-R019.2). Every tool it adds that routes an
    ``action`` input is split into ``<prefix>_<action>`` tools, with or without
    an operation client; ``prefixes`` maps a routed tool name to its prefix,
    which defaults to the tool name. A split name already served is covered
    by that tool, not registered twice. Tools without an ``action`` input stay
    as registered.

    Returns:
        The tags that registered.
    """
    before = set(registered_tools(mcp))
    tags = _register_condensed(mcp, list(entries), prefixes)
    for name, tool in list(registered_tools(mcp).items()):
        if name in before or not _is_action_dispatch(tool):
            continue
        _split_registered(
            mcp, name, tool, operations={}, prefix=(prefixes or {}).get(name)
        )
    return tags
