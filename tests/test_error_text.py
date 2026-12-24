"""What an exception says to a client, at every door of a served connector."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from uuid import uuid4

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import PromptError, ResourceError, ToolError
from fastmcp.server.providers import Provider
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel

from scion_sdk.connector_builder.openapi_discovery import enforce_disclosure
from scion_sdk.connector_builder.openapi_schema_budget import (
    LIMITS,
    SchemaBudgetExceeded,
    require_schema_budget,
)
from scion_sdk.error_text import (
    ErrorText,
    client_text,
    error_text,
    is_written_for_client,
)
from scion_sdk.exceptions import RefusalError, WrittenForClient
from scion_sdk.exchange.inputs import ExchangeInputError
from scion_sdk.http.errors import HttpProblemError
from scion_sdk.http.problems import ProblemDetails
from scion_sdk.ingest.live_declaration import DeclarationError, UnknownToolError
from scion_sdk.manifest.prompt_source import ContentError
from scion_sdk.manifest.resource_descriptor import ResourceDeclarationError
from scion_sdk.mcp.data_resources import _DataResourceProvider
from scion_sdk.mcp.declaration_resource import register_live_declaration
from scion_sdk.mcp.safe_reads import SafeReadErrors
from scion_sdk.mcp.server import create_mcp_server
from scion_sdk.runner.ontology_extraction import EngineRefusal

R999_12 = "SCION-CONNECTOR-CONTROL-R999.12"
VALUE = f"v{uuid4().hex}"


class Settings(BaseModel):
    port: int


def _quote_a_value() -> Any:
    Settings.model_validate({"port": VALUE})


def _lose_a_key() -> Any:
    raise KeyError(VALUE)


class _Listing(Provider):
    """A provider whose listing fails."""

    async def _list_prompts(self) -> Sequence[Any]:
        return _lose_a_key()


def _server(fail: Callable[[], Any]) -> FastMCP[Any]:
    _, mcp, middlewares = create_mcp_server(
        "doors-mcp", version="1.0.0", command_args=["--transport", "stdio"]
    )

    @mcp.resource("demo://broken")
    def broken() -> str:
        return fail()

    @mcp.resource("demo://broken/{name}")
    def broken_by_name(name: str) -> str:
        return fail()

    @mcp.resource("demo://refused")
    def refused() -> str:
        raise ResourceError("the board is archived")

    @mcp.resource("demo://denied")
    def denied() -> str:
        raise PermissionError("no grant for the board")

    @mcp.resource("demo://typed")
    def typed() -> str:
        raise RefusalError("BOARD_CLOSED", "the board is closed")

    @mcp.prompt
    def broken_prompt() -> str:
        return fail()

    @mcp.prompt
    def refused_prompt() -> str:
        raise PromptError("name a board first")

    register_live_declaration(mcp, "doors-mcp", fail)
    mcp.add_provider(_DataResourceProvider(fail))
    for middleware in middlewares:
        mcp.add_middleware(middleware)
    return mcp


def _open_an_address() -> Any:
    raise HTTPError("https://x.invalid/" + VALUE, 404, VALUE, Message(), None)


async def _answer(ask: Awaitable[Any]) -> str:
    try:
        return repr(await ask)
    except Exception as error:
        return f"{type(error).__name__}: {error}"


@pytest.mark.spec(R999_12)
@pytest.mark.parametrize(
    ("fail", "expected"),
    [
        (_quote_a_value, "Settings is not valid (port int_parsing)"),
        (_lose_a_key, "UNEXPECTED_ERROR"),
        (_open_an_address, "UNEXPECTED_ERROR"),
    ],
)
async def test_no_door_shows_or_logs_the_value_of_an_unexpected_error(
    fail: Callable[[], Any], expected: str, capsys: pytest.CaptureFixture[str]
) -> None:
    async with Client(_server(fail)) as client:
        reads = [
            await _answer(client.read_resource("connector://resources")),
            await _answer(client.read_resource("demo://broken")),
            await _answer(client.read_resource("demo://broken/one")),
            await _answer(client.get_prompt("broken_prompt")),
        ]
        others = [
            await _answer(client.list_resources()),
            await _answer(client.read_resource("data://doors-mcp/none")),
            await _answer(client.read_resource("connector://status")),
        ]
    for answer in reads:
        assert expected in answer
    for text in [*reads, *others]:
        assert VALUE not in text
    assert VALUE not in capsys.readouterr().err


@pytest.mark.spec(R999_12)
async def test_a_failed_listing_of_another_provider_shows_no_value() -> None:
    mcp = _server(_lose_a_key)
    mcp.add_provider(_Listing())
    async with Client(mcp) as client:
        assert VALUE not in await _answer(client.list_prompts())
        assert VALUE not in await _answer(client.get_prompt("absent"))


@pytest.mark.spec(R999_12)
async def test_a_refusal_written_for_the_client_stays() -> None:
    async with Client(_server(_lose_a_key)) as client:
        for uri, words in (
            ("demo://refused", "the board is archived"),
            ("demo://denied", "no grant for the board"),
            ("demo://typed", "BOARD_CLOSED: the board is closed"),
            ("demo://unknown", "demo://unknown"),
        ):
            assert words in await _answer(client.read_resource(uri))
        assert "name a board first" in await _answer(
            client.get_prompt("refused_prompt")
        )


@pytest.mark.spec(R999_12)
async def test_a_server_built_by_hand_is_guarded_by_the_transform() -> None:
    mcp: FastMCP[Any] = FastMCP("by-hand")
    mcp.resource("demo://broken")(_lose_a_key)
    mcp.add_transform(SafeReadErrors())
    async with Client(mcp) as client:
        answer = await _answer(client.read_resource("demo://broken"))
    assert "UNEXPECTED_ERROR" in answer and VALUE not in answer


@pytest.mark.spec(R999_12)
@pytest.mark.parametrize(
    ("error", "client", "log"),
    [
        (
            UnknownToolError("demo_internal"),
            "SOURCE_TOOL_UNKNOWN",
            "SOURCE_TOOL_UNKNOWN: connector_sources declares unknown tool 'demo_internal'",
        ),
        (
            ResourceDeclarationError("RESOURCE_UNMAPPED", "demo_internal: no class"),
            "RESOURCE_UNMAPPED",
            "RESOURCE_UNMAPPED: demo_internal: no class",
        ),
        (
            ResourceDeclarationError("FIELD_INVALID", f"bad field entry {VALUE}"),
            "FIELD_INVALID",
            "FIELD_INVALID",
        ),
        (
            DeclarationError("duplicate source_id 'demo-items'"),
            "SOURCES_INVALID",
            "SOURCES_INVALID: duplicate source_id 'demo-items'",
        ),
        (
            ContentError("prompt demo.json is not readable JSON"),
            "PROMPT_INVALID",
            "PROMPT_INVALID: prompt demo.json is not readable JSON",
        ),
        (
            FileNotFoundError(2, "No such file", str(Path("/x") / VALUE)),
            "UNEXPECTED_ERROR",
            "UNEXPECTED_ERROR: FileNotFoundError",
        ),
        (
            HTTPError("https://x.invalid/" + VALUE, 404, VALUE, Message(), None),
            "UNEXPECTED_ERROR",
            "UNEXPECTED_ERROR: HTTPError",
        ),
        (
            HttpProblemError(ProblemDetails(title=VALUE, status=503)),
            "UPSTREAM_UNAVAILABLE",
            "UPSTREAM_UNAVAILABLE: HttpProblemError",
        ),
        (
            PermissionError(13, "Permission denied", VALUE),
            "UNEXPECTED_ERROR",
            "UNEXPECTED_ERROR: PermissionError",
        ),
    ],
)
def test_the_code_goes_to_the_client_and_the_names_to_the_log(
    error: Exception, client: str, log: str
) -> None:
    assert error_text(error) == ErrorText(client, log)
    assert not is_written_for_client(error)


@pytest.mark.spec(R999_12)
@pytest.mark.parametrize(
    ("error", "client"),
    [
        (ToolError("the table is read only"), "the table is read only"),
        (MCPError(-32000, "the table is read only"), "the table is read only"),
        (WrittenForClient("no such board"), "no such board"),
        (RefusalError("BOARD_CLOSED", "the board is closed"), "the board is closed"),
        (EngineRefusal("SAMPLE_UNKNOWN"), "SAMPLE_UNKNOWN"),
        (ExchangeInputError("EXCHANGE_SINK_UNKNOWN", "no sink 'a'"), None),
    ],
)
def test_a_message_written_for_the_client_is_kept(
    error: Exception, client: str | None
) -> None:
    assert is_written_for_client(error)
    assert client_text(error) == (client or "EXCHANGE_SINK_UNKNOWN: no sink 'a'")


@pytest.mark.spec(R999_12)
def test_a_schema_over_the_budget_is_named_in_the_log_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    budget = {
        "version": 1,
        "client": "small",
        "discovery": "eager",
        **dict.fromkeys(LIMITS, 1),
    }
    tool = {"name": "demo_internal", "inputSchema": {"type": "object"}}
    with pytest.raises(SchemaBudgetExceeded, match="demo_internal"):
        require_schema_budget([tool], budget)
    with pytest.raises(MCPError) as refused:
        enforce_disclosure([tool], budget)
    assert refused.value.error.message == "Schema budget exceeded"
    assert "demo_internal" in caplog.text

    with pytest.raises(MCPError) as unchecked:
        enforce_disclosure([tool], {**budget, "discovery": VALUE})
    assert unchecked.value.error.message == "Schema budget not checked"
    assert "UNEXPECTED_ERROR: ValueError" in caplog.text
