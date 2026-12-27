"""The type in the contract of a service tells an identifier from a secret (R025.7.10)."""

from __future__ import annotations

import json
import sys
from types import ModuleType
from typing import Annotated, Any

import httpx2
import pytest
from fastmcp import Client, FastMCP
from fastmcp.server.providers.openapi import OpenAPIProvider
from pydantic import BaseModel, Field

from scion_sdk.mcp.plain_types import (
    PLAIN_FIELD_MASKED,
    PLAIN_FIELD_TYPED,
    PLAIN_FIELD_UNKNOWN,
    PLAIN_TOOL_TWICE,
    PLAIN_TYPE_MASKED,
    PLAIN_TYPE_UNKNOWN,
    PlainTable,
    declared_plain_types,
    plain_table,
)
from scion_sdk.mcp.secret_redaction import install, plain_table_of
from scion_sdk.plain_places import PlainPlaces, opens_something
from scion_sdk.privacy import sanitize_tool_response
from scion_sdk.testing.secret_answers import secret_answers
from scion_sdk.upstream_wire import UPSTREAM_META_KEY

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.7.10")
REASON = "the primary key of a user"
MASKED = "[REDACTED_SECRET]"
KNOWN = "ghp_" + "a" * 36
STATED = {"UserToken": REASON}
OPENING = [
    "ApiToken",
    "VaultToken",
    "RootToken",
    "AdminToken",
    "DeployToken",
    "RunnerToken",
    "RegistrationToken",
    "IdToken",
    "MagicLinkToken",
    "MfaToken",
    "ImpersonationToken",
    "ActivationToken",
]
TYPES: dict[str, Any] = {
    "UserToken": {"type": "string", "description": "The primary key for users."},
    "SessionPrivateToken": {
        "type": "string",
        "description": "The credential that a client sends to authenticate.",
    },
    "RowToken": {"type": "string", "description": "The bearer value of a row."},
}


def _ref(name: str, **more: Any) -> dict[str, Any]:
    return {"$ref": f"#/components/schemas/{name}", **more}


def _record(**fields: Any) -> dict[str, Any]:
    return {"type": "object", "properties": fields}


def _described(answer: dict[str, Any], **types: Any) -> dict[str, Any]:
    good = {"description": "ok", "content": {"application/json": {"schema": answer}}}
    get = {"operationId": "get_user", "responses": {"200": good}}
    return {
        "openapi": "3.1.0",
        "info": {"title": "demo", "version": "1"},
        "paths": {"/user": {"get": get}},
        "components": {"schemas": {**TYPES, **types}},
    }


def _server(
    document: dict[str, Any], answer: Any, stated: dict[str, str], mounted: bool = True
) -> FastMCP[Any]:
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json=answer))
    client = httpx2.AsyncClient(base_url="https://demo.example", transport=transport)
    inner: FastMCP[Any] = FastMCP("backend")
    inner.add_provider(OpenAPIProvider(document, client=client))
    if not mounted:
        install(inner, plain_types=stated)
        return inner
    server: FastMCP[Any] = FastMCP("demo")
    server.mount(inner, namespace="demo")
    install(server, plain_types=stated)
    return server


async def _shown(server: FastMCP[Any]) -> Any:
    """The answer as the caller reads it, the same in both of its forms."""
    async with Client(server) as client:
        (tool,) = await client.list_tools()
        result = await client.call_tool(tool.name)
    assert json.loads(result.content[0].text) == result.structured_content  # type: ignore[union-attr]
    return result.structured_content


@pytest.mark.parametrize("mounted", [True, False])
async def test_the_type_decides_and_not_the_name(mounted: bool) -> None:
    session = _record(token=_ref("SessionPrivateToken"), owner=_ref("UserToken"))
    answer = _record(
        token=_ref("UserToken"),
        session=session,
        friends={"type": "array", "items": _record(token=_ref("UserToken"))},
        user_tokens={"type": "array", "items": _ref("UserToken")},
        note=_record(token={"type": "string"}),
    )
    sent = {
        "token": "user-1",
        "session": {"token": "opens-it", "owner": "user-1", "user_token": "extra"},
        "friends": [{"token": "user-2"}, {"token": KNOWN}],
        "user_tokens": ["user-3"],
        "note": {"token": "bare"},
        "user_token": "nobody-described-it",
    }
    shown = await _shown(_server(_described(answer), sent, STATED, mounted))
    assert shown == {
        "token": "user-1",
        "session": {"token": MASKED, "owner": "user-1", "user_token": MASKED},
        "friends": [{"token": "user-2"}, {"token": shown["friends"][1]["token"]}],
        "user_tokens": ["user-3"],
        "note": {"token": MASKED},
        "user_token": MASKED,
    }
    assert KNOWN not in str(shown)


