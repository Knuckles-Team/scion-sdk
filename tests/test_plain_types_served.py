"""A whole connector: its stated types reach the mask, the check and the command (R025.7.10)."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from connector_dist import build
from fastmcp import Client

from scion_sdk.connector import build_server, resolve_connector
from scion_sdk.connector_builder.cli import _tell_secrets
from scion_sdk.connector_builder.readme_tools import stated_identifiers
from scion_sdk.testing.conformance import ConformanceFailure, check_secret_answers

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.7.10")

_INIT = """
from typing import Annotated

from fastmcp.tools.function_tool import FunctionTool
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from democonn.client import Api, get_client
from scion_sdk.connector import Connector

type UserToken = Annotated[str, Field(description="The primary key for users.")]


class User(BaseModel):
    token: UserToken


def get_owner() -> User:
    return User(token="user-1")


OWNER = FunctionTool.from_function(
    get_owner,
    description="Read the owner.",
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False),
)
connector = Connector(
    api=Api, get_client=get_client, instructions="Demo connector.", inline_tools=(OWNER,)
)
"""
_REASON = "the primary key of a user"


def _forget() -> None:
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.fixture
def connector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[str], Path]]:
    def make(stated: str) -> Path:
        table = f'PLAIN_TYPES = {{"{stated}": "{_REASON}"}}\n'
        build(
            tmp_path,
            extra_files={"__init__.py": _INIT, "connector_contracts.py": table},
        )
        monkeypatch.syspath_prepend(str(tmp_path))
        _forget()
        return tmp_path

    yield make
    _forget()


async def _owner() -> object:
    _, server = build_server("democonn", command_args=[])
    async with Client(server) as client:
        return (await client.call_tool("get_owner")).structured_content


async def test_the_stated_type_reaches_the_caller(
    connector: Callable[[str], Path],
) -> None:
    connector("UserToken")
    assert await _owner() == {"token": "user-1"}


def test_the_check_and_the_command_accept_and_print_it(
    connector: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    repo = connector("UserToken")
    check_secret_answers(resolve_connector("democonn"))
    assert _tell_secrets(repo, "democonn", []) == []
    said = capsys.readouterr().out
    assert "plain fields stated by hand: 0" in said
    assert f"plain type: UserToken: {_REASON}" in said
    assert "  get_owner: token: UserToken" in said


def test_a_renamed_type_fails_the_check(
    connector: Callable[[str], Path], capsys: pytest.CaptureFixture[str]
) -> None:
    repo = connector("PersonToken")
    (fault,) = stated_identifiers("democonn").faults
    with pytest.raises(ConformanceFailure, match="PLAIN_TYPE_UNKNOWN PersonToken"):
        check_secret_answers(resolve_connector("democonn"))
    shown = _tell_secrets(repo, "democonn", [])
    assert shown == [fault, "SECRET_IN_READ get_owner: token"]
    assert "secret answers: FAILED" in capsys.readouterr().out
