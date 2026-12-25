"""A served call that ran always has a result: its answer's shape cannot fail a write."""

import asyncio
from typing import Any

import pytest
from fastmcp import Client, FastMCP

from scion_sdk.exceptions import ApiError
from scion_sdk.mcp.approval import gate_scope
from scion_sdk.mcp.method_tools import register_method_tools


class _Api:
    def __init__(self) -> None:
        self.sent = 0

    def answer(self, shape: str) -> dict[str, Any]:
        """GET /answer: any answer."""
        return {"list": [1], "scalar": 7, "empty": None, "object": {"a": 1}}[shape]

    def add(self, shape: str) -> dict[str, Any]:
        """POST /items: add one."""
        self.sent += 1
        return self.answer(shape)

    def names(self) -> list[str]:
        """GET /names: the names."""
        # A client that answers with the wrong type.
        answer: Any = "one"
        return answer


def _serve(api: _Api, **options: Any) -> FastMCP:
    mcp = FastMCP("answers")
    register_method_tools(mcp, _Api, lambda: api, prefix="t", **options)
    return mcp


def _call(mcp: FastMCP, name: str, arguments: dict[str, Any]) -> Any:
    async def call() -> Any:
        async with Client(mcp) as client:
            with gate_scope("person:test"):
                return await client.call_tool(name, arguments)

    return asyncio.run(call()).structured_content


# spec: SCION-CONNECTOR-CONTROL-R967
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R967")
@pytest.mark.parametrize(
    "shape,expected",
    [
        ("object", {"a": 1}),
        ("list", {"result": [1]}),
        ("scalar", {"result": 7}),
        ("empty", {}),
    ],
)
def test_every_answer_is_a_valid_tool_result(shape, expected):
    api = _Api()
    assert _call(_serve(api), "t_answer", {"shape": shape}) == expected
    assert _call(_serve(api), "t_add", {"shape": shape}) == expected
    assert api.sent == 1


# spec: SCION-CONNECTOR-CONTROL-R967
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R967")
def test_a_shaping_fault_after_a_sent_write_is_not_an_error():
    def broken(result: Any) -> Any:
        raise TypeError("no shape")

    api = _Api()
    mcp = _serve(api, result_coercer=broken)
    answered = _call(mcp, "t_add", {"shape": "object"})
    assert answered["status"] == "sent"
    assert api.sent == 1
    with pytest.raises(Exception, match="t_answer"):
        _call(mcp, "t_answer", {"shape": "object"})


# spec: SCION-CONNECTOR-CONTROL-R967
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R967")
def test_a_declared_error_of_the_coercer_stands():
    def refused(result: Any) -> Any:
        raise ApiError("the upstream refused")

    with pytest.raises(Exception, match="t_add"):
        _call(
            _serve(_Api(), result_coercer=refused),
            "t_add",
            {"shape": "object"},
        )
    assert _call(_serve(_Api()), "t_names", {}) == {"result": ["one"]}
