"""Build and serve the FastMCP server of a declared connector."""

from __future__ import annotations

import gc
import importlib
import importlib.util
import sys
from dataclasses import replace
from types import ModuleType
from typing import TYPE_CHECKING, Any

from scion_sdk.connector._decl import ResolvedConnector, resolve_connector
from scion_sdk.connector_hooks import (
    RegistrationContext,
    serve_readiness,
    serve_routes,
)
from scion_sdk.connector_identity import ConnectorIdentityError

if TYPE_CHECKING:
    from fastmcp import FastMCP


def _tools_module(resolved: ResolvedConnector) -> ModuleType | None:
    if resolved.connector.tool_registry:
        return None
    tools = resolved.connector.tools
    if isinstance(tools, ModuleType):
        return tools
    if isinstance(tools, str):
        return importlib.import_module(tools)
    name = f"{resolved.package}.tools"
    try:
        found = importlib.util.find_spec(name)
    except ModuleNotFoundError:
        found = None
    return importlib.import_module(name) if found else None


def build_server(
    package: str,
    *,
    command_args: list[str] | None = None,
    get_client: Any = None,
) -> tuple[Any, Any]:
    """Build the connector's FastMCP server; return ``(args, mcp)``.

    ``get_client`` stands in for the declared client factory of every tool
    source; the conformance kit uses it so that no backend is called.

    Raises:
        SystemExit: on ``--help``, a bad flag value or unsafe exposure.
    """
    from scion_sdk.config import load_config
    from scion_sdk.mcp.content import ConnectorContent
    from scion_sdk.mcp.parser import TRANSPORTS
    from scion_sdk.mcp.server import create_mcp_server
    from scion_sdk.mcp.tool_surface import (
        register_action_tools,
        register_tool_surface,
    )

    load_config()
    resolved = resolve_connector(package)
    connector = resolved.connector
    if get_client is not None:
        targets = [
            {**target, "get_client": get_client} for target in connector.verbose_targets
        ]
        # A connector with no client of its own, such as a wrapper, declares none.
        own = None if connector.get_client is None else get_client
        connector = replace(connector, get_client=own, verbose_targets=tuple(targets))
        resolved = replace(resolved, connector=connector)
    args, mcp, middlewares = create_mcp_server(
        resolved.name,
        version=resolved.version,
        instructions=connector.instructions,
        command_args=command_args,
        transport_choices=tuple(connector.transports or TRANSPORTS),
        content=ConnectorContent(
            connector=resolved.name,
            package_root=resolved.dirs.content,
            package_version=resolved.version,
        ),
    )
    for tool in connector.inline_tools:
        mcp.add_tool(tool)
    register_tool_surface(
        mcp,
        service=resolved.name,
        client_cls=connector.api,
        get_client=connector.get_client,
        tool_registry=list(connector.tool_registry) or None,
        tools_module=_tools_module(resolved),
        package_root=resolved.dirs.root,
        tool_prefix=connector.tool_prefix,
        verbose_targets=list(connector.verbose_targets) or None,
        verbose_register=connector.verbose_register,
        result_coercer=connector.result_coercer,
        action_dispatch=connector.action_dispatch,
    )
    if connector.action_tools:
        register_action_tools(
            mcp, connector.action_tools, prefixes=connector.action_prefixes
        )
    _serve_hooks(mcp, args, resolved)
    for middleware in middlewares:
        mcp.add_middleware(middleware)
    from scion_sdk.mcp.plain_fields import declared_plain_fields
    from scion_sdk.mcp.plain_types import declared_plain_types
    from scion_sdk.mcp.secret_redaction import install as install_secret_redaction

    install_secret_redaction(
        mcp,
        max_answer_bytes=connector.max_answer_bytes,
        plain_fields=declared_plain_fields(resolved.package),
        plain_types=declared_plain_types(resolved.package),
    )
    from scion_sdk.mcp.content import finish_seed
    from scion_sdk.mcp.declared_effects import check_money_tools

    check_money_tools(mcp)
    from scion_sdk.mcp.self_approval import check_self_approvals

    check_self_approvals(mcp)
    from scion_sdk.mcp.declared_names import check_declared_names

    check_declared_names(mcp)
    # Everything is registered: late tools count, and so does every failure.
    finish_seed(mcp)
    return args, mcp


def _serve_hooks(mcp: FastMCP[Any], args: Any, resolved: ResolvedConnector) -> None:
    from scion_sdk.client_building import build_dependencies_beside_the_loop
    from scion_sdk.mcp.declared_effects import without_a_false_read
    from scion_sdk.mcp.tool_surface import registered_tools

    connector = resolved.connector
    context = RegistrationContext(
        server=mcp,
        name=resolved.name,
        version=resolved.version,
        settings=args,
        client_factory=connector.get_client,
        auth=mcp.auth,
    )
    for register in connector.extra_registrations:
        register(context)
    # The pack and the checks read the registered tools, not the served list.
    tools = registered_tools(mcp).values()
    for tool in tools:
        settled = without_a_false_read(tool)
        tool.annotations, tool.meta = settled.annotations, settled.meta
    build_dependencies_beside_the_loop(tools, resolved.package)
    serve_routes(mcp, connector.routes)
    registry = _attach_upstreams(mcp, connector, args)
    if connector.readiness is not None:
        probe = connector.readiness
        if registry is not None:
            from scion_sdk.mcp.upstreams.health import compose_readiness

            probe = compose_readiness(connector.readiness, registry)
        serve_readiness(mcp, probe)


def _attach_upstreams(mcp: FastMCP[Any], connector: Any, args: Any) -> Any:
    """The upstream registry of the serve path; ``None`` when the connector pays nothing."""
    from scion_sdk.config import setting

    if not connector.upstreams and not setting("SCION_UPSTREAMS_FILE"):
        return None
    from scion_sdk.mcp.upstreams.loader import attach_upstreams

    return attach_upstreams(
        mcp, connector.upstreams, contract=connector.ingest_contract
    )


def _calling_package() -> str:
    frame: Any = sys._getframe(2)
    while frame is not None:
        module = str(frame.f_globals.get("__name__", ""))
        if module == "__main__":
            module = str(frame.f_globals.get("__package__") or "")
        if module and module.split(".", 1)[0] != "scion_sdk":
            return module.split(".", 1)[0]
        frame = frame.f_back
    raise ConnectorIdentityError("run() cannot infer the connector package; pass it")


def run(package: str | None = None, *, command_args: list[str] | None = None) -> None:
    """Serve the connector declared by ``package`` until the transport ends.

    ``package`` defaults to the package of the caller, so ``python -m <pkg>``
    is ``from scion_sdk import run; run()``.
    """
    name = package or _calling_package()
    args, mcp = build_server(name, command_args=command_args)
    resolved = resolve_connector(name)
    print(f"{resolved.name} MCP v{resolved.version}", file=sys.stderr)
    print("\nStarting MCP Server", file=sys.stderr)
    print(f"  Transport: {args.transport.upper()}", file=sys.stderr)
    print(f"  Auth: {args.auth_type}", file=sys.stderr)
    # What the start made lives as long as the process: no later collection reads it.
    gc.freeze()
    if args.transport == "stdio":
        mcp.run(transport="stdio")
    elif args.transport in ("streamable-http", "sse"):
        mcp.run(transport=args.transport, host=args.host, port=args.port)
    else:
        print(f"Invalid transport: {args.transport}", file=sys.stderr)
        raise SystemExit(1)
