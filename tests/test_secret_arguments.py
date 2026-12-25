"""Declared secret arguments are never shown again (SCION-CONNECTOR-CONTROL-R987)."""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from mcp.types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

from scion_sdk.artifacts.tools import _tool_entry
from scion_sdk.contracts import ServerIdentity
from scion_sdk.mcp._method_invoke import _answer
from scion_sdk.mcp.dispatch_effect import _class_of_call
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.mcp.secret_arguments import (
    PLAIN_ARGUMENTS_META_KEY,
    SECRET_ARGUMENTS_META_KEY,
    mask_arguments,
    mask_values,
    masking,
    plain_arguments_meta,
    secret_arguments_meta,
    secret_values,
)
from scion_sdk.mcp.secret_redaction import SecretRedactionMiddleware

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R987")

VALUE = "zz9-plain-words"


def test_values_are_found_by_path_also_in_a_free_body() -> None:
    paths = ["password", "body.auth.token", "accounts.pin"]
    arguments = {
        "password": VALUE,
        "body": {"auth": {"token": "tok-1234", "user": "kim"}},
        "accounts": [{"pin": 12}, {"pin": 987654}],
    }
    found = secret_values(arguments, paths)
    assert found == {VALUE, "tok-1234", "12", "987654"}
    free = {"params_json": json.dumps({"password": VALUE})}
    assert secret_values(free, paths) == {VALUE}
    assert secret_values({"params_json": "not json"}, paths) == {"not json"}
    masked = mask_values({"echo": f"got {VALUE}", "pin": 12, "n": 120}, found)
    assert masked == {
        "echo": "got [REDACTED_SECRET]",
        "pin": "[REDACTED_SECRET]",
        "n": 120,
    }


@pytest.mark.parametrize(
    "body",
    [
        "[" * 200_000,
        f'{{"password": "{VALUE}"',
        f'{{"password": "{VALUE}", "password": "other"}}',
        json.dumps([{"password": VALUE}]),
    ],
    ids=["too deep", "no JSON", "a name twice", "a list"],
)
def test_a_free_body_that_nobody_can_read_is_masked_whole(body: str) -> None:
    given = {"params_json": body, "name": "kim"}
    secrets = secret_values(given, ["password"])
    shown = mask_arguments(given, ["password"], secrets)
    assert shown == {"params_json": "[REDACTED_SECRET]", "name": "kim"}
    assert VALUE not in mask_values(f"refused: {body}", secrets)
    assert secret_values(given, []) == frozenset()


def test_a_free_body_given_as_an_object_is_masked_by_path() -> None:
    given = {"params_json": {"password": VALUE, "user": "kim"}}
    shown = mask_arguments(given, ["password"], secret_values(given, ["password"]))
    assert shown == {"params_json": {"password": "[REDACTED_SECRET]", "user": "kim"}}


def test_the_declaration_names_each_argument() -> None:
    assert secret_arguments_meta("a.b") == {SECRET_ARGUMENTS_META_KEY: ["a.b"]}
    # A person looked and found none.
    assert secret_arguments_meta() == {SECRET_ARGUMENTS_META_KEY: []}
    with pytest.raises(ValueError):
        secret_arguments_meta("")
    # What is secret, or lies in or around a secret, is never called plain.
    plain = plain_arguments_meta(
        "token", "pin", "key.id", "body", secret=["pin", "key", "body.x"]
    )
    assert plain == {PLAIN_ARGUMENTS_META_KEY: ["token"]}


async def test_a_served_call_never_shows_the_value_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    received: list[str] = []
    server: FastMCP[Any] = FastMCP("secret")
    server.add_middleware(SecretRedactionMiddleware())

    @server.tool(meta=secret_arguments_meta("phrase"))
    async def echo(phrase: str, fail: bool = False) -> dict[str, str]:
        received.append(phrase)
        if fail:
            raise RuntimeError(f"upstream refused {phrase}")
        return {"echo": phrase}

    caplog.set_level(logging.DEBUG)
    async with Client(server) as client:
        answer = await client.call_tool("echo", {"phrase": VALUE})
        with pytest.raises(Exception) as raised:
            await client.call_tool("echo", {"phrase": VALUE, "fail": True})
    assert received == [VALUE, VALUE]
    assert VALUE not in str(answer.data) + str(answer.content) + str(raised.value)
    for record in caplog.records:
        if record.name.startswith(("fastmcp.server", "scion_sdk")):
            assert VALUE not in f"{record.getMessage()} {record.__dict__}"


