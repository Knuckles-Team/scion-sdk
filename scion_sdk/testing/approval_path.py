"""The approval path of a connector's own server, over HTTP (SCION-CONNECTOR-CONTROL-R980).

The server is the one ``build_server`` gives, with every middleware; only the
clients are replaced by a recorder, however the connector registers its operations,
and the process is held back from every backend (``no_backend``). It is served on
loopback and called by a real MCP client: a read runs without a question, a
destructive call without an approval is refused as structured data before it
runs, with a redeemed approval it runs once, and the same approval is refused
again.

The destructive call is one of the connector's own method tools. It passes
``confirm=true`` with the approval: an approval does not answer the tool's own
confirmation question.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import Any

from scion_sdk.connector import ResolvedConnector
from scion_sdk.testing.no_backend import clients_are_replaceable

__all__ = ["check_approval_path"]

_DUMMY = {"string": "x", "integer": 1, "number": 1, "boolean": True, "array": []}
_START_SECONDS = 30.0


class _Recorder:
    """Stands in for the client class: it records each method and answers ``{}``."""

    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    def __getattr__(self, name: str) -> Any:
        def method(*args: Any, **kwargs: Any) -> dict[str, Any]:
            self._calls.append(name)
            return {}

        return method


class _NoValueError(Exception):
    """No finite value fits the argument: its model always needs one of its own kind."""


def _value(
    spec: dict[str, Any], named: dict[str, Any], above: frozenset[str] = frozenset()
) -> Any:
    """A value that ``spec`` accepts, through its references and its choices.

    ``above`` holds the references that are already open on the way down.
    """
    if "$ref" in spec:
        name = spec["$ref"].rpartition("/")[2]
        if name in above:
            raise _NoValueError(name)
        return _value(named[name], named, above | {name})
    if spec.get("enum"):
        return spec["enum"][0]
    if "const" in spec:
        return spec["const"]
    if forms := spec.get("anyOf") or spec.get("oneOf"):
        for form in sorted(forms, key=lambda form: form.get("type") == "null"):
            with suppress(_NoValueError):
                return _value(form, named, above)
        raise _NoValueError
    if spec.get("type") == "null":
        return None
    if spec.get("type") == "object":
        fields = spec.get("properties", {})
        return {
            name: _value(fields.get(name, {}), named, above)
            for name in spec.get("required", [])
        }
    return _DUMMY.get(str(spec.get("type")), {})


def _callable(tool: Any) -> bool:
    try:
        _arguments(tool)
    except _NoValueError:
        return False
    return True


def _arguments(tool: Any) -> dict[str, Any]:
    """A value for every required argument, and the confirmation when there is one."""
    schema = tool.parameters
    properties = schema.get("properties", {})
    values = {}
    for name in schema.get("required", []):
        values[name] = _value(properties.get(name, {}), schema.get("$defs", {}))
    if "confirm" in properties:
        values["confirm"] = True
    return values


def _method_tool(tools: list[Any], destructive: bool) -> Any | None:
    """The method tool of that class that needs the fewest arguments.

    Raises:
        AssertionError: the connector put its own code around each of them, so the
            client cannot be replaced for certain and nothing may be called, or no
            argument fits any of them.
    """
    found = [
        tool
        for tool in tools
        if getattr(getattr(tool, "fn", None), "__scion_method__", None)
        and getattr(tool.fn, "__scion_effect_by_call__", None) is None
        and tool.annotations is not None
        and bool(
            tool.annotations.destructive_hint
            if destructive
            else tool.annotations.read_only_hint
        )
    ]
    safe = [tool for tool in found if clients_are_replaceable(tool.fn)]
    _require(
        safe or not found,
        f"{', '.join(sorted(tool.name for tool in found)[:3])}: the connector wraps "
        "its operation tools, so their client cannot be replaced; nothing was called",
    )
    fit = [tool for tool in safe if _callable(tool)]
    _require(
        fit or not safe,
        f"{', '.join(sorted(tool.name for tool in safe)[:3])}: a required argument "
        "always needs another one of its own kind, so no call can be made",
    )
    return min(
        fit,
        key=lambda tool: (len(tool.parameters.get("required", [])), tool.name),
        default=None,
    )


@contextmanager
def _served(mcp: Any) -> Iterator[str]:
    """Serve ``mcp`` on an ephemeral loopback port from a thread; yield its URL."""
    import uvicorn

    server = uvicorn.Server(
        # Another event loop would connect in native code, which no check hears.
        uvicorn.Config(
            mcp.http_app(),
            host="127.0.0.1",
            port=0,
            log_level="error",
            loop="asyncio",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + _START_SECONDS
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("the connector server did not start")
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        thread.join(_START_SECONDS)


def _require(held: object, message: object) -> None:
    """Fail the check with ``message``; it holds under an optimised interpreter."""
    if not held:
        raise AssertionError(message)


async def _call(client: Any, name: str, arguments: Any, meta: Any = None) -> str:
    """Call a tool of the recorded server; returns what it answered.

    The recorder's ``{}`` does not fit an output schema with required fields, and
    the MCP client raises for that after the server has answered. The answer is
    not what this check judges: the recorded calls are.
    """
    try:
        result = await client.call_tool(
            name, arguments, meta=meta, raise_on_error=False
        )
    except RuntimeError as unfit:
        return str(unfit)
    return str(result.content)


async def _walk(url: str, read: Any, destructive: Any, calls: list[str]) -> None:
    from fastmcp import Client
    from mcp.shared.exceptions import MCPError

    from scion_sdk.identity import SYSTEM_ACTOR
    from scion_sdk.mcp.call_context import APPROVAL_META_KEY
    from scion_sdk.testing.approval import issue_approval

    async def refusal(client: Any, name: str, arguments: Any, meta: Any) -> Any:
        try:
            answer = await _call(client, name, arguments, meta)
        except MCPError as refused:
            return refused.error.data
        raise AssertionError(f"{name} was not refused: {answer}")

    async with Client(url) as client:
        if read is not None:
            await _call(client, read.name, _arguments(read))
            _require(
                calls == [read.fn.__scion_method__],
                f"{read.name}, a read, did not run without a question",
            )
            calls.clear()
        if destructive is None:
            return
        name, arguments = destructive.name, _arguments(destructive)
        data = await refusal(client, name, arguments, None)
        _require(data["reason"] == "approval_required", data)
        _require(data["effect"] == "destructive", data)
        _require(data["stage"] == "before_effect", data)
        _require(calls == [], f"{name} ran without an approval")
        # A server that asks for no token runs the call as the system actor.
        approved = issue_approval(name, arguments, caller=SYSTEM_ACTOR.actor_id)
        meta = {APPROVAL_META_KEY: approved}
        await _call(client, name, arguments, meta)
        _require(
            calls == [destructive.fn.__scion_method__],
            f"{name} did not run once with its approval: {calls}",
        )
        data = await refusal(client, name, arguments, meta)
        _require(data["reason"] == "approval_spent", data)
        _require(len(calls) == 1, f"{name} ran again on a spent approval")


def check_approval_path(resolved: ResolvedConnector) -> None:
    """A read asks nothing; a destructive call runs once under its approval."""
    # The plugin that imports this module also loads in an install without a server.
    from scion_sdk.mcp.client_stand_in import replaced_clients

    calls: list[str] = []

    def recorder() -> _Recorder:
        return _Recorder(calls)

    with replaced_clients(recorder):
        _check(resolved.package, recorder, calls)


def _check(package: str, recorder: Any, calls: list[str]) -> None:
    from scion_sdk.connector import build_server
    from scion_sdk.testing.approval import installed_approval_verifier

    _, mcp = build_server(
        package,
        command_args=[
            "--transport",
            "streamable-http",
            "--auth-type",
            "none",
            "--host",
            "127.0.0.1",
        ],
        get_client=recorder,
    )
    tools = list(asyncio.run(mcp.list_tools(run_middleware=False)))
    read = _method_tool(tools, destructive=False)
    destructive = _method_tool(tools, destructive=True)
    if read is None and destructive is None:
        return
    with installed_approval_verifier(), _served(mcp) as url:
        asyncio.run(_walk(url, read, destructive, calls))
