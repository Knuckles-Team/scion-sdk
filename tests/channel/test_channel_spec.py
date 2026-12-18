"""Channel declarations travel in the handshake beside the scope registry (R945.1)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import ValidationError

from scion_sdk.channel.spec import ChannelSpec, declare_channel
from scion_sdk.manifest.resource_descriptor import RESOURCES_URI
from scion_sdk.mcp.declaration_resource import register_live_declaration
from scion_sdk.mcp.descriptors import (
    OperationDescriptor,
    ScopeRegistryEntry,
    register_operation_descriptors,
)

MIB = 1 << 20
READ = OperationDescriptor(
    scope="workspace.read",
    stability="stable",
    idempotency="natural",
    replay_class="pure",
    audited=False,
    mutates=False,
)
SCOPES = [
    ScopeRegistryEntry(scope="workspace.read", **{"class": "user"}, owner="host"),
    ScopeRegistryEntry(scope="workspace.terminal", **{"class": "domain"}, owner="host"),
]


def _server(*, scopes: bool = True) -> FastMCP[Any]:
    mcp: FastMCP[Any] = FastMCP("channels")

    @mcp.tool
    def ping() -> str:
        return "pong"

    if scopes:
        register_operation_descriptors(mcp, {"ping": READ}, SCOPES)
    register_live_declaration(mcp, "channels")
    return mcp


def _spec(**fields: Any) -> ChannelSpec:
    base: dict[str, Any] = {
        "kind": "watch",
        "direction": "host_to_client",
        "framing": "json",
        "secret_bearing": False,
        "required_scope": "workspace.read",
    }
    return ChannelSpec(**{**base, **fields})


async def _body(mcp: FastMCP[Any]) -> dict[str, Any]:
    async with Client(mcp) as client:
        contents = await client.read_resource(RESOURCES_URI)
    return json.loads(contents[0].text)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
async def test_declared_channels_appear_in_the_handshake_beside_the_scope_registry() -> (
    None
):
    mcp = _server()
    declare_channel(mcp, _spec())
    declare_channel(
        mcp,
        _spec(
            kind="terminal",
            direction="both",
            framing="text",
            secret_bearing=True,
            required_scope="workspace.terminal",
            idle_timeout_s=300,
        ),
    )
    body = await _body(mcp)
    scopes = {entry["scope"] for entry in body["scopes"]}
    assert [c["kind"] for c in body["channels"]] == ["terminal", "watch"]
    assert {c["required_scope"] for c in body["channels"]} <= scopes
    watch = body["channels"][1]
    assert watch == {
        "kind": "watch",
        "direction": "host_to_client",
        "framing": "json",
        "max_message_bytes": MIB,
        "resumable": True,
        "replay_bytes": MIB,
        "idle_timeout_s": 60,
        "secret_bearing": False,
        "required_scope": "workspace.read",
        "open_params": [],
    }
    assert body["channels"][0]["idle_timeout_s"] == 300


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
@pytest.mark.parametrize(
    "fields",
    [
        {"max_message_bytes": 9 * MIB},
        {"replay_bytes": 17 * MIB},
        {"idle_timeout_s": 3601},
    ],
)
def test_a_bound_above_its_ceiling_stops_the_build(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _spec(**fields)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
def test_secret_bearing_is_required_and_true_for_the_secret_kinds() -> None:
    with pytest.raises(ValidationError):
        ChannelSpec(
            kind="watch",
            direction="both",
            framing="json",
            required_scope="workspace.read",
        )  # type: ignore[call-arg]
    for kind in ("terminal", "lsp", "dap", "task"):
        with pytest.raises(ValidationError):
            _spec(kind=kind, secret_bearing=False)
        assert _spec(kind=kind, secret_bearing=True).secret_bearing


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
def test_an_unregistered_scope_or_a_missing_registry_stops_the_build() -> None:
    mcp = _server()
    with pytest.raises(ValueError, match="scope registry lacks"):
        declare_channel(mcp, _spec(required_scope="nope"))
    with pytest.raises(ValueError, match="register the scope registry"):
        declare_channel(_server(scopes=False), _spec())
    declare_channel(mcp, _spec())
    with pytest.raises(ValueError, match="already declared"):
        declare_channel(mcp, _spec())


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
async def test_a_connector_without_channels_serves_no_channels_key() -> None:
    assert "channels" not in await _body(_server())


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
def test_the_open_params_schema_is_closed_and_bounded_at_build() -> None:
    from scion_sdk.channel.spec import OpenParam

    ok = _spec(open_params=[OpenParam(name="room", type="string", max_length=8)])
    assert ok.model_dump(mode="json")["open_params"][0]["name"] == "room"
    for bad in (
        {"name": "Bad-Name", "type": "string"},
        {"name": "a", "type": "string", "maximum": 3},
        {"name": "a", "type": "integer", "max_length": 3},
        {"name": "a", "type": "boolean", "minimum": 0},
        {"name": "a", "type": "string", "max_length": 5000},
        {"name": "a", "type": "float"},
    ):
        with pytest.raises(ValidationError):
            OpenParam(**bad)
    twice = OpenParam(name="a", type="boolean")
    with pytest.raises(ValidationError):
        _spec(open_params=[twice, twice])


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R945.1")
def test_a_registered_section_is_served_only_when_non_empty() -> None:
    from scion_sdk.mcp.descriptors import (
        declaration_sections,
        register_declaration_section,
    )

    mcp = _server()
    register_declaration_section(mcp, "empty", lambda _mcp: [])
    register_declaration_section(mcp, "full", lambda _mcp: ["x"])
    assert declaration_sections(mcp) == {"full": ["x"]}
