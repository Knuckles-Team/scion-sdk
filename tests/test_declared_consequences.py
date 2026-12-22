"""A connector states what the calls of a tool can lead to."""

import json
import sys
import types
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.artifacts.tools import ToolArtifactKind
from scion_sdk.mcp.declared_effects import (
    CONSEQUENCE_VALUES,
    CONSEQUENCES_META_KEY,
    DeclareToolEffects,
    declared_consequences,
)
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R974")


def _table(monkeypatch: pytest.MonkeyPatch, table: dict[str, Any]) -> None:
    module = types.ModuleType("shop.connector_contracts")
    module.CONSEQUENCES = table  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "shop", types.ModuleType("shop"))
    monkeypatch.setitem(sys.modules, "shop.connector_contracts", module)


def test_the_table_takes_only_names_of_the_closed_set(monkeypatch):
    _table(monkeypatch, {"a": [], "b": ["money", "delete"]})
    assert declared_consequences("shop") == {"a": [], "b": ["delete", "money"]}
    assert len(CONSEQUENCE_VALUES) == 10
    for bad in ("money", ["teleport"], [{"money": {"unless": "x"}}]):
        _table(monkeypatch, {"a": bad})
        with pytest.raises(ValueError, match="CONSEQUENCES"):
            declared_consequences("shop")


async def test_the_list_is_served_and_packed_and_absent_stays_unknown(monkeypatch):
    _table(monkeypatch, {"note": [], "mail": ["outsiders"]})
    mcp: FastMCP[Any] = FastMCP("shop")

    @mcp.tool
    async def note() -> str:
        return "note"

    @mcp.tool
    async def mail() -> str:
        return "sent"

    @mcp.tool
    async def other() -> str:
        return "other"

    mcp.add_transform(DeclareToolEffects(package="shop"))
    async with Client(mcp) as client:
        served = {tool.name: tool.meta or {} for tool in await client.list_tools()}
    assert served["note"][CONSEQUENCES_META_KEY] == []
    assert CONSEQUENCES_META_KEY not in served["other"]
    async with McpTransport().session(TransportEndpoint(in_process=mcp)) as session:
        server = await session.server_identity()
        packed = {
            entry.name: json.loads(entry.body)
            for entry in await ToolArtifactKind().list_entries(session, server)
        }
    assert packed["note"]["consequences"] == []
    assert packed["mail"]["consequences"] == ["outsiders"]
    assert "consequences" not in packed["other"]
