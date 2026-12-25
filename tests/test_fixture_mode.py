"""Explicit fixture serving mode (SCION-CONNECTOR-CONTROL-R931)."""

from __future__ import annotations

import asyncio
import json
import socket
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from mcp.types import ToolAnnotations

from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.mcp.fixture_mode import (
    EVENTS_FILE,
    EVENTS_TOOL,
    FIXTURE_DIRECTORY,
    FixtureMiddleware,
    FixtureNotFound,
    FixtureStore,
    argument_digest,
)
from scion_sdk.mcp.server import create_mcp_server

_READ = ToolAnnotations(readOnlyHint=True)
_RECORDED = {"city": "Lyon"}


def _package(tmp_path: Path) -> ConnectorContent:
    tmp_path.mkdir(parents=True, exist_ok=True)
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    (fixtures / "weather.json").write_text(
        json.dumps(
            [
                {
                    "tool": "weather",
                    "arguments": _RECORDED,
                    "result": {"text": "sunny", "structured": {"result": "sunny"}},
                }
            ]
        ),
        encoding="utf-8",
    )
    return ConnectorContent(
        connector="demo", package_root=tmp_path, package_version="1.0.0"
    )


def _server(content: ConnectorContent, args: list[str]) -> Any:
    _args, mcp, middlewares = create_mcp_server(
        "demo", version="1", command_args=args, content=content
    )
    calls: list[dict[str, Any]] = []

    @mcp.tool(annotations=_READ)
    def weather(city: str) -> str:
        """A live tool: reading a credential or the network here is a defect."""
        calls.append({"city": city})
        raise AssertionError("the live tool body must never run in fixture mode")

    for item in middlewares:
        mcp.add_middleware(item)
    return mcp, calls


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931")
def test_fixture_mode_serves_recorded_answers_and_refuses_unrecorded_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("CONNECTOR_TOKEN", "API_KEY", "SCION_FIXTURE_MODE"):
        monkeypatch.delenv(name, raising=False)
    content = _package(tmp_path)
    mcp, calls = _server(content, ["--fixture-mode"])

    def _no_sockets(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("fixture mode opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", _no_sockets)
    monkeypatch.setattr(socket, "create_connection", _no_sockets)

    async def scenario() -> None:
        async with Client(mcp) as client:
            # The full declared surface is listed.
            assert "weather" in {t.name for t in await client.list_tools()}
            # A recorded call answers from the fixture, flagged as one.
            ok = await client.call_tool("weather", _RECORDED)
            assert ok.content[0].text == "sunny"  # type: ignore[union-attr]
            assert ok.structured_content == {"result": "sunny"}
            assert ok.meta is not None and ok.meta["fixture_mode"] is True
            # An unrecorded call is refused with the typed code; nothing is invented.
            with pytest.raises(Exception, match="fixture_not_found"):
                await client.call_tool("weather", {"city": "Oslo"})

    asyncio.run(scenario())
    assert calls == []


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931")
def test_fixture_mode_is_explicit_and_never_implied(tmp_path: Path) -> None:
    content = _package(tmp_path)
    args, mcp, middlewares = create_mcp_server(
        "demo", version="1", command_args=[], content=content
    )
    assert args.fixture_mode is False
    assert not any(isinstance(m, FixtureMiddleware) for m in middlewares)
    # Without the flag the live tool runs: a fixture is never read.
    ran: list[str] = []

    @mcp.tool(annotations=_READ)
    def weather(city: str) -> str:
        """Live."""
        ran.append(city)
        return "live"

    async def scenario() -> None:
        async with Client(mcp) as client:
            result = await client.call_tool("weather", _RECORDED)
            assert result.content[0].text == "live"  # type: ignore[union-attr]

    asyncio.run(scenario())
    assert ran == ["Lyon"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931")
def test_the_single_setting_selects_the_mode_and_a_bare_package_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SCION_FIXTURE_MODE", "true")
    args, _mcp, middlewares = create_mcp_server(
        "demo", version="1", command_args=[], content=_package(tmp_path)
    )
    assert args.fixture_mode is True
    assert any(isinstance(m, FixtureMiddleware) for m in middlewares)
    # A connector with no content root or no fixtures refuses to start.
    with pytest.raises(SystemExit):
        create_mcp_server("demo", version="1", command_args=[])
    bare = tmp_path / "bare"
    (bare / "fixtures").mkdir(parents=True)
    with pytest.raises(SystemExit):
        create_mcp_server(
            "demo",
            version="1",
            command_args=[],
            content=ConnectorContent(
                connector="demo", package_root=bare, package_version="1"
            ),
        )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931")
def test_fixtures_are_keyed_by_the_canonical_argument_digest(tmp_path: Path) -> None:
    assert argument_digest({"b": 1, "a": 2}) == argument_digest({"a": 2, "b": 1})
    assert argument_digest(None) == argument_digest({})
    store = FixtureStore.load(_package(tmp_path).package_root / "fixtures")
    assert len(store) == 1
    (tmp_path / "fixtures" / "bad.json").write_text('{"not": "a list"}')
    with pytest.raises(ValueError, match="list of entries"):
        FixtureStore.load(tmp_path / "fixtures")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931")
def test_an_unrecorded_call_is_the_typed_refusal(tmp_path: Path) -> None:
    store = FixtureStore.load(_package(tmp_path).package_root / FIXTURE_DIRECTORY)
    with pytest.raises(FixtureNotFound) as refused:
        store.answer("weather", {"city": "Oslo"})
    assert refused.value.reason == "fixture_not_found"
    assert refused.value.code == -32000


def _events_package(tmp_path: Path, events: Any) -> ConnectorContent:
    content = _package(tmp_path)
    if events is not None:
        (tmp_path / FIXTURE_DIRECTORY / EVENTS_FILE).write_text(
            json.dumps(events), encoding="utf-8"
        )
    return content


def _step(at_s: float, name: str) -> dict[str, Any]:
    return {
        "at_s": at_s,
        "stream": "events.list",
        "entry": {"kind": "alert", "host": "https://api.example.test/x", "label": name},
    }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931.1")
def test_fixture_events_serve_in_order_and_a_bad_file_fails_the_start(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    three = {"version": 1, "events": [_step(0, "a"), _step(0, "b"), _step(2.5, "c")]}

    async def listed(content: ConnectorContent) -> tuple[set[str], Any]:
        mcp, _calls = _server(content, ["--fixture-mode"])
        async with Client(mcp) as client:
            names = {t.name for t in await client.list_tools()}
            data = None
            if EVENTS_TOOL in names:
                data = (await client.call_tool(EVENTS_TOOL, {})).structured_content
            return names, data

    # Three events come back in file order with a stable ordinal.
    names, data = asyncio.run(listed(_events_package(tmp_path / "a", three)))
    assert EVENTS_TOOL in names
    assert [e["ordinal"] for e in data["events"]] == [0, 1, 2]
    assert [e["entry"]["label"] for e in data["events"]] == ["a", "b", "c"]
    assert [e["at_s"] for e in data["events"]] == [0, 0, 2.5]
    # Without the file the tool is not registered.
    names, _ = asyncio.run(listed(_events_package(tmp_path / "b", None)))
    assert EVENTS_TOOL not in names
    # An unsorted step fails the start and names its path.
    bad = {"version": 1, "events": [_step(5, "a"), _step(1, "b")]}
    with pytest.raises(SystemExit):
        create_mcp_server(
            "demo",
            version="1",
            command_args=["--fixture-mode"],
            content=_events_package(tmp_path / "c", bad),
        )
    assert "fixture_events_invalid: $.events[1].at_s" in capsys.readouterr().err


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R931.1")
def test_fixture_events_stay_public_safe(tmp_path: Path) -> None:
    from scion_sdk.mcp.fixture_mode import FixtureEventsInvalid, load_events

    path = tmp_path / "events.json"
    host: dict[str, Any] = {"version": 1, "events": [_step(0, "a")]}
    host["events"][0]["entry"]["host"] = "https://prod.example.com/x"
    path.write_text(json.dumps(host), encoding="utf-8")
    with pytest.raises(FixtureEventsInvalid, match=r"\$\.events\[0\]\.entry\.host"):
        load_events(path)
    secret: dict[str, Any] = {"version": 1, "events": [_step(0, "a")]}
    secret["events"][0]["entry"]["api_token"] = "x"
    path.write_text(json.dumps(secret), encoding="utf-8")
    with pytest.raises(FixtureEventsInvalid, match="api_token"):
        load_events(path)
    path.write_text('{"version": 2, "events": []}', encoding="utf-8")
    with pytest.raises(FixtureEventsInvalid, match=r"\$\.version"):
        load_events(path)