async def test_a_list_at_the_root_is_read_in_both_forms() -> None:
    answer = {"type": "array", "items": _record(token=_ref("UserToken"))}
    server = _server(_described(answer), [{"token": "user-1"}], STATED)
    assert await _shown(server) == {"result": [{"token": "user-1"}]}


type UserToken = Annotated[str, Field(description="The primary key for users.")]


class User(BaseModel):
    token: UserToken


async def test_a_list_that_only_the_structured_form_wraps() -> None:
    server: FastMCP[Any] = FastMCP("demo")

    @server.tool
    def list_users() -> list[User]:
        """List the users."""
        return [User(token="user-1"), User(token="user-2")]

    install(server, plain_types=STATED)
    async with Client(server) as client:
        result = await client.call_tool("list_users")
    users = [{"token": "user-1"}, {"token": "user-2"}]
    assert json.loads(result.content[0].text) == users  # type: ignore[union-attr]
    assert result.structured_content == {"result": users}


async def test_a_renamed_type_is_masked_and_the_check_names_it() -> None:
    renamed = {"UserKeyToken": TYPES["UserToken"]}
    document = _described(_record(token=_ref("UserKeyToken")), **renamed)
    server = _server(document, {"token": "user-1"}, STATED)
    assert await _shown(server) == {"token": MASKED}
    (fault,) = plain_table_of(server).faults
    assert fault.startswith(f"{PLAIN_TYPE_UNKNOWN} UserToken")


@pytest.mark.parametrize("name", ["SessionPrivateToken", "RowToken"])
async def test_the_type_of_a_credential_cannot_be_stated(name: str) -> None:
    document = _described(_record(token=_ref(name)))
    server = _server(document, {"token": "opens-it"}, {name: REASON})
    assert await _shown(server) == {"token": MASKED}
    (fault,) = plain_table_of(server).faults
    assert fault.startswith(f"{PLAIN_TYPE_MASKED} {name}")


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("AppSessionToken", "The primary key for users."),
        ("ApiKeyToken", "The primary key for keys."),
        ("BetaKeyToken", "The primary key for audit logs."),
        ("OAuthToken", "The primary key of a grant."),
        ("AccessToken", "The primary key of a row."),
        ("Token", "The primary key of a row."),
        ("RowToken", ""),
        *((name, "The primary key of a row.") for name in OPENING),
        ("apitoken", "The primary key of a row."),
        ("RowToken", "Sent in the Authorization header."),
        ("RowToken", "Never authenticates anything."),
        ("RowToken", "The user's password."),
        ("RowToken", "A shared secret."),
    ],
)
def test_a_type_in_doubt_opens_something(name: str, text: str) -> None:
    assert opens_something(name, {"type": "string", "description": text})


@pytest.mark.parametrize("name", ["UserToken", "MediaFileToken", "AuthorToken"])
def test_the_type_of_a_record_opens_nothing(name: str) -> None:
    text = "The primary key of an author."
    assert not opens_something(name, {"type": "string", "description": text})


def _masks(field: dict[str, Any], value: Any = "user-1", **types: Any) -> bool:
    schema = {**_record(token=field), "$defs": {**TYPES, **types}}
    schema = json.loads(json.dumps(schema).replace("#/components/schemas/", "#/$defs/"))
    places = PlainPlaces.in_answer(schema, STATED)
    shown = sanitize_tool_response({"token": value}, plain=places)
    assert shown["token"] in (value, MASKED)
    return shown["token"] == MASKED


def test_every_form_of_a_place_must_be_the_identifier() -> None:
    assert not _masks({"anyOf": [{"type": "null"}, _ref("UserToken")]})
    assert not _masks({"allOf": [_ref("UserToken")], "description": "The owner."})
    assert _masks({"oneOf": [_ref("UserToken"), {"type": "string"}]})
    assert _masks({"oneOf": [_ref("UserToken"), _ref("SessionPrivateToken")]})
    assert _masks({"anyOf": [_ref("UserToken"), {}]})
    assert _masks(_ref("UserToken", description="The credential of the session."))
    assert _masks(_ref("Alias"), Alias=_ref("UserToken", description="A secret."))
    assert _masks(_ref("Missing"))
    assert _masks(_ref("Loop"), Loop=_ref("Loop"))
    assert _masks({"type": "null"})


