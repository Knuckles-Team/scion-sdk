"""Which write runs without a question, and what cannot pass for one (R960.15, R960.16)."""

from __future__ import annotations

import sys
from types import ModuleType
from typing import Any, ClassVar, Literal, TypedDict

import pytest
from fastmcp import Client, FastMCP
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.mcp._method_introspect import operation_words
from scion_sdk.mcp.call_context import ToolContextMiddleware
from scion_sdk.mcp.declared_effects import DeclareToolEffects
from scion_sdk.mcp.method_tools import (
    EFFECT_NOT_STATED,
    misstated_tools,
    register_method_tools,
)
from scion_sdk.mcp.plain_writes import (
    WRITE_CODES,
    WRITE_DOUBTED,
    WRITE_NEEDS_REASON,
    WRITE_NOT_STATED,
    PlainWrite,
    closed,
    plain_writes,
    settled_write,
    undeclared,
    write_doubt,
)
from scion_sdk.testing.asking_tools import asking_tools
from scion_sdk.testing.judged_effect import (
    READ_SENDS_MORE,
    READ_UNPROVEN,
    JudgedEffect,
    judged_effect,
)
from tests.test_effect_by_call import ALICE
from tests.test_tool_context_served import _As

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.15")

_WHY = "adds one entry, which can be taken out again"
_REASON = PlainWrite(_WHY)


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


@pytest.mark.parametrize(
    ("name", "considered"),
    [("by_state", "state"), ("by_sentence", "close"), ("by_body", "body")],
)
async def test_a_considered_word_or_argument_no_longer_asks(
    shop: ModuleType, name: str, considered: str
) -> None:
    table = vars(shop)["PLAIN_WRITES"]
    table[f"shop_{name}"] = {"why": _WHY, "considered": [considered]}
    await _call(name)
    assert Shop.ran == [name]


#: Every word and argument of the operations below; no entry can answer for them.
_NEVER = {
    "by_path": ["delete"],
    "by_camel_path": ["bulk", "delete"],
    "by_flag": ["deleted_at"],
    "by_choice": ["action", "wipe"],
    "by_any": ["other"],
    "by_rest": ["body", "list", "params_json"],
    "by_header": ["override"],
    "by_language": ["graphql", "text"],
    "by_money": ["money", "order"],
    "by_verb": ["delete"],
}


@pytest.mark.parametrize("name", sorted(_NEVER))
async def test_no_entry_settles_what_always_asks(shop: ModuleType, name: str) -> None:
    table = vars(shop)["PLAIN_WRITES"]
    table[f"shop_{name}"] = {"why": _WHY, "considered": _NEVER[name]}
    assert "approval_required" in await _call(name)
    assert Shop.ran == []


def test_the_doubt_names_what_an_entry_can_consider() -> None:
    schema = {
        "type": "object",
        "properties": {"status": {"type": "string"}, "body": {"type": "object"}},
    }
    assert write_doubt(["set_status"], schema) == "argument status"
    assert write_doubt(["set"], schema, ["status"]) == "argument body takes any field"
    assert write_doubt(["set"], schema, ["status", "body"]) == ""
    many = write_doubt(["bulk_set"], schema, ["bulk", "status", "body"])
    assert many == "argument body takes any field, which always asks"
    sends = write_doubt(["set", "Sending it"], schema, ["sending", "status", "body"])
    assert sends == "speaks of 'sending', which always asks"
    assert write_doubt(["sender"], None).endswith("not typed, which always asks")
    named = {"type": "object", "properties": {"sender": {"type": "string"}}}
    assert write_doubt(["set"], named) == "argument sender"
    assert write_doubt(["set"], named, ["sender"]) == ""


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


@pytest.mark.parametrize(
    "considered", ["status", [""], [3], {"status": "it is fine"}, None]
)
def test_an_entry_lists_what_it_considered(shop: ModuleType, considered: Any) -> None:
    entry = {"why": _WHY, "considered": considered}
    vars(shop)["PLAIN_WRITES"] = {"shop_add_entry": entry}
    with pytest.raises(ValueError, match="a list 'considered'"):
        plain_writes("plainshop")


