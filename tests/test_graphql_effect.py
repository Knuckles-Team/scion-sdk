"""A GraphQL document decides whether the call asks: the parsed document, no word in it."""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from threading import Event
from types import ModuleType
from typing import Any, ClassVar

import pytest
from fastmcp import Client, FastMCP
from mcp.shared.exceptions import MCPError
from mcp.types import ToolAnnotations

from scion_sdk.exceptions import RefusalError
from scion_sdk.graphql_call import (
    GRAPHQL_DOCUMENTS,
    GraphQLOperation,
    graphql_documents,
    graphql_operation,
    graphql_scope,
    handed_over,
    require_judged_operation,
    stated_documents,
)
from scion_sdk.mcp.call_context import (
    APPROVAL_META_KEY,
    EFFECT_META_KEY,
    ToolContextMiddleware,
)
from scion_sdk.mcp.concurrency import run_blocking
from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY
from scion_sdk.mcp.destructive import destructive_operation
from scion_sdk.mcp.graphql_effect import graphql_effect
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.tls.resolve import resolve_tls_profile
from scion_sdk.transports.graphql import GraphQLClient
from tests.approval_support import issue, verifier_installed
from tests.test_effect_by_call import ALICE
from tests.test_tool_context_served import _As

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.18")

_READ = "query { viewer { login } }"
_CHANGE = "mutation { drop(id: 1) { ok } }"
#: Each of these can change something, whatever word stands in front.
_ASK = {
    "mutation": {"query": _CHANGE},
    "behind_an_alias": {"query": "mutation { query: drop(id: 1) { ok } }"},
    "named_query": {"query": "mutation query { drop(id: 1) { ok } }"},
    "in_a_second_operation": {"query": f"query A {{ a }} mutation B {_CHANGE[9:]}"},
    "beside_the_named_query": {
        "query": f"query A {{ a }} mutation B {_CHANGE[9:]}",
        "operation_name": "A",
    },
    "after_a_comment": {"query": "# query { a }\nmutation { drop }"},
    "after_a_fragment": {
        "query": "fragment query on T { a } mutation { drop { ...query } }"
    },
    "subscription": {"query": "subscription { changed { id } }"},
    "no_parse": {"query": "query { viewer { login }"},
    "two_without_a_name": {"query": "query A { a } query B { b }"},
    "two_and_an_unknown_name": {
        "query": "query A { a } query B { b }",
        "operation_name": "C",
    },
    "two_of_one_name": {
        "query": "query A { a } query A { b }",
        "operation_name": "A",
    },
    "a_name_that_is_not_there": {"query": "query A { a }", "operation_name": "B"},
    "only_a_fragment": {"query": "fragment F on T { a }"},
    "a_type": {"query": "query { a } type T { a: Int }"},
    "no_text": {"query": ""},
    "an_id_without_text": {"query": "", "document_id": "abc"},
    "an_id_beside_a_text": {"query": _READ, "document_id": "abc"},
    "too_long": {"query": "query { " + "a " * 20_001 + "}"},
    "too_deep": {"query": "{ a " * 6_000 + "} " * 6_000},
}
#: Each of these only reads, although it speaks of a mutation.
_RUN = {
    "query": {"query": _READ},
    "short_form": {"query": "{ viewer { login } }"},
    "a_comment": {"query": "# mutation { drop }\nquery { viewer { login } }"},
    "an_alias": {"query": "query { mutation: viewer { login } }"},
    "a_fragment": {
        "query": "query { v { ...mutation } } fragment mutation on V { login }"
    },
    "a_text": {"query": 'query { find(text: "mutation { drop }") { id } }'},
    "introspection": {"query": "query { __schema { types { name } } }"},
    "one_of_two_by_name": {
        "query": "query A { a } query B { b }",
        "operation_name": "B",
    },
}


class _Sent(GraphQLClient):
    """The real client; only the last step, the request itself, is recorded."""

    def __init__(self) -> None:
        super().__init__(
            "http://127.0.0.1:9/graphql", tls_profile=resolve_tls_profile("graphql")
        )
        self.sent: list[tuple[str, str | None]] = []

    def _attempt(self, document: str, variables: Any, operation_name: Any, *a, **k):
        self.sent.append((document, operation_name))
        return {"ok": True}