def test_another_value_than_the_described_one_is_masked() -> None:
    assert _masks(_ref("UserToken"), {"inner": "opens-it"})
    assert _masks(_ref("UserToken"), ["opens-it"])
    assert _masks(_ref("UserToken"), UserToken={**TYPES["UserToken"], "type": "object"})


def test_an_open_form_beside_the_record_leaves_the_field_masked() -> None:
    record = {**_record(token={"$ref": "#/$defs/UserToken"})}
    schema = {"anyOf": [record, {"type": "object"}], "$defs": TYPES}
    places = PlainPlaces.in_answer(schema, STATED)
    assert sanitize_tool_response({"token": "x"}, plain=places) == {"token": MASKED}
    # Nobody knows what the field is in a form that does not name it.
    schema["anyOf"][1] = _record(reason={"type": "string"})
    places = PlainPlaces.in_answer(schema, STATED)
    assert sanitize_tool_response({"token": "x"}, plain=places) == {"token": MASKED}
    # A form that says itself that it holds no other field cannot hold it.
    shut = {**_record(reason={"type": "string"}), "additionalProperties": False}
    schema["anyOf"][1] = {**shut, "patternProperties": {"^t": {}}}
    places = PlainPlaces.in_answer(schema, STATED)
    assert sanitize_tool_response({"token": "x"}, plain=places) == {"token": MASKED}
    schema["anyOf"][1] = shut
    places = PlainPlaces.in_answer(schema, STATED)
    assert sanitize_tool_response({"token": "x"}, plain=places) == {"token": "x"}
    schema["anyOf"][1] = {"type": "null"}
    places = PlainPlaces.in_answer(schema, STATED)
    assert sanitize_tool_response({"token": "x"}, plain=places) == {"token": "x"}


@pytest.mark.parametrize(
    "more",
    [
        {"patternProperties": {"^t": {"$ref": "#/$defs/SessionPrivateToken"}}},
        {"if": _record(kind={"const": "s"}), "then": _record(token={"type": "string"})},
        {"else": _record(token={"type": "string"})},
        {"dependentSchemas": {"kind": _record(token={"type": "string"})}},
        {"allOf": [{"if": {}, "then": _record(token={"type": "string"})}]},
        {"allOf": [{"patternProperties": {"^t": {"type": "string"}}}]},
    ],
)
async def test_a_condition_or_a_pattern_beside_the_type_leaves_it_masked(
    more: dict[str, Any],
) -> None:
    text = {"type": "string"}
    record = _record(token={"$ref": "#/$defs/UserToken"}, file_token=text)
    places = PlainPlaces.in_answer(
        {**record, **more, "$defs": TYPES}, STATED, ["file_token"]
    )
    value = {"token": "user-1", "file_token": "file-1"}
    assert sanitize_tool_response(value, plain=places) == dict.fromkeys(value, MASKED)
    assert not places.shown_names


@pytest.mark.parametrize(
    "name",
    [
        "password",
        "apiKey",
        "secret",
        "credentials",
        "cookie",
        "token_value",
        "access_token",
        "refreshToken",
        "deploy_token",
        "session_tokens",
        "dsn",
    ],
)
def test_the_name_of_a_certain_secret_outweighs_every_type(name: str) -> None:
    typed: dict[str, Any] = {"$ref": "#/$defs/UserToken"}
    listed = name.endswith("s") and name != "credentials"
    field = {"type": "array", "items": typed} if listed else typed
    schema = {**_record(**{name: field}), "$defs": TYPES}
    places = PlainPlaces.in_answer(schema, STATED)
    value = ["opens-it"] if listed else "opens-it"
    assert sanitize_tool_response({name: value}, plain=places) == {name: MASKED}
    assert not places.shows_any
    assert not places.shown_names


def test_a_record_that_holds_itself_is_read_at_every_depth() -> None:
    node = _record(
        user_token={"$ref": "#/$defs/UserToken"},
        replies={"type": "array", "items": {"$ref": "#/$defs/Node"}},
    )
    places = PlainPlaces.in_answer(
        {"$ref": "#/$defs/Node", "$defs": {**TYPES, "Node": node}}, STATED
    )
    value = {"user_token": "a", "replies": [{"user_token": "b", "replies": []}]}
    assert sanitize_tool_response(value, plain=places) == value
    assert next(iter(places.paths())) == ("replies[].user_token", "UserToken")


