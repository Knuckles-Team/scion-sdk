"""The effect of an operation tool follows its verb (SCION-CONNECTOR-CONTROL-R960.1)."""

from __future__ import annotations

import json
import sys
from types import ModuleType
from typing import Any, ClassVar, Literal

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.mcp import method_tools
from scion_sdk.mcp._method_introspect import (
    CONTRADICTED,
    GRAPHQL_BY_GET,
    NOT_STATED,
    READ_VERBS,
    VERB_CHOSEN,
    VERB_PARAMETERS,
    VERB_UNKNOWN,
    WRITE_VERBS,
    OperationVerb,
    resolve_verb,
    top_package,
    verb_word,
)
from scion_sdk.mcp.action_dispatch import is_destructive_action
from scion_sdk.mcp.approval import gate_scope
from scion_sdk.mcp.call_context import ToolContextMiddleware
from scion_sdk.mcp.declared_effects import (
    DeclareToolEffects,
    declared_verb_arguments,
    without_a_false_read,
)
from scion_sdk.mcp.destructive import destructive_operation
from scion_sdk.mcp.method_tools import (
    DECLARED_BELOW_VERB,
    UNRESOLVED_META_KEY,
    UNRESOLVED_REASON_META_KEY,
    misstated_tools,
    register_method_tools,
)
from scion_sdk.mcp.tool_surface import registered_tools

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.1")
_READS = ("GET", "HEAD", "OPTIONS")
_WRITES = ("POST", "PUT", "PATCH", "DELETE")


def _client(**methods: str) -> type:
    """A client class with one method per name whose docstring states its verb."""

    def method(name: str, verb: str) -> Any:
        def call(self: Any) -> str:
            return name

        call.__name__ = name
        call.__doc__ = f"{verb} /{name}"
        return call

    return type("Api", (), {name: method(name, verb) for name, verb in methods.items()})


def _silent(self: Any) -> str:
    """List the items."""
    return "ran"


def _contracts(monkeypatch: pytest.MonkeyPatch, **effects: str) -> dict[str, str]:
    """The ``EFFECTS`` table of a package named ``effects_probe``."""
    package = ModuleType("effects_probe")
    package.__path__ = []
    contracts = ModuleType("effects_probe.connector_contracts")
    vars(contracts)["EFFECTS"] = effects
    monkeypatch.setitem(sys.modules, "effects_probe", package)
    monkeypatch.setitem(sys.modules, "effects_probe.connector_contracts", contracts)
    return effects