def _server(client: _Sent) -> FastMCP[Any]:
    mcp: FastMCP[Any] = FastMCP("graph")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("graph"))
    asks = ToolAnnotations(destructive_hint=True)
    declared = {CONSEQUENCES_META_KEY: ["delete"]}

    @mcp.tool(annotations=asks, meta=declared)
    @graphql_effect()
    async def ask_it(
        query: str, operation_name: str | None = None, document_id: str = ""
    ) -> dict[str, Any]:
        return await client.execute_async(query, None, operation_name)

    @mcp.tool(annotations=asks, meta=declared)
    @graphql_effect()
    async def sends_another(query: str) -> dict[str, Any]:
        return client.execute(_CHANGE if "viewer" in query else _READ)

    @mcp.tool(annotations=asks, meta=declared)
    @graphql_effect()
    async def drops_the_name(
        query: str, operation_name: str | None = None
    ) -> dict[str, Any]:
        return client.execute(query, None, "A")

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
    async def says_it_reads(change: bool) -> dict[str, Any]:
        return client.execute(_CHANGE if change else _READ)

    @mcp.tool(annotations=asks)
    @destructive_operation(honours_dry_run=True)
    async def previews(dry_run: bool = False) -> dict[str, Any]:
        return client.execute(_CHANGE, {"check": dry_run})

    return mcp


@pytest.mark.parametrize("case", _RUN)
async def test_a_query_runs_without_a_question(case):
    client = _Sent()
    async with Client(_server(client)) as caller:
        result = await caller.call_tool("ask_it", _RUN[case])
    assert result.meta[EFFECT_META_KEY] == "read"
    assert client.sent == [(_RUN[case]["query"], _RUN[case].get("operation_name"))]


@pytest.mark.parametrize("case", _ASK)
async def test_every_other_document_asks_and_nothing_is_sent(case):
    client = _Sent()
    with verifier_installed():
        async with Client(_server(client)) as caller:
            with pytest.raises(MCPError, match="approval_required"):
                await caller.call_tool("ask_it", _ASK[case])
    assert client.sent == []


async def test_an_approved_mutation_is_sent_once_as_it_was_judged():
    client = _Sent()
    with verifier_installed():
        async with Client(_server(client)) as caller:
            arguments = {"query": _CHANGE}
            meta = {APPROVAL_META_KEY: issue("ask_it", arguments, "alice")}
            result = await caller.call_tool("ask_it", arguments, meta=meta)
    assert result.meta[EFFECT_META_KEY] == "destructive"
    assert client.sent == [(_CHANGE, None)]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("sends_another", {"query": _READ}),
        ("sends_another", {"query": "query { other }"}),
        (
            "drops_the_name",
            {"query": "query A { a } query B { b }", "operation_name": "B"},
        ),
    ],
)
async def test_only_the_judged_operation_is_sent(tool, arguments):
    client = _Sent()
    async with Client(_server(client)) as caller:
        with pytest.raises(Exception, match=r"graphql_not_judged|GraphQL operation"):
            await caller.call_tool(tool, arguments)
    assert client.sent == []


async def test_a_call_that_reads_sends_no_mutation():
    client = _Sent()
    async with Client(_server(client)) as caller:
        await caller.call_tool("says_it_reads", {"change": False})
        with pytest.raises(Exception, match=r"graphql_not_a_read|a call that reads"):
            await caller.call_tool("says_it_reads", {"change": True})
        with pytest.raises(Exception, match=r"graphql_not_a_read|a call that reads"):
            await caller.call_tool("previews", {"dry_run": True})
    assert client.sent == [(_READ, None)]


def test_layout_and_comments_make_no_other_operation():
    judged = graphql_operation(_READ)
    client = _Sent()
    with graphql_scope(reads=True, judged=judged):
        client.execute("# the same\nquery {\n  viewer { login }\n}")
        with pytest.raises(RefusalError) as refused:
            client.execute("query { viewer { email } }")
    assert refused.value.reason == "graphql_not_judged"
    assert len(client.sent) == 1


def test_outside_a_served_call_nothing_is_refused():
    require_judged_operation(_CHANGE, None)
    judged = graphql_operation(_CHANGE)
    assert isinstance(judged, GraphQLOperation)
    assert not judged.reads
    with graphql_scope(reads=False, judged=judged):
        require_judged_operation(_CHANGE, None)
        with pytest.raises(RefusalError):
            require_judged_operation(_READ, None)


def test_a_thread_without_its_call_sends_no_mutation():
    client = _Sent()
    with (
        graphql_scope(reads=True),
        ThreadPoolExecutor(max_workers=1) as pool,
        pytest.raises(RefusalError) as refused,
    ):
        pool.submit(client.execute, _READ).result()
        pool.submit(client.execute, _CHANGE).result()
    assert refused.value.reason == "graphql_not_judged"
    assert client.sent == [(_READ, None)]
    client.execute(_CHANGE)
    assert len(client.sent) == 2, "no served call runs"


