"""``python -m scion_sdk.fixtures.fleet list | serve <role>``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from importlib import metadata
from typing import Any

from scion_sdk.fixtures.fleet import FLEET_ROOT, load_descriptor, profile_roles

#: The distribution the bundled profiles ship in (SCION-CONNECTOR-CONTROL-R932.1).
_DISTRIBUTION = "scion-sdk"


def _annotations(effect: str | None) -> Any:
    """What the recording states of a tool; without a statement a host has to ask."""
    from mcp.types import ToolAnnotations

    if effect is None:
        return None
    return ToolAnnotations(
        read_only_hint=effect == "read", destructive_hint=effect == "destructive"
    )


def build_server(role: str, port: int) -> tuple[Any, Any]:
    """The fixture-mode server of one profile, bound to loopback."""
    from fastmcp.tools import Tool, ToolResult

    from scion_sdk.mcp.content import ConnectorContent
    from scion_sdk.mcp.fixture_mode import EVENTS_TOOL, FIXTURE_DIRECTORY, FixtureStore
    from scion_sdk.mcp.server import create_mcp_server

    descriptor = load_descriptor(role)
    root = FLEET_ROOT / role
    version = metadata.version(_DISTRIBUTION)
    content = ConnectorContent(
        connector=descriptor["server"],
        package_root=root,
        package_version=version,
        distribution=_DISTRIBUTION,
    )
    args, mcp, middlewares = create_mcp_server(
        descriptor["server"],
        version=version,
        command_args=[
            "--fixture-mode",
            "--auth-type",
            "none",
            "--transport",
            "streamable-http",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        content=content,
    )

    class _Recorded(Tool):
        """A declared tool whose answer comes from the fixture dispatcher."""

        async def run(self, arguments: dict[str, Any]) -> ToolResult:
            raise RuntimeError("fixture tools are answered by the dispatcher")

    store = FixtureStore.load(root / FIXTURE_DIRECTORY)
    names = sorted({tool for tool, _digest in store.recorded()} - {EVENTS_TOOL})
    for name in names:
        mcp.add_tool(
            _Recorded(
                name=name,
                description=f"Recorded answer of {name} for the {role} profile.",
                parameters={"type": "object", "additionalProperties": True},
                annotations=_annotations(store.effects.get(name)),
                meta={"effect": store.effects.get(name)}
                if store.effects.get(name)
                else None,
            )
        )
    for middleware in middlewares:
        mcp.add_middleware(middleware)
    return args, mcp


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scion_sdk.fixtures.fleet")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="print the profile names")
    serve = commands.add_parser("serve", help="serve one profile on loopback")
    serve.add_argument("role")
    serve.add_argument("--port", type=int, default=8000)
    parsed = parser.parse_args(argv)
    if parsed.command == "list":
        print("\n".join(profile_roles()))
        return 0
    if parsed.role not in profile_roles():
        print(f"unknown profile: {parsed.role}", file=sys.stderr)
        return 2
    args, mcp = build_server(parsed.role, parsed.port)
    mcp.run(transport=args.transport, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