def test_an_identifier_in_a_list_of_secrets_stays() -> None:
    entry = _record(token={"$ref": "#/$defs/UserToken"}, code={"type": "string"})
    schema = {**_record(tokens={"type": "array", "items": entry}), "$defs": TYPES}
    places = PlainPlaces.in_answer(schema, STATED)
    shown = sanitize_tool_response(
        {"tokens": [{"token": "user-1", "code": "opens-it"}]}, plain=places
    )
    assert shown == {"tokens": [{"token": "user-1", "code": MASKED}]}


async def test_the_check_reads_the_places_of_the_mask() -> None:
    def server(answer: dict[str, Any]) -> FastMCP[Any]:
        return _server(_described(answer), {}, STATED, mounted=False)

    async def found(mcp: FastMCP[Any]) -> list[str]:
        tools = await mcp.list_tools(run_middleware=False)
        for tool in tools:
            tool.annotations, tool.meta = None, {"effect": "read"}
        return secret_answers(tools, plain=plain_table_of(mcp).places)

    one = _record(token=_ref("UserToken"))
    assert await found(server(one)) == []
    # Plain at one place is not plain at the other.
    both = _record(user=one, session=_record(token=_ref("SessionPrivateToken")))
    assert await found(server(both)) == ["SECRET_IN_READ get_user: token"]


async def _by_hand(answer: dict[str, Any], *paths: str) -> PlainTable:
    server = _server(_described(answer), {}, {})
    tools = await server.list_tools(run_middleware=False)
    fields = {"demo_get_user": dict.fromkeys(paths, REASON)}
    return await plain_table(tools, fields, STATED)


async def test_a_text_without_a_type_is_stated_by_its_full_path() -> None:
    text = {"type": ["string", "null"]}
    result = _record(entity_token=text, file_tokens={"type": "array", "items": text})
    answer = _record(
        user=_record(token=_ref("UserToken")),
        jobs={"type": "array", "items": _record(result=result, entity_token=text)},
    )
    table = await _by_hand(
        answer, "jobs[].result.entity_token", "jobs[].result.file_tokens[]"
    )
    assert table.faults == ()
    places = table.of("demo_get_user")
    value = {
        "user": {"token": "user-1"},
        "jobs": [
            {
                "result": {"entity_token": "file-1", "file_tokens": ["file-2"]},
                "entity_token": "another-place",
            },
            {"result": {"entity_token": KNOWN}},
        ],
        "result": {"entity_token": "another-place"},
    }
    shown = sanitize_tool_response(value, plain=places)
    assert shown["user"] == value["user"]
    assert shown["jobs"][0]["result"] == value["jobs"][0]["result"]  # type: ignore[index]
    assert shown["jobs"][0]["entity_token"] == MASKED
    assert KNOWN not in str(shown)
    assert shown["result"] == {"entity_token": MASKED}
    assert ("jobs[].result.entity_token", "stated by hand") in list(places.paths())


@pytest.mark.parametrize(
    ("path", "field", "code"),
    [
        ("entity_token", _ref("SessionPrivateToken"), PLAIN_FIELD_TYPED),
        ("entity_token", _ref("UserKeyToken"), PLAIN_FIELD_TYPED),
        ("token", {"type": "string"}, PLAIN_FIELD_UNKNOWN),
        ("jobs[].entity_token", {"type": "string"}, PLAIN_FIELD_UNKNOWN),
        ("entity_token", {"type": "object"}, PLAIN_FIELD_MASKED),
        ("entity_token", {}, PLAIN_FIELD_MASKED),
        (
            "entity_token",
            {"type": "string", "description": "The credential."},
            PLAIN_FIELD_MASKED,
        ),
        (
            "entity_token",
            {"oneOf": [{"type": "string"}, _ref("RowToken")]},
            PLAIN_FIELD_TYPED,
        ),
    ],
)
async def test_an_entry_by_hand_never_outweighs_the_schema(
    path: str, field: dict[str, Any], code: str
) -> None:
    renamed = {"UserKeyToken": TYPES["UserToken"]}
    server = _server(_described(_record(entity_token=field), **renamed), {}, {})
    tools = await server.list_tools(run_middleware=False)
    table = await plain_table(tools, {"demo_get_user": {path: REASON}}, {})
    (fault,) = table.faults
    assert fault.startswith(f"{code} demo_get_user: {path}")
    shown = sanitize_tool_response(
        {"entity_token": "x"}, plain=table.of("demo_get_user")
    )
    assert shown == {"entity_token": MASKED}


