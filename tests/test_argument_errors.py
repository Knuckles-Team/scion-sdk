"""No value a caller gave comes back from an argument error: answer, log or output."""

from __future__ import annotations

import asyncio
import logging
import secrets
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StdioTransport

from scion_sdk.connector import build_server
from scion_sdk.mcp.argument_errors import SafeArgumentErrors
from scion_sdk.testing.approval_path import _served

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R983")

_TOOLS = """
from typing import Literal

from fastmcp.tools.function_tool import FunctionTool
from mcp.types import ToolAnnotations
from pydantic import BaseModel, field_validator


class Holder(BaseModel):
    number: str
    count: int = 0


class Checked(BaseModel):
    code: str

    @field_validator("code")
    @classmethod
    def _check(cls, value: str) -> str:
        if not value.startswith("ok"):
            raise ValueError(f"bad code {value}")
        return value


async def take(
    name: str,
    secret: str = "",
    holder: Holder | None = None,
    checked: Checked | None = None,
    mode: Literal["a", "b"] = "a",
    size: dict[str, int] | None = None,
    parse: str = "",
    body: dict | None = None,
) -> str:
    if parse:
        try:
            Holder.model_validate({"number": 1, "count": parse})
        except Exception as error:
            if name == "chain":
                raise RuntimeError(f"failed: {error}") from error
            raise
    return "taken"


TAKE = FunctionTool.from_function(take, annotations=ToolAnnotations(readOnlyHint=True))
"""

_INIT = """\\
from scion_sdk.connector import Connector

from democonn.client import Api, get_client
from democonn.served_tools import TAKE

connector = Connector(
    api=Api, get_client=get_client, instructions="Demo connector.", inline_tools=(TAKE,)
)
"""

#: name -> (arguments holding the value, what the error must say)
CASES: dict[str, tuple[Any, str]] = {
    "missing": (lambda v: {"secret": v}, "name: missing, expected string"),
    "wrong type": (
        lambda v: {"name": "x", "secret": int(v)},
        "secret: wrong type, expected string",
    ),
    "in a list": (lambda v: {"name": "x", "secret": [v]}, "secret: wrong type"),
    "free body": (
        lambda v: {"body": {"password": v, v: [v]}},
        "name: missing, expected string",
    ),
    "unknown": (lambda v: {"name": "x", "extra": v}, "extra: unknown argument"),
    "unknown name": (lambda v: {"name": "x", f"{v}{v}": 1}, "unknown argument"),
    "nested": (
        lambda v: {"name": "x", "holder": {"number": int(v)}},
        "holder.number: wrong type, expected string",
    ),
    "validator": (
        lambda v: {"name": "x", "checked": {"code": v}},
        "checked.code: invalid value",
    ),
    "list": (
        lambda v: {"name": "x", "mode": v},
        "mode: not in the allowed list, expected one of ['a', 'b']",
    ),
    "key": (lambda v: {"name": "x", "size": {v: "?"}}, "size.*: wrong type"),
    "body": (lambda v: {"name": "x", "parse": v}, "could not read a value"),
    "chained": (lambda v: {"name": "chain", "parse": v}, "could not read a value"),
}


def _value() -> str:
    return str(10**39 + secrets.randbelow(9 * 10**39))


def _forget() -> None:
    for module in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(module)


def _build(command_args: list[str]) -> Any:
    return build_server("democonn", command_args=command_args)[1]


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    build(tmp_path, extra_files={"__init__.py": _INIT, "served_tools.py": _TOOLS})
    monkeypatch.syspath_prepend(str(tmp_path))
    _forget()
    yield tmp_path
    _forget()


async def _ask(client: Client[Any], arguments: dict[str, Any]) -> str:
    try:
        answer = await client.call_tool("take", arguments, raise_on_error=False)
    except Exception as refused:
        return f"{refused} {getattr(getattr(refused, 'error', None), 'data', '')}"
    return f"{answer.content} {answer.structured_content} {answer.meta}"


def _holds(text: str, value: str) -> bool:
    """Whether ``text`` holds the value or a part long enough to matter."""
    return value[:17] in text or value[-17:] in text


async def test_no_value_comes_back_over_http(
    package: Path, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    mcp = _build(
        ["--transport", "streamable-http", "--auth-type", "none", "--host", "127.0.0.1"]
    )
    values, answers = [], {}
    with _served(mcp) as url, caplog.at_level(logging.DEBUG, logger="scion_sdk"):
        caplog.set_level(logging.INFO)
        async with Client(url) as client:
            for case, (arguments, _) in CASES.items():
                values.append(value := _value())
                answers[case] = await _ask(client, arguments(value))
    printed = capfd.readouterr()
    for case, (_, expected) in CASES.items():
        assert expected in answers[case], (case, answers[case])
    seen = "\n".join([*answers.values(), caplog.text, printed.out, printed.err])
    assert not [c for c, v in zip(CASES, values, strict=True) if _holds(seen, v)]


def test_no_value_comes_back_over_stdio(package: Path, tmp_path: Path) -> None:
    log = tmp_path / "server.log"
    program = (
        f"import sys; sys.path.insert(0, {str(package)!r}); "
        "from scion_sdk.connector import build_server; "
        "build_server('democonn', command_args=[])[1].run(transport='stdio')"
    )
    values = [_value() for _ in CASES]

    async def run() -> list[str]:
        transport = StdioTransport(sys.executable, ["-c", program], log_file=log)
        async with Client(transport) as client:
            return [
                await _ask(client, arguments(value))
                for (arguments, _), value in zip(CASES.values(), values, strict=True)
            ]

    answers = asyncio.run(run())
    for (case, (_, expected)), answer in zip(CASES.items(), answers, strict=True):
        assert expected in answer, (case, answer)
    seen = "\n".join([*answers, log.read_text()])
    assert "Invalid arguments for tool" in seen
    assert not [c for c, v in zip(CASES, values, strict=True) if _holds(seen, v)]


async def test_a_hand_built_server_can_add_the_same_guard() -> None:
    mcp: FastMCP[Any] = FastMCP("bare")
    mcp.add_transform(SafeArgumentErrors())

    @mcp.tool
    def take(count: int) -> int:
        return count

    value = _value()
    async with Client(mcp) as client:
        answer = await _ask(client, {"count": [value]})
    assert "count: wrong type, expected integer" in answer
    assert not _holds(answer, value)
