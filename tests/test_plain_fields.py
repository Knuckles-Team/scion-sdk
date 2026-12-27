"""A stated identifier passes the mask and the check of answers (R025.7.8)."""

from __future__ import annotations

import sys
from types import ModuleType
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel

from scion_sdk.mcp.plain_fields import declared_plain_fields
from scion_sdk.mcp.secret_redaction import install
from scion_sdk.secret_names import (
    OPENING_WORD,
    can_be_plain,
    opens_by_name,
    outweighs_a_type,
)
from scion_sdk.testing.secret_answers import secret_answers

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.7.8")
REASON = "the identifier of a file; it opens nothing"
MASKED = "[REDACTED_SECRET]"
type Plain = dict[str, dict[str, str]]
KNOWN = "ghp_" + "a" * 36


class Job(BaseModel):
    file_token: str
    user_token: str


def _state(
    monkeypatch: pytest.MonkeyPatch, table: dict[str, Any], tool: str = "get_job"
) -> Plain:
    package = ModuleType("democonn")
    contracts = ModuleType("democonn.connector_contracts")
    vars(contracts)["PLAIN_FIELDS"] = {tool: table}
    monkeypatch.setitem(sys.modules, "democonn", package)
    monkeypatch.setitem(sys.modules, "democonn.connector_contracts", contracts)
    return declared_plain_fields("democonn")


def _server(answer: Any, plain: Plain) -> FastMCP[Any]:
    server: FastMCP[Any] = FastMCP("demo")

    @server.tool(annotations={"readOnlyHint": True})
    def get_job() -> dict[str, Any]:
        """Read a job."""
        return answer

    install(server, plain_fields=plain)
    return server


async def test_a_stated_identifier_reaches_the_caller_and_a_secret_does_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain = _state(monkeypatch, {"fileToken": REASON, "media_tokens": REASON})
    answer = {
        "file_token": "jobs-1f",
        "jobs": [{"file_token": KNOWN, "password": "a-Pass-9"}],
        "media_tokens": ["file-1", "file-2"],
        "user_token": "nobody-stated-it",
    }
    async with Client(_server(answer, plain)) as client:
        result = await client.call_tool("get_job")
    shown = result.structured_content
    assert shown is not None
    assert shown["file_token"] == "jobs-1f"  # an identifier
    assert shown["media_tokens"] == ["file-1", "file-2"]
    assert shown["user_token"] == MASKED
    assert shown["jobs"][0]["password"] == MASKED
    text = result.content[0].text  # type: ignore[union-attr]
    assert KNOWN not in str(shown) + text
    assert "jobs-1f" in text and "nobody-stated-it" not in text


async def test_the_check_reads_the_same_table(monkeypatch: pytest.MonkeyPatch) -> None:
    server: FastMCP[Any] = FastMCP("demo")

    @server.tool(annotations={"readOnlyHint": True, "destructiveHint": False})
    def get_job() -> Job:
        """Read a job."""
        raise NotImplementedError

    tools = await server.list_tools()
    assert len(secret_answers(tools)) == 2
    plain = _state(monkeypatch, {"file_token": REASON})
    assert secret_answers(tools, plain=plain) == ["SECRET_IN_READ get_job: user_token"]


@pytest.mark.parametrize(
    ("table", "said"),
    [
        ({"file_token": "harmless"}, "half a sentence"),
        ({"file_token": None}, "half a sentence"),
        ({"job_name": REASON}, "nothing masks"),
        ({"password": REASON}, "can open something"),
        ({"api_key": REASON}, "can open something"),
        ({"accessToken": REASON}, "can open something"),
        ({"session_token": REASON}, "can open something"),
        ({"token": REASON}, "can open something"),
        ({"private_token": REASON}, "can open something"),
        ({"files[].token": REASON}, "can open something"),
        ({"credentials.file_token": REASON}, "can open something"),
        ({"job_token": REASON}, "can open something"),
        ({"CI_JOB_TOKEN": REASON}, "can open something"),
        ({"admin_token": REASON}, "can open something"),
        ({"root_token": REASON}, "can open something"),
        ({"vault_token": REASON}, "can open something"),
        ({"join_token": REASON}, "can open something"),
        ({"user_token": REASON}, "can open something"),
        ({"credentials": REASON}, "can open something"),
        ({"webhook": REASON}, "can open something"),
        ({"webhook_url": REASON}, "can open something"),
    ],
)
def test_an_entry_that_could_uncover_a_secret_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, table: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        _state(monkeypatch, table)


def test_only_an_ambiguous_name_can_be_plain() -> None:
    assert can_be_plain("media_file_token")
    assert not can_be_plain("refresh_token")
    assert not can_be_plain("private_key")
    for word in ("api", "vault", "root", "admin", "deploy", "runner", "registration"):
        assert not can_be_plain(f"{word}_file_token"), word
    for word in ("id", "magic_link", "mfa", "impersonation", "activation", "session"):
        assert not can_be_plain(f"{word}_file_token"), word
    assert not can_be_plain("webhook_event_token")


async def test_a_statement_counts_for_its_tool_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plain = _state(monkeypatch, {"file_token": REASON}, tool="list_jobs")
    async with Client(_server({"file_token": "jobs-1f"}, plain)) as client:
        result = await client.call_tool("get_job")
    assert result.structured_content == {"file_token": MASKED}


def test_a_field_without_its_tool_stops_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _state(monkeypatch, {"file_token": REASON})
    contracts = sys.modules["democonn.connector_contracts"]
    vars(contracts)["PLAIN_FIELDS"] = {"file_token": REASON}
    with pytest.raises(ValueError, match="no tool with its fields"):
        declared_plain_fields("democonn")


@pytest.mark.parametrize("word", ["Api", "Vault", "Mfa", "MagicLink", "Session", "Id"])
def test_one_list_judges_a_type_and_a_field(word: str) -> None:
    assert opens_by_name(f"{word}Token")
    assert not can_be_plain(f"{word.lower()}_file_token")
    assert outweighs_a_type(f"{word}Token")


def test_the_type_decides_only_for_a_token_that_says_nothing() -> None:
    for name in ("token", "user_token", "walletTokens", "owner"):
        assert not outweighs_a_type(name), name
    for name in ("password", "token_value", "api_keys", "client_secret"):
        assert outweighs_a_type(name), name
    assert OPENING_WORD.search("sent in the Authorization header")
    assert not OPENING_WORD.search("the author of a file")
