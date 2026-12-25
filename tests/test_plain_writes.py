"""Which write runs without a question, and what cannot pass for one (R960.15, R960.16)."""

from __future__ import annotations

import sys
from types import ModuleType
from typing import Any, ClassVar, Literal, TypedDict

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.mcp._method_introspect import operation_words
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.method_tools import misstated_tools, register_method_tools
from scion_sdk.mcp.plain_writes import (
    WRITE_CODES,
    WRITE_DOUBTED,
    WRITE_NEEDS_REASON,
    WRITE_NOT_STATED,
    closed,
    plain_writes,
    settled_write,
    undeclared,
    write_doubt,
)
from scion_sdk.testing.asking_tools import asking_tools

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.15")

_WHY = "adds one entry, which can be taken out again"


class Entry(TypedDict):
    title: str
    lines: list[str]


class Loose(TypedDict):
    title: str
    more: dict[str, Any]


class Shop:
    """A client whose tools the tables of the connector call plain writes."""

    ran: ClassVar[list[str]] = []

    def _did(self, name: str) -> str:
        self.ran.append(name)
        return "done"

    def add_entry(self, title: str, tags: list[str] | None = None) -> str:
        """Add one entry.

        POST /entries
        """
        return self._did("add_entry")

    def add_typed(self, entry: Entry) -> str:
        """Add one typed entry.

        POST /entries/typed
        """
        return self._did("add_typed")

    def by_path(self, ident: str) -> str:
        """Change one entry.

        POST /entries/{ident}/delete
        """
        return self._did("by_path")

    def by_camel_path(self, ident: str) -> str:
        """Change one entry.

        POST /entries/bulkDeleteAll
        """
        return self._did("by_camel_path")

    def by_state(self, ident: str, state: str) -> str:
        """Change one entry.

        PATCH /entries/{ident}
        """
        return self._did("by_state")

    def by_flag(self, ident: str, deleted_at: str = "") -> str:
        """Change one entry.

        PATCH /entries/{ident}
        """
        return self._did("by_flag")

    def by_choice(self, ident: str, action: Literal["keep", "wipe"]) -> str:
        """Change one entry.

        POST /entries/{ident}
        """
        return self._did("by_choice")

    def by_body(self, body: dict[str, Any]) -> str:
        """Add one entry.

        POST /entries
        """
        return self._did("by_body")

    def by_inner_body(self, entry: Loose) -> str:
        """Add one entry.

        POST /entries
        """
        return self._did("by_inner_body")

    def by_any(self, value: Any) -> str:
        """Add one entry.

        POST /entries
        """
        return self._did("by_any")

    def by_rest(self, **fields: Any) -> str:
        """Add one entry.

        POST /entries
        """
        return self._did("by_rest")

    def by_header(self, ident: str) -> str:
        """Change one entry.

        POST /entries/{ident}
        """
        headers = {"X-HTTP-Method-Override": "DELETE"}
        return self._did(f"by_header{len(headers)}")

    def by_language(self, text: str) -> str:
        """Ask the system.

        POST /graphql
        """
        return self._did("by_language")

    def by_batch(self, idents: list[str]) -> str:
        """Change entries.

        POST /batch
        """
        return self._did("by_batch")

    def by_sentence(self, ident: str) -> str:
        """Close one entry.

        POST /entries/{ident}
        """
        return self._did("by_sentence")

    def by_money(self, ident: str) -> str:
        """Order one entry.

        POST /orders
        """
        return self._did("by_money")

    def by_verb(self, ident: str) -> str:
        """Take one entry out.

        DELETE /entries/{ident}
        """
        return self._did("by_verb")

    def add_silent(self, title: str) -> str:
        """Add one entry."""
        return self._did("add_silent")