@pytest.mark.parametrize("why", ["", "harmless", None, 3, {"considered": ["status"]}])
def test_a_reason_is_half_a_sentence(shop: ModuleType, why: Any) -> None:
    vars(shop)["PLAIN_WRITES"] = {"shop_add_entry": why}
    with pytest.raises(ValueError, match="why nothing is lost"):
        plain_writes("plainshop")


@pytest.mark.parametrize("verb", ["POST", "PUT", "PATCH", None])
def test_the_rule_is_one_for_each_verb(verb: str | None) -> None:
    schema = {"type": "object", "properties": {"title": {"type": "string"}}}

    def rule(
        stated: str | None, why: PlainWrite | None, **more: Any
    ) -> tuple[Any, str]:
        return settled_write(
            verb, stated=stated, why=why, words=["add_entry"], schema=schema, **more
        )[:2]

    assert rule("write", _REASON) == ("write", "")
    assert rule("write", None) == (None, WRITE_NEEDS_REASON)
    assert rule(None, _REASON) == (None, WRITE_NOT_STATED)
    assert rule("read", _REASON) == (None, WRITE_NOT_STATED)
    assert rule("destructive", _REASON) == ("destructive", "")
    assert rule("write", _REASON, consequences=["access"]) == (None, WRITE_DOUBTED)
    assert rule(None, None, consequences=["access"]) == ("destructive", "")


def test_a_delete_is_destructive_whatever_is_stated() -> None:
    found = settled_write("DELETE", stated="write", why=_REASON, words=[], schema={})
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


async def _hand_written(shop: ModuleType, name: str, **options: Any) -> Any:
    server: FastMCP[Any] = FastMCP("shop")

    def tool(title: str) -> str:
        return title

    server.tool(tool, name=name, **options)
    server.add_transform(DeclareToolEffects(package="plainshop"))
    (found,) = await server.list_tools()
    return found


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.17")
async def test_a_hand_written_write_is_judged_by_what_its_code_sends(
    shop: ModuleType,
) -> None:
    vars(shop)["EFFECTS"] = {"shop_note": "write", "shop_send": "write"}
    vars(shop)["PLAIN_WRITES"] = {"shop_send": _WHY}
    tool = await _hand_written(shop, "shop_note")
    found = judged_effect(tool, package="plainshop")
    assert found[:2] == (None, WRITE_NEEDS_REASON), "the server weighs it too"
    vars(shop)["PLAIN_WRITES"]["shop_note"] = _WHY
    tool = await _hand_written(shop, "shop_note")

    def judged(*sends: str) -> tuple[str | None, str]:
        return judged_effect(tool, package="plainshop", sends=sends)[:2]

    assert judged() == ("write", "")
    assert judged("POST", "GET") == ("write", "")
    assert judged("POST", "DELETE") == ("destructive", "")
    sending = await _hand_written(shop, "shop_send")
    found = judged_effect(sending, package="plainshop", sends=["POST"])
    assert found[:2] == (None, WRITE_DOUBTED)
    assert "always asks" in found.why


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.17")
async def test_a_hint_alone_states_no_effect(shop: ModuleType) -> None:
    hint = ToolAnnotations(read_only_hint=True)
    tool = await _hand_written(shop, "shop_look", annotations=hint)
    found = judged_effect(tool, package="plainshop")
    assert found == JudgedEffect("read", READ_UNPROVEN)
    written = ToolAnnotations(read_only_hint=False, destructive_hint=False)
    tool = await _hand_written(shop, "shop_look", annotations=written)
    found = judged_effect(tool, package="plainshop")
    assert found[:2] == (None, EFFECT_NOT_STATED)
    vars(shop)["EFFECTS"] = {"shop_look": "read"}
    tool = await _hand_written(shop, "shop_look", annotations=hint)
    assert judged_effect(tool, package="plainshop") == JudgedEffect("read")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.17")