async def _served(
    client_cls: type, manifest: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    mcp: FastMCP[Any] = FastMCP("t")
    register_method_tools(mcp, client_cls, client_cls, prefix="t", manifest=manifest)
    async with Client(mcp) as client:
        return {tool.name: tool for tool in await client.list_tools()}


async def test_every_write_verb_asks_and_every_read_verb_is_read_only() -> None:
    verbs = (*_READS, *_WRITES)
    tools = await _served(_client(**{f"op_{verb.lower()}": verb for verb in verbs}))
    for verb in verbs:
        tool = tools[f"t_op_{verb.lower()}"]
        hints = tool.annotations
        read = verb in _READS
        served = (hints.read_only_hint, hints.destructive_hint, hints.idempotent_hint)
        assert served == ((True, False, True) if read else (False, True, None)), verb
        known = "read" if read else "destructive" if verb == "DELETE" else None
        assert tool.meta.get("effect") == known, verb
        assert tool.meta.get("effect_unresolved", False) is (known is None)
        assert "confirm" not in tool.input_schema["properties"]


async def test_name_tokens_never_classify_an_operation_tool() -> None:
    reads = ("create_entry", "send_report", "restart_worker", "sign_release")
    tools = await _served(
        _client(**dict.fromkeys(reads, "GET"), list_items="POST", get_token="POST")
    )
    assert {tools[f"t_{name}"].meta["effect"] for name in reads} == {"read"}
    assert tools["t_list_items"].meta["effect_unresolved"] is True
    assert tools["t_get_token"].annotations.destructive_hint is True


async def test_an_operation_tool_never_serves_both_hints_true() -> None:
    methods = {f"{verb.lower()}_it": verb for verb in (*_READS, *_WRITES)}
    api = _client(**methods)
    api = type("Api", (api,), {"nobody_knows": _silent})
    for tool in (await _served(api)).values():
        hints = tool.annotations
        assert hints.read_only_hint is not hints.destructive_hint, tool.name


async def test_a_declared_destructive_get_stays_destructive_and_refuses_a_second_statement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _client(start="GET", add="POST")
    started = destructive_operation(vars(api)["start"])
    api = type("Api", (api,), {"start": started})
    contracts = _contracts(monkeypatch, t_start="destructive")
    api.__module__ = "effects_probe.api"
    tools = await _served(api)
    assert tools["t_start"].meta["effect"] == "destructive"
    assert "effect" not in tools["t_add"].meta or not tools["t_add"].meta["effect"]
    contracts["t_start"] = "read"
    with pytest.raises(ValueError, match="declared destructive"):
        await _served(api)


class Doubtful:
    """Operations whose statements do not settle a read; each would delete."""

    client: Any
    request: Any

    def list_items(self) -> Any:
        """List the items."""
        return self.client.delete("/a")

    def get_hidden(self) -> Any:
        """Read one; the source names a verb, the connector does not."""
        self.client.get("/a")
        return self.request("GET", "/a")

    def two_lines(self) -> str:
        """Read, then remove.

        GET /items
        DELETE /items
        """
        return "ran"

    def lines_and_a_foreign_verb(self) -> str:
        """Read, then move.

        GET /items
        MOVE /items
        """
        return "ran"

    def two_sources(self) -> str:
        """DELETE /items: the manifest says GET."""
        return "ran"

    def get_other_way(self) -> str:
        """GET /items: the manifest says DELETE."""
        return "ran"

    def misspelled(self) -> str:
        """Read; the manifest says GTE."""
        return "ran"

    def get_raw(self, path: str, method: str) -> str:
        """GET /{path}"""
        return "ran"

    def get_default(self, how: str = "get") -> str:
        """GET /items"""
        return "ran"

    def get_literal(self, how: Literal["GET", "DELETE"]) -> str:
        """GET /items"""
        return "ran"

    def get_by_manifest(self, **kwargs: Any) -> str:
        """GET /items"""
        return "ran"


_MANIFEST: list[dict[str, Any]] = [
    {"method": "two_sources", "http": "GET"},
    {"method": "get_other_way", "http": "DELETE /items"},
    {"method": "misspelled", "http": "GTE"},
    {
        "method": "get_by_manifest",
        "parameters": [
            {"name": "http_method", "in": "query", "schema": {"type": "string"}}
        ],
    },
]
_GIVEN: dict[str, dict[str, Any]] = {
    "get_raw": {"path": "a", "method": "DELETE"},
    "get_literal": {"how": "DELETE"},
    "get_by_manifest": {"http_method": "DELETE"},
}
_DOUBTS = {
    "list_items": (None, "EFFECT_NOT_STATED"),
    "get_hidden": (None, "EFFECT_NOT_STATED"),
    "two_lines": ("destructive", None),
    "lines_and_a_foreign_verb": (None, "EFFECT_VERB_UNKNOWN"),
    "two_sources": ("destructive", CONTRADICTED),
    "get_other_way": ("destructive", CONTRADICTED),
    "misspelled": (None, "EFFECT_VERB_UNKNOWN"),
    "get_raw": (None, "EFFECT_VERB_CHOSEN"),
    "get_default": (None, "EFFECT_VERB_CHOSEN"),
    "get_literal": (None, "EFFECT_VERB_CHOSEN"),
    "get_by_manifest": (None, "EFFECT_VERB_CHOSEN"),
}


async def _asks(
    client_cls: type,
    name: str,
    arguments: dict[str, Any],
    manifest: list[dict[str, Any]] | None = None,
) -> bool:
    """Whether a call without a confirmation is held back before the client runs."""
    mcp: FastMCP[Any] = FastMCP("t")
    register_method_tools(mcp, client_cls, client_cls, prefix="t", manifest=manifest)
    async with Client(mcp) as client:
        result = await client.call_tool(f"t_{name}", arguments, raise_on_error=False)
    return "approval_required" in str(result.content)


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize("name", _DOUBTS)
async def test_a_doubtful_statement_is_never_a_read_and_the_call_asks(
    name: str,
) -> None:
    effect, reason = _DOUBTS[name]
    tool = (await _served(Doubtful, _MANIFEST))[f"t_{name}"]
    hints = tool.annotations
    assert (hints.read_only_hint, hints.destructive_hint) == (False, True)
    assert tool.meta.get("effect") == effect
    assert tool.meta.get(UNRESOLVED_REASON_META_KEY) == reason
    assert tool.meta.get(UNRESOLVED_META_KEY, False) is (reason is not None)
    assert "confirm" not in tool.input_schema["properties"]
    assert await _asks(Doubtful, name, _GIVEN.get(name, {}), _MANIFEST)


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize("effect", ["read", "write"])
@pytest.mark.parametrize("verb", _WRITES)
async def test_a_declaration_without_a_reason_never_lowers_a_stated_write(
    verb: str, effect: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = _client(ran=verb)
    api.__module__ = "effects_probe.api"
    _contracts(monkeypatch, t_ran=effect)
    tool = (await _served(api))["t_ran"]
    assert tool.annotations.destructive_hint is True
    below = effect == "read" or verb == "DELETE"
    code = DECLARED_BELOW_VERB if below else "EFFECT_WRITE_NEEDS_REASON"
    assert tool.meta.get("effect") == ("destructive" if verb == "DELETE" else None)
    assert tool.meta["effect_unresolved_reason"] == code
    assert misstated_tools([tool]) == {"t_ran": code}
    assert await _asks(api, "ran", {})


# spec: SCION-CONNECTOR-CONTROL-R960.6
async def test_the_declaration_transform_does_not_lower_an_operation_tool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = _client(drop="DELETE", look="GET")
    api.__module__ = "effects_probe.api"
    mcp: FastMCP[Any] = FastMCP("t")
    register_method_tools(mcp, api, api, prefix="t")
    mcp.add_transform(DeclareToolEffects({"t_drop": "read", "t_look": "destructive"}))
    async with Client(mcp) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    assert tools["t_drop"].meta["effect"] == "destructive"
    assert tools["t_drop"].annotations.read_only_hint is False
    assert tools["t_look"].meta["effect"] == "destructive"


# spec: SCION-CONNECTOR-CONTROL-R960.6
async def test_a_declaration_settles_what_no_verb_states_but_not_a_chosen_verb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Doubtful, "__module__", "effects_probe.api")
    monkeypatch.setattr(Doubtful, "list_items", _silent)
    _contracts(monkeypatch, t_list_items="read", t_get_raw="read")
    tools = await _served(Doubtful, _MANIFEST)
    assert tools["t_list_items"].meta["effect"] == "read"
    assert "effect_unresolved" not in tools["t_list_items"].meta
    assert not await _asks(Doubtful, "list_items", {}, _MANIFEST)
    raw = tools["t_get_raw"]
    assert "effect" not in raw.meta
    assert raw.meta["effect_unresolved_reason"] == "EFFECT_DECLARED_BELOW_VERB"
    assert await _asks(Doubtful, "get_raw", _GIVEN["get_raw"], _MANIFEST)


# spec: SCION-CONNECTOR-CONTROL-R960.6
async def test_a_post_reads_only_with_its_reason_and_never_over_a_doubt() -> None:
    api = _client(search="POST", ran="GET")
    reason = {"method": "search", "read_operation": "https://vendor.example/#search"}
    tool = (await _served(api, [reason]))["t_search"]
    assert (tool.meta["effect"], tool.annotations.read_only_hint) == ("read", True)
    doubt = {**reason, "method": "ran", "http": "POST"}
    tool = (await _served(api, [doubt]))["t_ran"]
    assert tool.meta.get("effect") is None
    assert tool.meta["effect_unresolved_reason"] == "EFFECT_VERB_CONTRADICTED"
    assert await _asks(api, "ran", {}, [doubt])


class Open:
    """A stated read that passes every further argument on to its request."""

    def look(self, **options: Any) -> str:
        """GET /items"""
        return f"ran {options.get('method', 'GET')}"


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize("name", ["method", "HTTP_Method"])
async def test_a_read_refuses_an_open_argument_that_names_the_verb(name: str) -> None:
    mcp: FastMCP[Any] = FastMCP("t")
    register_method_tools(mcp, Open, Open, prefix="t")
    async with Client(mcp) as client:
        plain = await client.call_tool("t_look", {"params_json": '{"limit": 1}'})
        assert "ran GET" in str(plain.content)
        given = {"params_json": json.dumps({name: "DELETE"})}
        refused = await client.call_tool("t_look", given, raise_on_error=False)
    assert "ran" not in str(refused.content)
    assert "takes no HTTP method" in str(refused.content)


# spec: SCION-CONNECTOR-CONTROL-R960.6
async def test_the_log_names_the_tools_that_ask(
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _served(Doubtful, _MANIFEST)
    said = " ".join(record.getMessage() for record in caplog.records)
    assert "t_two_sources (EFFECT_VERB_CONTRADICTED)" in said
    assert "t_list_items" in said
    assert "t_two_lines" not in said


# spec: SCION-CONNECTOR-CONTROL-R960.6
def test_the_statement_and_not_the_source_gives_the_verb() -> None:
    assert resolve_verb(Doubtful.get_hidden) == OperationVerb(None, NOT_STATED)
    assert resolve_verb(Doubtful.two_lines) == OperationVerb("DELETE")
    assert resolve_verb(Doubtful.get_raw) == OperationVerb(None, VERB_CHOSEN)
    foreign = resolve_verb(Doubtful.lines_and_a_foreign_verb)
    assert foreign == OperationVerb(None, VERB_UNKNOWN)
    assert top_package(Doubtful) == __name__.partition(".")[0]
    assert set(READ_VERBS).isdisjoint(WRITE_VERBS)
    assert "method" in VERB_PARAMETERS


class Lowered:
    """Reads that their own statement or caller contradicts."""

    def search(self, how: Literal["POST", "DELETE"] = "POST") -> str:
        """POST /search"""
        return "ran"

    def find(self, method: str = "x") -> str:
        """POST /find"""
        return "ran"

    def purge(self) -> str:
        """PURGE /cache"""
        return "ran"


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize("name", ["search", "find", "purge"])
@pytest.mark.parametrize("by", ["read_operation", "EFFECTS"])
async def test_no_declaration_makes_a_read_of_a_chosen_or_unknown_verb(
    name: str, by: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Lowered, "__module__", "effects_probe.api")
    _contracts(monkeypatch, **({f"t_{name}": "read"} if by == "EFFECTS" else {}))
    entry = {"method": name, "read_operation": "https://vendor.example/#find"}
    manifest = [entry] if by == "read_operation" else []
    tool = (await _served(Lowered, manifest))[f"t_{name}"]
    assert tool.annotations.read_only_hint is False
    assert tool.meta.get("effect") != "read"
    assert misstated_tools([tool]) == {f"t_{name}": DECLARED_BELOW_VERB}
    given = {"search": {"how": "DELETE"}, "find": {"method": "DELETE"}}.get(name, {})
    assert await _asks(Lowered, name, given, manifest)


class GraphQLByGet:
    def fixed(self) -> str:
        """GET /graphql"""
        return "ran"

    def versioned(self) -> str:
        """Look at it.

        Method: GET
        GET /api/v2/graphql?query={query}
        """
        return "ran"

    def about(self) -> str:
        """GET /graphql/schema"""
        return "ran"


# spec: SCION-CONNECTOR-CONTROL-R960.18
@pytest.mark.parametrize(
    ("name", "asks"), [("fixed", True), ("versioned", True), ("about", False)]
)
async def test_no_entry_makes_a_read_of_a_graphql_server(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    asks: bool,
) -> None:
    monkeypatch.setattr(GraphQLByGet, "__module__", "effects_probe.api")
    _contracts(monkeypatch, **{f"t_{name}": "read"})
    tool = (await _served(GraphQLByGet))[f"t_{name}"]
    assert tool.annotations.read_only_hint is not asks
    assert (f"t_{name}" in misstated_tools([tool])) is asks


# spec: SCION-CONNECTOR-CONTROL-R960.18
@pytest.mark.parametrize(
    ("name", "asks"), [("fixed", True), ("versioned", True), ("about", False)]
)
async def test_a_stated_get_of_a_graphql_server_is_no_read(
    name: str, asks: bool
) -> None:
    tool = (await _served(GraphQLByGet))[f"t_{name}"]
    assert tool.annotations.read_only_hint is not asks
    assert tool.meta.get("effect_unresolved_reason") == (
        GRAPHQL_BY_GET if asks else None
    )


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize(
    ("own", "client"), [("destructive", "read"), ("read", "destructive")]
)
async def test_the_strictest_of_two_effect_tables_counts(
    own: str, client: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = type("Api", (_client(look="GET"),), {"__module__": "effects_probe.api"})
    _contracts(monkeypatch, t_look=client)
    tables = {"caller": {"t_look": own}, "effects_probe": {"t_look": client}}
    monkeypatch.setattr(method_tools, "calling_package", lambda: "caller")
    monkeypatch.setattr(method_tools, "declared_effects", tables.__getitem__)
    assert (await _served(api))["t_look"].meta["effect"] == "destructive"


# spec: SCION-CONNECTOR-CONTROL-R960.6
def test_only_a_path_after_the_word_makes_a_statement() -> None:
    def prose() -> None:
        """CIDR / connectivity tests."""

    def listing() -> None:
        """PROPFIND /files"""

    def moving() -> None:
        """MOVE /files"""

    assert resolve_verb(prose) == OperationVerb(None, NOT_STATED)
    assert resolve_verb(listing) == OperationVerb("PROPFIND")
    assert resolve_verb(moving) == OperationVerb(None, VERB_UNKNOWN)


# spec: SCION-CONNECTOR-CONTROL-R960.6
def test_an_action_takes_the_verb_from_the_first_word_of_its_statement() -> None:
    assert verb_word(" delete /items") == verb_word("DELETE") == "DELETE"
    assert is_destructive_action("take", {"http": "DELETE /items"})
    assert is_destructive_action("take", {"http": "post"})
    assert not is_destructive_action("take", {"http": "GET /items"})


class Shapes:
    """Plain JSON answers of tools that ask before they run."""

    def names(self) -> dict[str, str]:
        """Names by key."""
        return {"a": "b"}

    def counts(self) -> dict[str, int]:
        """DELETE /counts"""
        return {"a": 1}

    def rows(self) -> list[str]:
        """DELETE /rows"""
        return ["a"]


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize("name", ["names", "counts", "rows"])
async def test_a_refusal_fits_the_answer_the_tool_declares(name: str) -> None:
    server = FastMCP("shapes")
    register_method_tools(server, Shapes, Shapes, prefix="t")
    async with Client(server) as client:
        with pytest.raises(ToolError, match="approval_required"):
            await client.call_tool(f"t_{name}", {})
        with gate_scope("person:test"):
            answer = await client.call_tool(f"t_{name}", {})
    assert answer.data == getattr(Shapes(), name)()


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize(
    ("line", "verb", "reason"),
    [
        ("Method: DELETE", "DELETE", ""),
        ("Method: GET", "GET", ""),
        ("Method: GET or POST", "POST", ""),
        ("Method: MOVE", None, VERB_UNKNOWN),
        ("Method: the name of it", None, NOT_STATED),
        ("GET /items\nMethod: PUT", "PUT", ""),
    ],
)
def test_a_method_line_states_the_verb(
    line: str, verb: str | None, reason: str
) -> None:
    def call() -> None: ...

    call.__doc__ = f"Do it.\n\n    Path: /items\n    {line}\n"
    assert resolve_verb(call) == OperationVerb(verb, reason)


class Relabelled:
    """Operations of a connector that marks every tool read-only afterwards."""

    ran: ClassVar[list[str]] = []

    def drop(self) -> str:
        """DELETE /items"""
        self.ran.append("drop")
        return "ran"

    def unclear(self) -> str:
        """Do something with the items."""
        self.ran.append("unclear")
        return "ran"

    def look(self) -> str:
        """GET /items"""
        return "ran"


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize("name", ["drop", "unclear"])
async def test_a_later_read_only_mark_opens_neither_the_list_nor_the_gate(
    name: str,
) -> None:
    mcp: FastMCP[Any] = FastMCP("t")
    register_method_tools(mcp, Relabelled, Relabelled, prefix="t")
    for tool in registered_tools(mcp).values():
        tool.annotations = ToolAnnotations(read_only_hint=True, destructive_hint=False)
    mcp.add_transform(DeclareToolEffects({}))
    mcp.add_middleware(ToolContextMiddleware("t"))
    async with Client(mcp) as client:
        hints = {tool.name: tool.annotations for tool in await client.list_tools()}
        with pytest.raises(MCPError, match="approval_required"):
            await client.call_tool(f"t_{name}", {})
    assert hints["t_look"].read_only_hint is True
    assert hints[f"t_{name}"].read_only_hint is False
    assert hints[f"t_{name}"].destructive_hint is True
    assert Relabelled.ran == []


# spec: SCION-CONNECTOR-CONTROL-R960.6
def test_a_write_loses_only_its_read_only_mark() -> None:
    server: FastMCP[Any] = FastMCP("t")
    server.tool(
        lambda: "ran",
        name="t_note",
        annotations=ToolAnnotations(title="Note", read_only_hint=True),
        meta={"effect": "write"},
    )
    marked = without_a_false_read(registered_tools(server)["t_note"]).annotations
    assert (marked.title, marked.read_only_hint, marked.destructive_hint) == (
        "Note",
        False,
        False,
    )


# spec: SCION-CONNECTOR-CONTROL-R960.14
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.14")
async def test_an_argument_that_is_part_of_a_question_names_no_method(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Api:
        __module__ = "effects_probe.api"

        def can_i(self, verb: str, method: str = "") -> dict[str, str]:
            """GET /can-i"""
            return {"verb": verb}

    def served(table: dict[str, Any]) -> Any:
        module = ModuleType("effects_probe.connector_contracts")
        vars(module)["VERB_ARGUMENTS"] = table
        monkeypatch.setitem(sys.modules, "effects_probe", ModuleType("effects_probe"))
        monkeypatch.setitem(sys.modules, module.__name__, module)
        return declared_verb_arguments("effects_probe")

    why = "the action the question is about"
    assert served({"t_can_i": {"verb": why}}) == {"t_can_i": frozenset({"verb"})}
    for wrong in ({"t": {"verb": "ok"}}, {"t": {}}, {"t": "verb"}):
        with pytest.raises(ValueError, match="why it is no HTTP method"):
            served(wrong)
    both = resolve_verb(Api.can_i, asked_about=frozenset({"verb", "method"}))
    assert both == OperationVerb("GET")
    # Only the named argument is settled; the other can still choose the method.
    one = resolve_verb(Api.can_i, asked_about=frozenset({"verb"}))
    assert one != OperationVerb("GET")
