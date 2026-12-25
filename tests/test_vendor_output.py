"""A vendor's answer is declared, filtered and bounded (SCION-CONNECTOR-CONTROL-R984)."""

from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel

from scion_sdk.artifacts.tools import _tool_entry
from scion_sdk.connector import Connector
from scion_sdk.connector_hooks import MAX_ANSWER_BYTES
from scion_sdk.mcp.method_tools import register_method_tools
from scion_sdk.mcp.secret_redaction import (
    VENDOR_OUTPUT_META_KEY,
    _bounded,
    install,
    secret_bearing_meta,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984")


class Model(BaseModel):
    name: str = ""


class Api:
    def get_report(self, size: int = 1) -> Any:
        """A report as the vendor sends it."""
        return {"password": "hunter2hunter2", "body": "x" * size}

    def get_plain(self) -> list[dict[str, Any]] | None:
        """Plain JSON."""
        return []

    def get_model(self) -> Model:
        """A model."""
        return Model()


def _server(method: str, **options: Any) -> FastMCP[Any]:
    server: FastMCP[Any] = FastMCP("vendor")
    manifest = [{"method": method, "http": "GET", "output": "vendor"}]
    if "output" in options:
        manifest[0]["output"] = options.pop("output")
    register_method_tools(server, Api, Api, prefix="v", manifest=manifest, **options)
    return server


async def test_the_declaration_is_served_and_packed_without_a_schema() -> None:
    async with Client(_server("get_report")) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
    tool = tools["v_report"] if "v_report" in tools else tools["v_get_report"]
    assert tool.meta is not None and tool.meta[VENDOR_OUTPUT_META_KEY] == "vendor"
    body = _tool_entry(tool, _identity()).body
    assert '"output":"vendor"' in str(body).replace(" ", "")


def _identity() -> Any:
    from scion_sdk.contracts import ServerIdentity

    return ServerIdentity(name="vendor", version="1")


@pytest.mark.parametrize(
    ("method", "options"),
    [
        ("get_model", {}),
        ("get_report", {"output": "raw"}),
        ("get_report", {"result_coercer": lambda value: value}),
    ],
)
def test_a_typed_coerced_or_unknown_output_is_refused_at_registration(
    method: str, options: dict[str, Any]
) -> None:
    with pytest.raises(ValueError, match="output takes only 'vendor'"):
        _server(method, **dict(options))


def test_plain_json_is_accepted() -> None:
    _server("get_plain")


def test_a_secret_bearing_field_cannot_be_declared() -> None:
    server: FastMCP[Any] = FastMCP("vendor")

    @server.tool(
        meta={VENDOR_OUTPUT_META_KEY: "vendor", **secret_bearing_meta("token")}
    )
    def mint() -> Any:
        return {}

    with pytest.raises(ValueError, match="no secret_bearing field"):
        install(server)


async def test_the_answer_is_filtered_and_bounded() -> None:
    server = _server("get_report")
    install(server)
    async with Client(server) as client:
        (tool,) = [t.name for t in await client.list_tools() if "report" in t.name]
        small = await client.call_tool(tool, {"size": 3})
        large = await client.call_tool(tool, {"size": 1_100_000}, raise_on_error=False)
    assert "hunter2" not in small.content[0].text
    assert large.is_error
    assert "the call ran; its answer of" in large.content[0].text
    assert "over the limit of 1048576; ask for less with size" in large.content[0].text
    assert large.meta is not None and large.meta["reason"] == "answer_over_limit"


class Sized:
    def list_rows(self, total: int = 1, page_size: int | None = None) -> Any:
        """GET /rows"""
        return ["x" * total]

    def get_all(self) -> Any:
        """GET /all"""
        return ["x" * 5000]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984.1")
async def test_every_answer_is_bounded_and_a_read_says_how_to_ask_for_less() -> None:
    """A read names its own arguments; a call that changed something is not repeated."""
    server: FastMCP[Any] = FastMCP("sized")
    register_method_tools(server, Sized, Sized, prefix="s")
    install(server, max_answer_bytes=2048)
    texts = {}
    async with Client(server) as client:
        assert not (await client.call_tool("s_list_rows", {"total": 100})).is_error
        for name, total in (("s_list_rows", 4000), ("s_get_all", None)):
            answer = await client.call_tool(
                name, {"total": total} if total else {}, raise_on_error=False
            )
            assert answer.is_error
            assert answer.meta is not None
            assert answer.meta["reason"] == "answer_over_limit"
            texts[name] = answer.content[0].text
    assert texts["s_list_rows"].endswith("ask for less with page_size")
    assert texts["s_get_all"].endswith("the tool has no argument that asks for less")
    changed = _bounded([], {"rows": "x" * 4000}, (), 2048, object())
    assert changed is not None
    assert changed.endswith("do not repeat it")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R984.1")
def test_a_connector_can_only_lower_the_bound() -> None:
    assert Connector().max_answer_bytes == MAX_ANSWER_BYTES
    for wrong in (0, MAX_ANSWER_BYTES + 1):
        with pytest.raises(ValueError, match="max_answer_bytes"):
            Connector(max_answer_bytes=wrong)