async def test_the_judgement_of_an_operation_is_the_one_of_the_server(
    shop: ModuleType,
) -> None:
    tools = {tool.name: tool for tool in await _server().list_tools()}
    for name, tool in tools.items():
        effect, code, _ = judged_effect(tool, package="plainshop", sends=["POST"])
        meta = tool.meta or {}
        is_open = meta.get("effect_unresolved") is True
        assert effect == (None if is_open else meta.get("effect")), name
        assert code == meta.get("effect_unresolved_reason", ""), name


@pytest.mark.parametrize(
    "name",
    [
        "t_create_payout",
        "t_withdraw_funds",
        "t_create_charge",
        "t_set_role",
        "t_create_api_key",
        "t_add_member",
        "t_make_public",
        "t_post_message",
        "t_reboot_host",
        "t_ban_user",
        "t_trash_file",
        "t_eval_code",
    ],
)
def test_a_name_that_pays_gives_tells_or_ends_always_asks(name: str) -> None:
    doubt = write_doubt([name], {"type": "object", "properties": {}}, {name})
    assert doubt.endswith("which always asks")


@pytest.mark.parametrize(
    ("argument", "always"),
    [
        ("role", True),
        ("visibility", True),
        ("is_admin", True),
        ("recipients", True),
        ("amount", False),
        ("code", False),
    ],
)
def test_an_argument_that_gives_access_or_counts_money_is_a_doubt(
    argument: str, always: bool
) -> None:
    schema = {"type": "object", "properties": {argument: {"type": "string"}}}
    assert argument in write_doubt(["t_tidy"], schema)
    weighed = write_doubt(["t_tidy"], schema, {argument})
    assert bool(weighed) is always


def test_a_sentence_may_name_a_person_or_a_format() -> None:
    schema = {"type": "object", "properties": {}}
    sentence = "Set the color of a member card in a public list"
    assert write_doubt(["t_set_color", sentence], schema) == ""
    assert "format" in write_doubt(["t_format_disk"], schema)


async def test_a_hand_written_write_without_a_reason_asks(shop: ModuleType) -> None:
    ran: list[str] = []
    mcp: FastMCP[Any] = FastMCP("hand")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("hand"))

    def shop_tidy() -> str:
        ran.append("tidy")
        return "ran"

    mcp.tool(shop_tidy, annotations=ToolAnnotations(readOnlyHint=False))
    mcp.add_transform(DeclareToolEffects(package="plainshop"))
    vars(shop)["EFFECTS"] = {"shop_tidy": "write"}
    vars(shop)["PLAIN_WRITES"] = {}
    async with Client(mcp) as client:
        with pytest.raises(MCPError, match="approval_required"):
            await client.call_tool("shop_tidy", {})
    assert ran == []
    vars(shop)["PLAIN_WRITES"] = {"shop_tidy": "the same tool sets it back"}
    async with Client(mcp) as client:
        await client.call_tool("shop_tidy", {})
    assert ran == ["tidy"]


async def test_a_stated_read_that_sends_more_is_named(shop: ModuleType) -> None:
    vars(shop)["EFFECTS"] = {"shop_look": "read"}
    tool = await _hand_written(shop, "shop_look")
    judged = judged_effect(tool, package="plainshop", sends=["DELETE", "GET"])
    assert (judged.effect, judged.code) == ("read", READ_SENDS_MORE)
    assert "DELETE" in judged.why
    assert judged_effect(tool, package="plainshop", sends=["GET"]).code == ""


def test_a_write_whose_function_nobody_finds_is_left_open() -> None:
    from fastmcp.tools.base import Tool

    from scion_sdk.mcp.declared_effects import _write_by_hand
    from scion_sdk.tool_labels import functions_behind, needs_approval

    tool = Tool(name="demo_note", parameters={}, meta={"effect": "write"})
    assert not [*functions_behind(tool)]
    left = _write_by_hand(tool)
    assert left.meta["effect_unresolved_reason"] == WRITE_NOT_STATED
    assert needs_approval(left)


def test_a_recorded_tool_runs_nothing_and_keeps_its_effect() -> None:
    from scion_sdk.fixtures.fleet._recorded import RecordedTool
    from scion_sdk.mcp.declared_effects import _write_by_hand

    tool = RecordedTool(name="demo_note", parameters={}, meta={"effect": "write"})
    assert _write_by_hand(tool) is tool
