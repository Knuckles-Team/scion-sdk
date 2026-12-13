"""One destructive declaration, one guard (SCION-CONNECTOR-CONTROL-R930)."""

from __future__ import annotations

from typing import Any, Literal

import pytest
from fastmcp import Client, Context, FastMCP

from scion_sdk.mcp.condensed_surface import register_condensed_surface
from scion_sdk.mcp.destructive import (
    ALLOW_DESTRUCTIVE_SETTING,
    CONFIRM_PARAMETER,
    declared_destructive_actions,
    destructive_actions,
    destructive_operation,
)
from scion_sdk.mcp.tool_surface import register_tool_surface

EFFECTS: list[str] = []


class _Client:
    def ping(self) -> str:
        """Ping the provider."""
        return "pong"


def _registrar(mcp: FastMCP[Any]) -> None:
    @mcp.tool()
    @destructive_actions("suspend")
    async def accounts(
        action: Literal["list", "suspend"],
        ctx: Context | None = None,
        confirm: bool = False,
    ) -> Any:
        """Manage accounts."""
        EFFECTS.append(action)
        return action


def _served() -> FastMCP[Any]:
    mcp: FastMCP[Any] = FastMCP("declared")
    register_tool_surface(
        mcp,
        service="declared",
        client_cls=_Client,
        get_client=_Client,
        registrars=[_registrar],
    )
    return mcp


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    EFFECTS.clear()
    monkeypatch.delenv(ALLOW_DESTRUCTIVE_SETTING, raising=False)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R930")
async def test_declaration_becomes_destructive_hint_and_confirm_argument() -> None:
    async with Client(_served()) as client:
        tools = {t.name: t for t in await client.list_tools()}
    # The hand-written tool is preserved whole (R940.5): one tool, its
    # registered name, schema and action argument. The declaration becomes
    # its destructiveHint annotation and it carries the confirm argument.
    accounts = tools["accounts"]
    assert accounts.annotations.destructive_hint is True
    assert CONFIRM_PARAMETER in accounts.input_schema["properties"]
    assert "action" in accounts.input_schema["properties"]
    assert declared_destructive_actions(_registrar) == frozenset()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R930.1")
async def test_undeclared_action_runs_and_declared_action_needs_confirmation() -> None:
    async with Client(_served()) as client:
        await client.call_tool("accounts", {"action": "list"})
        refused = await client.call_tool("accounts", {"action": "suspend"})
        assert EFFECTS == ["list"]
        assert refused.data["cancelled"] is True
        await client.call_tool("accounts", {"action": "suspend", "confirm": True})
    assert EFFECTS == ["list", "suspend"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R930.2")
async def test_operator_setting_allows_unattended_destructive_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ALLOW_DESTRUCTIVE_SETTING, "true")
    async with Client(_served()) as client:
        await client.call_tool("accounts", {"action": "suspend"})
    assert EFFECTS == ["suspend"]


class _Api:
    @destructive_operation
    async def quiet_alerts(self) -> str:
        """Quiet the alert stream.

        GET /alerts/quiet
        """
        EFFECTS.append("quiet")
        return "ok"

    async def get_user(self, user_id: str) -> dict[str, str]:
        """Read a user.

        GET /users/{user_id}
        """
        return {"id": user_id}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R930.3")
async def test_declared_client_method_is_destructive_and_asks_first() -> None:
    mcp: FastMCP[Any] = FastMCP("methods")
    register_condensed_surface(mcp, client_cls=_Api, get_client=_Api, prefix="acme")
    async with Client(mcp) as client:
        tools = {t.name: t for t in await client.list_tools()}
        quiet = tools["acme_alerts_quiet"]
        # The annotations follow the method set (R940.2): a GET reads. The
        # declaration routes the operation through the guard whatever the
        # annotations say.
        assert quiet.annotations.read_only_hint is True
        assert quiet.annotations.destructive_hint is False
        refused = await client.call_tool("acme_alerts_quiet", {"method": "GET"})
        assert EFFECTS == []
        assert refused.data["cancelled"] is True
        await client.call_tool("acme_alerts_quiet", {"method": "GET", "confirm": True})
        # An undeclared read runs without asking.
        read = await client.call_tool("acme_users", {"method": "GET", "user_id": "u1"})
    assert EFFECTS == ["quiet"]
    assert read.data == {"id": "u1"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R930.3")
@pytest.mark.parametrize(
    "name", ["revoke_token", "terminate_session", "wipe_device", "unassign_user"]
)
def test_the_shared_destructive_word_list_classifies_derived_methods(name: str) -> None:
    from scion_sdk.mcp.action_dispatch import is_destructive_action

    assert is_destructive_action(name) is True
    assert is_destructive_action("get_token") is False


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R930.2")
def test_operator_setting_and_method_declaration_are_readable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scion_sdk.mcp.destructive import (
        is_declared_destructive,
        operator_allows_destructive,
    )

    assert operator_allows_destructive() is False
    monkeypatch.setenv(ALLOW_DESTRUCTIVE_SETTING, "true")
    assert operator_allows_destructive() is True
    assert is_declared_destructive(_Api.quiet_alerts) is True
    assert is_declared_destructive(_Api.get_user) is False