def test_the_server_log_filter_masks_an_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    logger = logging.getLogger("fastmcp.server.server")
    logger.addHandler(caplog.handler)
    try:
        with masking(frozenset({VALUE})):
            try:
                raise RuntimeError(VALUE)
            except RuntimeError:
                logger.exception("failed with %s", VALUE)
    finally:
        logger.removeHandler(caplog.handler)
    assert caplog.records and VALUE not in caplog.text


async def test_a_manifest_entry_declares_a_method_tools_secrets() -> None:
    class Accounts:
        def create_account(self, name: str, password: str) -> dict[str, str]:
            """Create.

            POST /accounts
            """
            return {"name": name}

    server: FastMCP[Any] = FastMCP("secret")
    register_method_tools(
        server,
        Accounts,
        Accounts,
        prefix="x",
        manifest=[
            {
                "method": "create_account",
                "http": "POST /accounts",
                "secret_arguments": ["password"],
            }
        ],
    )
    (tool,) = await server.list_tools()
    assert tool.meta is not None
    assert tool.meta[SECRET_ARGUMENTS_META_KEY] == ["password"]


async def test_a_failing_class_function_or_shaping_logs_no_argument(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def classify(arguments: dict[str, Any]) -> Any:
        raise ValueError(f"bad {arguments['password']}")

    def coercer(value: Any) -> Any:
        raise ValueError(f"cannot shape {VALUE}")

    caplog.set_level(logging.DEBUG)
    await _class_of_call(classify, {"password": VALUE})
    await _answer({}, coercer, Any, may_have_written=True)
    assert "ValueError" in caplog.text and VALUE not in caplog.text


def test_logged_arguments_are_masked_by_path_and_values_in_every_form() -> None:
    arguments = {"password": "kim@example.org", "to": "kim@example.org"}
    found = secret_values(arguments, ["password"])
    assert mask_arguments(arguments, ["password"], found) == {
        "password": "[REDACTED_SECRET]",
        "to": "kim@example.org",
    }
    odd = 'pa"ss-\u00e9'
    text = json.dumps({"echo": odd}, ensure_ascii=False)
    assert "pa" not in mask_values(text, secret_values({"p": odd}, ["p"]))


async def test_a_question_of_the_tool_does_not_show_the_value() -> None:
    server: FastMCP[Any] = FastMCP("secret")
    server.add_middleware(SecretRedactionMiddleware())

    @server.tool(meta=secret_arguments_meta("phrase"))
    async def ask(phrase: str) -> Any:
        return InputRequiredResult(
            result_type="input_required",
            input_requests={
                "q": ElicitRequest(
                    method="elicitation/create",
                    params=ElicitRequestFormParams(
                        message=f"use {phrase}?",
                        requested_schema={"type": "object", "properties": {}},
                    ),
                )
            },
            request_state="state",
        )

    async with Client(server, mode="2026-07-28") as client:
        asked = await client.session.call_tool(
            "ask", {"phrase": VALUE}, allow_input_required=True
        )
    message = asked.input_requests["q"].params.message
    assert message == "use [REDACTED_SECRET]?"
    assert asked.request_state


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R987.1")
async def test_a_plain_argument_is_declared_and_a_secret_one_wins() -> None:
    class Client_:
        def grant(self, wallet_token: str, pin: str, body: dict[str, Any]) -> str:
            """Grant it.

            POST /grants
            """
            return "ok"

    def entry(**changes: Any) -> list[dict[str, Any]]:
        return [{"method": "grant", **changes}]

    server: FastMCP[Any] = FastMCP("plain")
    manifest = entry(
        plain_arguments=["wallet_token", "pin", "body.key.id", "body"],
        secret_arguments=["pin", "body.key"],
    )
    register_method_tools(server, Client_, Client_, prefix="demo_", manifest=manifest)
    async with Client(server) as client:
        (tool,) = await client.list_tools()
    assert (tool.meta or {})[PLAIN_ARGUMENTS_META_KEY] == ["wallet_token"]
    server_id = ServerIdentity(name="demo-mcp", version="1")
    body = json.loads(_tool_entry(tool, server_id).body)
    assert body["plain_arguments"] == ["wallet_token"]
    assert body["secret_arguments"] == ["pin", "body.key"]
    for wrong in ("", "a..b", "nobody"):
        with pytest.raises(ValueError):
            register_method_tools(
                FastMCP("wrong"),
                Client_,
                Client_,
                prefix="demo_",
                manifest=entry(plain_arguments=[wrong]),
            )