_ARGUMENTS: dict[str, dict[str, Any]] = {
    "add_entry": {"title": "a"},
    "add_silent": {"title": "a"},
    "add_typed": {"entry": {"title": "a", "lines": []}},
    "by_state": {"ident": "1", "state": "closed"},
    "by_flag": {"ident": "1", "deleted_at": "2026-01-01"},
    "by_choice": {"ident": "1", "action": "wipe"},
    "by_body": {"body": {"deleted": True}},
    "by_inner_body": {"entry": {"title": "a", "more": {"deleted": True}}},
    "by_any": {"value": {"deleted": True}},
    "by_rest": {"params_json": '{"deleted": true}'},
    "by_language": {"text": "mutation { wipe }"},
    "by_batch": {"idents": ["1"]},
}
_HARMFUL = [name for name in vars(Shop) if name.startswith("by_")]


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The connector package with its tables; every tool is stated as a plain write."""
    package = ModuleType("plainshop")
    package.__path__ = []  # type: ignore[attr-defined]
    contracts = ModuleType("plainshop.connector_contracts")
    names = [name for name in vars(Shop) if not name.startswith("_") and name != "ran"]
    tables: dict[str, Any] = {
        "EFFECTS": {f"shop_{name}": "write" for name in names},
        "PLAIN_WRITES": {f"shop_{name}": _WHY for name in names},
        "CONSEQUENCES": {"shop_by_money": ["money"]},
    }
    vars(contracts).update(tables)
    monkeypatch.setitem(sys.modules, "plainshop", package)
    monkeypatch.setitem(sys.modules, "plainshop.connector_contracts", contracts)
    monkeypatch.setattr(Shop, "__module__", "plainshop.api")
    monkeypatch.setattr(Shop, "ran", [])
    return contracts


def _server() -> FastMCP[Any]:
    server: FastMCP[Any] = FastMCP("shop")
    register_method_tools(server, Shop, Shop, prefix="shop")
    server.add_transform(DeclareToolEffects(package="plainshop"))
    return server


async def _call(name: str) -> str:
    async with Client(_server()) as client:
        arguments = _ARGUMENTS.get(name, {"ident": "1"})
        answer = await client.call_tool(f"shop_{name}", arguments, raise_on_error=False)
    return str(answer.content)


@pytest.mark.parametrize("name", ["add_entry", "add_typed", "add_silent"])
async def test_a_stated_and_reasoned_write_runs_without_a_question(
    shop: ModuleType, name: str
) -> None:
    async with Client(_server()) as client:
        (tool,) = (t for t in await client.list_tools() if t.name == f"shop_{name}")
    assert tool.meta["effect"] == "write", tool.meta
    assert tool.annotations.destructive_hint is False
    await _call(name)
    assert Shop.ran == [name]


@pytest.mark.parametrize("name", _HARMFUL)
async def test_an_operation_that_can_do_more_asks_whatever_is_stated(
    shop: ModuleType, name: str
) -> None:
    assert "approval_required" in await _call(name)
    assert Shop.ran == []


async def test_a_write_of_today_asks_until_a_person_gives_the_reason(
    shop: ModuleType,
) -> None:
    vars(shop)["PLAIN_WRITES"] = {}
    server = _server()
    found = misstated_tools(await server.list_tools())
    assert found["shop_add_entry"] == WRITE_NEEDS_REASON
    assert {WRITE_DOUBTED, WRITE_NEEDS_REASON} == WRITE_CODES
    assert "approval_required" in await _call("add_entry")
    assert Shop.ran == []


async def test_a_write_that_nobody_states_is_not_called_destructive(
    shop: ModuleType,
) -> None:
    vars(shop)["EFFECTS"] = {}
    tools = {tool.name: tool for tool in await _server().list_tools()}
    meta = tools["shop_add_entry"].meta or {}
    assert meta["effect"] is None
    assert meta["effect_unresolved_reason"] == WRITE_NOT_STATED
    assert not misstated_tools([tools["shop_add_entry"]]), "it asks and may be released"


async def test_an_argument_or_a_setting_states_no_write(
    shop: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    vars(shop)["PLAIN_WRITES"] = {}
    monkeypatch.setenv("EFFECTS", "write")
    monkeypatch.setattr(Shop.add_entry, "effect", "write", raising=False)
    assert "approval_required" in await _call("add_entry")


@pytest.mark.parametrize("why", ["", "harmless", None, 3])
def test_a_reason_is_half_a_sentence(shop: ModuleType, why: Any) -> None:
    vars(shop)["PLAIN_WRITES"] = {"shop_add_entry": why}
    with pytest.raises(ValueError, match="why nothing is lost"):
        plain_writes("plainshop")


@pytest.mark.parametrize("verb", ["POST", "PUT", "PATCH", None])
def test_the_rule_is_one_for_each_verb(verb: str | None) -> None:
    schema = {"type": "object", "properties": {"title": {"type": "string"}}}

    def rule(stated: str | None, why: str | None, **more: Any) -> tuple[Any, str]:
        return settled_write(
            verb, stated=stated, why=why, words=["add_entry"], schema=schema, **more
        )[:2]

    assert rule("write", _WHY) == ("write", "")
    assert rule("write", None) == (None, WRITE_NEEDS_REASON)
    assert rule(None, _WHY) == (None, WRITE_NOT_STATED)
    assert rule("read", _WHY) == (None, WRITE_NOT_STATED)
    assert rule("destructive", _WHY) == ("destructive", "")
    assert rule("write", _WHY, consequences=["access"]) == (None, WRITE_DOUBTED)
    assert rule(None, None, consequences=["access"]) == ("destructive", "")


def test_a_delete_is_destructive_whatever_is_stated() -> None:
    found = settled_write("DELETE", stated="write", why=_WHY, words=[], schema={})
    assert found[0] == "destructive"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.16")
async def test_the_asking_tools_are_counted_by_their_reason(shop: ModuleType) -> None:
    vars(shop)["EFFECTS"] = {"shop_add_entry": "write"}
    asking = asking_tools(await _server().list_tools())
    assert asking["money"] == ["shop_by_money"]
    assert asking["destructive"] == ["shop_by_verb"]
    assert "shop_by_state" in asking["unstated"]
    assert "shop_add_entry" not in asking["unstated"]


def test_a_field_that_no_schema_lists_is_found() -> None:
    entry = {"type": "object", "properties": {"title": {"type": "string"}}}
    schema = {
        "type": "object",
        "properties": {
            "body": {"anyOf": [{"$ref": "#/$defs/Entry"}, {"type": "null"}]}
        },
        "$defs": {"Entry": entry},
    }
    words = ["add_entry"]
    assert write_doubt(words, schema) == "argument body takes any field"
    assert write_doubt(words, closed(schema)) == ""
    assert undeclared(schema, {"body": {"title": "a"}}) == ""
    assert undeclared(schema, {"body": {"title": "a", "deleted": True}})
    assert undeclared(schema, {"force": True}) == "force"
    many = {"type": "array", "items": entry}
    assert undeclared(many, [{"title": "a"}, {"state": "gone"}]) == "state"


def test_an_operation_speaks_by_its_name_its_address_and_its_first_sentence() -> None:
    words = operation_words("shop_by_path", Shop.by_path, {"http": "POST /x/purge"})
    assert "shop_by_path" in words and "POST /x/purge" in words
    assert any("/entries/{ident}/delete" in each for each in words)
    assert "override" in operation_words("t", Shop.by_header, {})
    assert "override" not in operation_words("t", Shop.add_entry, {})
