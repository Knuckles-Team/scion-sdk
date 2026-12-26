"""What a tool is known to do, and its labels (R045.8.1, R974.1)."""

from __future__ import annotations

import json
import sys
from types import ModuleType
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.artifacts.tools import _tool_entry
from scion_sdk.contracts import ServerIdentity
from scion_sdk.mcp.call_context import ToolContextMiddleware
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.mcp.plain_writes import write_doubt
from scion_sdk.tool_labels import (
    NOT_DECLARED,
    PAYING_NAME_WORDS,
    stated_effect,
    tool_labels,
)

UNKNOWN = "SCION-CONNECTOR-CONTROL-R045.8.1"
LABELS = "SCION-CONNECTOR-CONTROL-R974.1"


class _Shop:
    """A client whose methods state a verb, or none."""

    def list_orders(self) -> dict:
        """List the orders.

        GET /orders
        """
        return {}

    def pay_order(self) -> dict:
        """Pay an order.

        POST /orders/pay
        """
        return {}

    def get_access_list(self) -> dict:
        """The name reads, and nobody stated what the call does."""
        return {}


@pytest.fixture
async def listed(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    package = ModuleType("shopconn")
    package.__path__ = []  # type: ignore[attr-defined]
    contracts = ModuleType("shopconn.connector_contracts")
    contracts.EFFECTS = {}  # type: ignore[attr-defined]
    contracts.CONSEQUENCES = {  # type: ignore[attr-defined]
        "shop_pay_order": ["money", "outsiders"],
        "shop_list_orders": [],
    }
    monkeypatch.setitem(sys.modules, "shopconn", package)
    monkeypatch.setitem(sys.modules, "shopconn.connector_contracts", contracts)
    mcp: FastMCP[Any] = FastMCP("shop")
    register_method_tools(mcp, _Shop, _Shop, prefix="shop")

    @mcp.tool(tags={"money", "orders"}, annotations={"readOnlyHint": True})
    def shop_hand_written() -> str:
        """A tag typed by hand names a consequence that nobody declared."""
        return ""

    mcp.add_transform(DeclareToolEffects(package="shopconn"))
    mcp.add_middleware(ToolContextMiddleware("shop"))
    async with Client(mcp) as client:
        return {tool.name: tool for tool in await client.list_tools()}


def _tags(tool: Any) -> set[str]:
    return set(tool.meta["fastmcp"]["tags"])


@pytest.mark.spec(LABELS)
async def test_the_labels_follow_the_one_declaration(listed: dict[str, Any]) -> None:
    assert {"money", "outsiders", "destructive"} <= _tags(listed["shop_pay_order"])
    assert "reads" in _tags(listed["shop_list_orders"])
    hand = _tags(listed["shop_hand_written"])
    assert "money" not in hand and {"orders", "reads"} <= hand
    for tool in listed.values():
        assert tool_labels(tool) <= _tags(tool)


@pytest.mark.spec(UNKNOWN)
async def test_an_effect_that_nobody_stated_is_no_fact(listed: dict[str, Any]) -> None:
    unknown = listed["shop_get_access_list"]
    # The question stays, and the name of the tool settles nothing.
    assert unknown.annotations.destructive_hint is True
    assert stated_effect(unknown) is None
    assert NOT_DECLARED in _tags(unknown) and "destructive" not in _tags(unknown)
    server = ServerIdentity(name="shop", version="1")
    entry = _tool_entry(unknown, server)
    assert entry.annotations.side_effects is None
    assert entry.annotations.destructive_hint is True
    body = json.loads(entry.body)
    assert "effect" not in body and body["effect_unresolved"] is True
    assert body["labels"] == [NOT_DECLARED]
    paid = json.loads(_tool_entry(listed["shop_pay_order"], server).body)
    assert paid["effect"] == "destructive" and "effect_unresolved" not in paid
    assert paid["labels"] == ["destructive", "money", "outsiders"]


@pytest.mark.spec(UNKNOWN)
@pytest.mark.parametrize(
    ("tool", "effect"),
    [
        ({"name": "t", "annotations": {"readOnlyHint": True}}, "read"),
        ({"name": "delete_t", "annotations": {"readOnlyHint": True}}, None),
        ({"name": "t", "annotations": {"destructiveHint": False}}, None),
        ({"name": "t", "meta": {"effect": "write"}}, "write"),
        (
            {
                "name": "t",
                "annotations": {"readOnlyHint": True, "destructiveHint": True},
            },
            "destructive",
        ),
        ({"name": "t", "annotations": {"readOnlyHint": False}}, None),
        ({"name": "t"}, None),
        (
            {
                "name": "t",
                "annotations": {"destructiveHint": True},
                "_meta": {"scion/upstream": {"upstream": "x"}},
            },
            None,
        ),
        (
            {
                "name": "t",
                "annotations": {"destructiveHint": True},
                "_meta": {"scion/upstream": {"upstream": "x"}, "effect": "read"},
            },
            "read",
        ),
    ],
)
def test_the_stated_effect(tool: dict[str, Any], effect: str | None) -> None:
    assert stated_effect(tool) == effect


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.15")
def test_no_word_that_pays_names_a_plain_write_without_a_question() -> None:
    assert {"buy", "pay"} <= PAYING_NAME_WORDS
    schema = {"type": "object", "properties": {}}
    for word in PAYING_NAME_WORDS:
        assert write_doubt([f"shop_{word}_item"], schema), word
