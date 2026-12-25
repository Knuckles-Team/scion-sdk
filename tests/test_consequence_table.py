"""One table states what the operations of a system lead to (SCION-CONNECTOR-CONTROL-R974.2)."""

from __future__ import annotations

import json
import runpy
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.mcp import consequences
from scion_sdk.mcp.consequences import (
    consequence_table,
    operation_address,
    read_table,
    row_changes,
    stated_row,
)
from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY, DeclareToolEffects
from scion_sdk.mcp.method_tools import register_method_tools

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R974.2")
SCRIPT = Path(__file__).parent.parent / "scripts" / "check_consequence_changes.py"


class Api:
    def pay(self, order_id: str) -> str:
        """Pay an order.

        POST /orders/{order_id}/pay
        """
        return "paid"

    def sort(self) -> str:
        """Sort the orders.

        Path: /orders/sort
        Method: POST
        """
        return "sorted"

    def note(self) -> str:
        """Note something.

        POST /notes
        """
        return "noted"


def _file(system: str, **rows: Any) -> str:
    operations = {
        address: {"consequences": values, "evidence": "Read.", "source": "shop: api"}
        for address, values in rows.items()
    }
    return json.dumps({"system": system, "operations": operations})


def _declare(monkeypatch: pytest.MonkeyPatch, **tables: Any) -> None:
    module = types.ModuleType("shop.connector_contracts")
    vars(module).update(tables)
    monkeypatch.setitem(sys.modules, "shop", types.ModuleType("shop"))
    monkeypatch.setitem(sys.modules, "shop.connector_contracts", module)


async def test_a_connector_adds_to_a_row_and_never_takes_away(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = {"POST /orders/{id}/pay": ["money"], "POST /orders/sort": []}
    table = read_table(iter([("shop.json", _file("shop", **rows))]))
    monkeypatch.setattr(consequences, "consequence_table", lambda: table)
    monkeypatch.setattr("scion_sdk.mcp.method_tools.calling_package", lambda: "shop")
    _declare(
        monkeypatch,
        SYSTEMS={"Api": "shop"},
        CONSEQUENCES={"shop_pay": ["outsiders"], "shop_sort": []},
    )
    server: FastMCP[Any] = FastMCP("shop")
    register_method_tools(server, Api, Api, prefix="shop")
    server.add_transform(DeclareToolEffects(package="shop"))
    async with Client(server) as client:
        meta = {tool.name: tool.meta or {} for tool in await client.list_tools()}
    assert meta["shop_pay"][CONSEQUENCES_META_KEY] == ["money", "outsiders"]
    assert meta["shop_sort"][CONSEQUENCES_META_KEY] == []
    # No row and no statement: unknown, and never "none".
    assert CONSEQUENCES_META_KEY not in meta["shop_note"]


async def test_an_empty_list_is_no_read_and_answers_no_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Register:
        def change(self, id: str) -> str:
            """Change one record.

            PATCH /api/privacy/data-transfers/{id}/
            """
            return "changed"

        def replace(self, id: str) -> str:
            """Replace one record.

            PUT /api/privacy/data-transfers/{id}/
            """
            return "replaced"

    monkeypatch.setattr("scion_sdk.mcp.method_tools.calling_package", lambda: "shop")
    served = []
    for systems in ({"Register": "ciso-assistant"}, {}):
        _declare(monkeypatch, SYSTEMS=systems)
        server: FastMCP[Any] = FastMCP("shop")
        register_method_tools(server, Register, Register, prefix="shop")
        async with Client(server) as client:
            served.append(await client.list_tools())
    with_row, without = served
    assert len(with_row) == 2
    for tool, bare in zip(with_row, without, strict=True):
        assert (tool.meta or {})[CONSEQUENCES_META_KEY] == []
        assert tool.annotations and tool.annotations.read_only_hint is not True
        # The question is the same with the empty list and without a row.
        assert tool.annotations == bare.annotations


def test_a_row_is_found_by_system_method_and_path_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = {"shop": {"POST /orders/{}/pay": ["money"]}}
    monkeypatch.setattr(consequences, "consequence_table", lambda: table)
    _declare(monkeypatch)
    assert stated_row("shop", Api, Api.pay, {}) is None
    assert stated_row("shop", Api, Api.pay, {"system": "shop"}) == ["money"]
    assert stated_row(None, Api, Api.note, {"system": "shop"}) is None
    entry = {"http": "get", "path": "/orders/{key}/pay"}
    assert operation_address(Api.pay, entry) == "GET /orders/{}/pay"

    def two() -> None:
        """Do two things.

        GET /a
        POST /b
        """

    assert operation_address(two, {}) is None


@pytest.mark.parametrize(
    "files",
    [
        [_file("shop", **{"POST /a": ["teleport"]})],
        [_file("shop", **{"/a": []})],
        [_file("shop", **{"POST /a/{x}": [], "POST /a/{y}": []})],
        [_file("shop"), _file("shop")],
        ['{"system": "shop", "operations": {}, "operations": {}}'],
        ['{"system": "s", "operations": {"GET /a": {"consequences": []}}}'],
        [_file("shop", **{"POST /a": []}).replace("shop: api", "")],
    ],
    ids=[
        "value",
        "address",
        "same path",
        "system twice",
        "key twice",
        "no evidence",
        "no source",
    ],
)
def test_a_bad_row_names_itself_and_stops(files: list[str]) -> None:
    with pytest.raises(ValueError, match="CONSEQUENCE_TABLE_INVALID"):
        read_table((f"{number}.json", text) for number, text in enumerate(files))


def test_the_packaged_table_is_sound_and_holds_no_unread_operation() -> None:
    table = consequence_table()
    assert table["openbao"]["POST /auth/token/renew"] == ["credentials"]
    assert table["firefly-iii"]["GET /v1/insight/transfer/total"] == []
    assert all(rows for rows in table.values())


def test_a_lost_money_statement_stops_the_release() -> None:
    before = {"shop": {"POST /pay": ["money"], "POST /gone": ["money"], "POST /a": []}}
    after = {"shop": {"POST /pay": [], "POST /a": ["delete"], "POST /b": []}}
    lines, lost = row_changes(before, after)
    assert lost == ["shop POST /gone", "shop POST /pay"]
    assert [line.split(":")[0] for line in lines] == [
        "changed",
        "added",
        "removed",
        "changed",
    ]
    assert row_changes(before, before) == ([], [])
    confirmed = runpy.run_path(str(SCRIPT))["confirmed"]
    line = "v1 | shop POST /pay | Kim | It is free now."
    assert confirmed(["# text", "", line], "v1") == {"shop POST /pay"}
    assert confirmed([line], "v2") == set()
    with pytest.raises(ValueError):
        confirmed(["v1 | shop POST /pay | Kim"], "v1")


def test_a_table_under_another_name_is_no_first_release(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    script = runpy.run_path(str(SCRIPT))
    known = script["main"].__globals__
    files = "scion_sdk/mcp/effects_of/openbao.json\n"
    monkeypatch.setitem(known, "_git", lambda *a: "" if "-r" not in a else files)
    assert script["main"](["--since", "v1"]) == 1
    assert "CONSEQUENCE_TABLE_MOVED" in capsys.readouterr().err
    monkeypatch.setitem(known, "_git", lambda *a: "" if "-r" not in a else "a.py\n")
    assert script["main"](["--since", "v1"]) == 0
