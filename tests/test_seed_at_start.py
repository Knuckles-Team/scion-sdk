"""The seed is built once everything is registered, and a failed build is named."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from connector_dist import SOURCES, build
from fastmcp import Client
from pydantic import BaseModel

from scion_sdk.connector import Connector, build_server, resolve_connector
from scion_sdk.mcp.content import finish_seed, seed_failure
from scion_sdk.testing.conformance import (
    ConformanceFailure,
    check_seed_served,
    run_check,
)

CATALOG = "seed://demo-mcp/catalog.ttl"
IDENTITY = "seed://demo-mcp/identity.ttl"


def _with_source(tool: str) -> str:
    """The demo sources and one more that names ``tool``."""
    return SOURCES + (
        f"\nSOURCES += (source_meta(tool={tool!r}, source_id='demo-late',"
        " record_type='DemoLate', id_field='id'),)\n"
    )


class Late(BaseModel):
    id: str


def _late_tool(context: Any) -> None:
    @context.server.tool(annotations={"readOnlyHint": True})
    def demo_list_late() -> list[Late]:
        return [Late(id="2")]


@pytest.fixture
def democonn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[pytest.MonkeyPatch]:
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    yield monkeypatch
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


def _start(monkeypatch: pytest.MonkeyPatch, *, late: bool) -> Any:
    import democonn
    from democonn.client import Api, get_client

    extra = (_late_tool,) if late else ()
    monkeypatch.setattr(
        democonn,
        "connector",
        Connector(api=Api, get_client=get_client, extra_registrations=extra),
    )
    return build_server("democonn", command_args=["--transport", "stdio"])[1]


def _served(mcp: Any) -> tuple[set[str], set[str], str, dict[str, str]]:
    """Resources, tools, handshake instructions and status of a first session."""

    async def read() -> tuple[set[str], set[str], str, dict[str, str]]:
        async with Client(mcp) as client:
            resources = {str(r.uri) for r in await client.list_resources()}
            tools = {t.name for t in await client.list_tools()}
            status = await client.read_resource("connector://status")
            instructions = client.instructions or ""
            return resources, tools, instructions, json.loads(status[0].text)

    return asyncio.run(read())


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.11")
def test_a_source_naming_a_late_tool_gets_its_seed(
    tmp_path: Path, democonn: pytest.MonkeyPatch
) -> None:
    build(tmp_path, sources=_with_source("demo_list_late"))
    mcp = _start(democonn, late=True)

    assert seed_failure(mcp) is None
    resources, _, instructions, status = _served(mcp)
    assert {IDENTITY, CATALOG} <= resources
    assert "seed not built" not in instructions and "seed" not in status
    assert finish_seed(mcp) is None
    # The late tool is registered in this process only.
    check_seed_served(resolve_connector("democonn"))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.11")
def test_a_source_naming_an_unknown_tool_is_named_and_refused(
    tmp_path: Path, democonn: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    build(tmp_path, sources=_with_source("demo_missing"))
    mcp = _start(democonn, late=False)
    resources, tools, instructions, status = _served(mcp)
    # The start sends the log to stderr; stdout belongs to the protocol.
    logged = capsys.readouterr().err

    reason = seed_failure(mcp)
    assert reason == "seed not built: SOURCE_TOOL_UNKNOWN"
    assert logged.count(f"ERROR:scion_sdk.mcp.content:{reason}: ") == 1
    assert logged.count("declares unknown tool 'demo_missing'") == 1
    assert reason in instructions and status["seed"] == reason
    assert "demo_list_items" in tools and IDENTITY not in resources
    with pytest.raises(ConformanceFailure, match="SOURCE_TOOL_UNKNOWN"):
        run_check("seed_served", resolve_connector("democonn"))


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.11")
def test_a_connector_without_sources_reports_no_failure(
    tmp_path: Path, democonn: pytest.MonkeyPatch
) -> None:
    build(tmp_path, sources=None, contracts=None)
    mcp = _start(democonn, late=False)

    assert seed_failure(mcp) is None
    _, _, instructions, status = _served(mcp)
    assert "seed not built" not in instructions and "seed" not in status


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.11")
def test_the_first_listing_already_holds_the_whole_seed(
    tmp_path: Path, democonn: pytest.MonkeyPatch
) -> None:
    """A digest over the first listing contains the seed of the late tool."""
    build(tmp_path, sources=_with_source("demo_list_late"))
    mcp = _start(democonn, late=True)

    async def catalogs() -> tuple[str, str]:
        async with Client(mcp) as client:
            first = (await client.read_resource(CATALOG))[0].text
        async with Client(mcp) as client:
            return first, (await client.read_resource(CATALOG))[0].text

    first, again = asyncio.run(catalogs())
    assert first == again and "<seed://demo-mcp/resource/late>" in first