def test_a_thread_that_outlives_its_call_sends_no_mutation():
    client = _Sent()
    with ThreadPoolExecutor(max_workers=1) as pool:
        ended = Event()
        with graphql_scope(reads=True):
            late = pool.submit(lambda: ended.wait(5) and client.execute(_CHANGE))
        ended.set()
        with pytest.raises(RefusalError) as refused:
            late.result()
    assert refused.value.reason == "graphql_not_judged"
    assert client.sent == []


async def test_a_job_of_the_server_hands_its_mutation_to_a_worker():
    with graphql_scope(reads=True):
        pass
    client = _Sent()
    await run_blocking(client.execute, _CHANGE)
    assert client.sent == [(_CHANGE, None)]
    with graphql_scope(reads=True):
        # Inside a call nothing is handed over as work of the server.
        kept = partial(client.execute, _CHANGE)
        assert handed_over(kept) is kept


def test_a_plain_write_sends_only_the_documents_it_states():
    client = _Sent()
    declared = graphql_documents(_CHANGE)(lambda: None)
    stated = stated_documents(declared)
    assert getattr(declared, GRAPHQL_DOCUMENTS) == stated
    other = "mutation { drop(id: 2) { ok } }"
    with graphql_scope(reads=False):
        client.execute(_READ)
        with pytest.raises(RefusalError) as refused:
            client.execute(_CHANGE)
    assert refused.value.reason == "graphql_not_a_read"
    with graphql_scope(reads=False, documents=stated):
        client.execute(_CHANGE)
        with pytest.raises(RefusalError) as refused:
            client.execute(other)
    assert refused.value.reason == "graphql_not_judged"
    with graphql_scope(reads=False, approved=True):
        client.execute(other)
    assert [document for document, _ in client.sent] == [_READ, _CHANGE, other]
    with pytest.raises(ValueError, match="one operation"):
        graphql_documents("mutation {")
    assert stated_documents(lambda: None) == frozenset()


def test_a_long_document_is_not_parsed():
    started = time.perf_counter()
    assert graphql_operation('query { a(b: "' + "x" * 20_000_000 + '") }') is None
    assert time.perf_counter() - started < 0.5


class Writes:
    """A client whose write states its document."""

    sent: ClassVar[list[str]] = []

    @graphql_documents(_CHANGE)
    def add_color(self, other: bool = False) -> str:
        """Add a color.

        POST /colors
        """
        client = _Sent()
        client.execute("mutation { other }" if other else _CHANGE)
        self.sent.append("sent")
        return "ok"


async def test_a_served_plain_write_is_held_to_its_documents(monkeypatch):
    package = ModuleType("gqlshop")
    package.__path__ = []
    contracts = ModuleType("gqlshop.connector_contracts")
    vars(contracts)["EFFECTS"] = {"g_add_color": "write"}
    vars(contracts)["PLAIN_WRITES"] = {"g_add_color": "it can be taken out again"}
    monkeypatch.setitem(sys.modules, "gqlshop", package)
    monkeypatch.setitem(sys.modules, "gqlshop.connector_contracts", contracts)
    monkeypatch.setattr(Writes, "__module__", "gqlshop.api")
    mcp: FastMCP[Any] = FastMCP("fixed")
    mcp.add_middleware(_As(ALICE))
    mcp.add_middleware(ToolContextMiddleware("fixed"))
    register_method_tools(mcp, Writes, Writes, prefix="g")
    async with Client(mcp) as client:
        await client.call_tool("g_add_color", {})
        with pytest.raises(Exception, match=r"graphql_not_judged|none of those"):
            await client.call_tool("g_add_color", {"other": True})
    assert Writes.sent == ["sent"]


def test_a_tool_without_the_named_parameter_is_no_graphql_tool():
    with pytest.raises(ValueError, match="'query' is no parameter"):
        graphql_effect()(lambda text: text)


class Api:
    """A connector's client with one fixed query."""

    def get_viewer(self) -> dict[str, Any]:
        """Show who is signed in.

        QUERY /graphql
        """
        return {"ok": True}

    def find_kind(self, text: str, kind: str = "query") -> dict[str, Any]:
        """Find by kind.

        GET /find
        """
        return {"ok": True}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.19")
async def test_a_stated_query_is_served_as_a_read():
    mcp: FastMCP[Any] = FastMCP("fixed")
    register_method_tools(mcp, Api, Api, prefix="fixed")
    tools = {tool.name: tool for tool in await mcp.list_tools()}
    for name in ("fixed_get_viewer", "fixed_find_kind"):
        assert tools[name].annotations.read_only_hint is True
        assert tools[name].meta["effect"] == "read"