async def test_a_path_in_an_answer_without_a_schema_is_named() -> None:
    server: FastMCP[Any] = FastMCP("demo")

    @server.tool
    def get_user() -> dict[str, Any]:
        """Read a user."""
        return {"jobs": [{"file_token": "file-1"}]}

    tools = await server.list_tools(run_middleware=False)
    entries = {"get_user": {"jobs[].file_token": REASON}}
    (fault,) = (await plain_table(tools, entries, {})).faults
    assert fault.startswith(f"{PLAIN_FIELD_UNKNOWN} get_user: jobs[].file_token")
    by_name = await plain_table(tools, {"get_user": {"fileToken": REASON}}, {})
    assert by_name.faults == ()
    assert by_name.of("get_user").names == {"file_token"}


async def test_an_upstream_states_no_type() -> None:
    server = _server(_described(_record(token=_ref("UserToken"))), {}, {}, False)
    tools = await server.list_tools(run_middleware=False)
    assert (await plain_table(tools, {}, STATED)).places
    # The mark alone denies, whatever the class of the tool is.
    tools[0].meta = {UPSTREAM_META_KEY: {"namespace": "other"}}
    assert not (await plain_table(tools, {}, STATED)).places


async def test_an_upstream_behind_a_mount_states_no_type() -> None:
    server = _server(_described(_record(token=_ref("UserToken"))), {}, {})
    tools = await server.list_tools(run_middleware=False)
    (behind,) = await tools[0]._server.list_tools(run_middleware=False)
    behind.meta = {UPSTREAM_META_KEY: {"namespace": "other"}}
    assert UPSTREAM_META_KEY not in (tools[0].meta or {})
    assert not (await plain_table(tools, {}, STATED)).places


def _pair(first: dict[str, Any], second: dict[str, Any], answer: Any) -> FastMCP[Any]:
    """A server that mounts two others, each with a tool of the same name."""
    server: FastMCP[Any] = FastMCP("demo")
    for described in (first, second):
        transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json=answer))
        client = httpx2.AsyncClient(
            base_url="https://demo.example", transport=transport
        )
        inner: FastMCP[Any] = FastMCP("backend")
        inner.add_provider(OpenAPIProvider(_described(described), client=client))
        server.mount(inner)
    return server


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("nested", [False, True])
async def test_a_name_that_two_tools_share_shows_nothing(
    turned: bool, nested: bool
) -> None:
    session = _record(token=_ref("SessionPrivateToken"), file_token={"type": "string"})
    user = _record(token=_ref("UserToken"), file_token={"type": "string"})
    pair = (user, session) if turned else (session, user)
    server = _pair(*pair, {"token": "opens-it", "file_token": "opens-it"})
    name = "get_user"
    if nested:
        outer: FastMCP[Any] = FastMCP("outer")
        outer.mount(server, namespace="demo")
        server, name = outer, "demo_get_user"
    install(server, plain_types=STATED, plain_fields={name: {"file_token": REASON}})
    async with Client(server) as client:
        shown = (await client.call_tool(name)).structured_content
    assert shown == {"token": MASKED, "file_token": MASKED}
    table = plain_table_of(server)
    assert not table.of(name).shows_any
    assert not table.of(name).names
    assert any(f.startswith(f"{PLAIN_TOOL_TWICE} {name}: ") for f in table.faults)


async def test_a_mount_that_changes_the_answer_leaves_it_masked() -> None:
    server = _server(_described(_record(token=_ref("UserToken"))), {}, STATED)
    (tool,) = await server.list_tools(run_middleware=False)
    assert (await plain_table([tool], {}, STATED)).places
    tool.output_schema = _record(token={"type": "string"})
    assert not (await plain_table([tool], {}, STATED)).places
    entry = {tool.name: {"file_token": REASON}}
    (fault, _) = sorted((await plain_table([tool], entry, STATED)).faults)
    assert fault.startswith(f"{PLAIN_FIELD_MASKED} demo_get_user")


def test_a_statement_has_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    contracts = ModuleType("democonn.connector_contracts")
    monkeypatch.setitem(sys.modules, "democonn", ModuleType("democonn"))
    monkeypatch.setitem(sys.modules, "democonn.connector_contracts", contracts)
    vars(contracts)["PLAIN_TYPES"] = STATED
    assert declared_plain_types("democonn") == STATED
    vars(contracts)["PLAIN_TYPES"] = {"UserToken": "harmless"}
    with pytest.raises(ValueError, match="half a sentence"):
        declared_plain_types("democonn")
    assert PlainTable().of("get_user").names == frozenset()
