"""A failed seed build: nothing old is served, and only safe text reaches a client."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from connector_dist import ONTOLOGY, SOURCES, build
from fastmcp import Client, FastMCP
from pydantic import BaseModel

from scion_sdk.connector import resolve_connector
from scion_sdk.ingest.live_declaration import DeclarationError
from scion_sdk.manifest.resource_derivation import scan_ontology
from scion_sdk.manifest.resource_descriptor import ResourceDeclarationError
from scion_sdk.mcp._content_seed_failure import SeedFailure, describe_seed_failure
from scion_sdk.mcp.change_events import serve_change_subscriptions
from scion_sdk.mcp.content import (
    ConnectorContent,
    finish_seed,
    refresh_seed_resource,
    register_seed_resource,
    seed_failure,
)
from scion_sdk.testing.conformance import run_check

R999_11 = "SCION-CONNECTOR-CONTROL-R999.11"
OWN = "Own instructions.\n\n\n\nSecond part."
SECRET = f"v{uuid4().hex}"
DEMO = "https://knuckles-team.github.io/ontology/connector/demo#"


class Source:
    """A descriptor source whose answer a test changes."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer

    def __call__(self) -> list[dict[str, Any]]:
        if isinstance(self.answer, Exception):
            raise self.answer
        if callable(self.answer):
            self.answer()
        return self.answer


def _widgets(name: str = "widgets") -> list[dict[str, Any]]:
    return [{"name": name, "ontology_class": f"{DEMO}Widget"}]


def _server(root: Path, answer: Any) -> tuple[FastMCP, Source]:
    mcp: FastMCP = FastMCP("seedless", instructions=OWN)

    @mcp.tool
    def demo_ping() -> str:
        return "pong"

    source = Source(answer)
    register_seed_resource(mcp, ConnectorContent("seedless", root, "1.0.0"), source)
    return mcp, source


async def _seeds(mcp: Any) -> dict[str, str]:
    async with Client(mcp) as client:
        return {
            str(r.uri): (await client.read_resource(r.uri))[0].text
            for r in await client.list_resources()
            if str(r.uri).startswith("seed://")
        }


@pytest.mark.spec(R999_11)
async def test_a_refused_seed_file_is_reported_at_every_start(tmp_path: Path) -> None:
    folder = tmp_path / "seed" / "catalog"
    folder.mkdir(parents=True)
    (folder / "bad.ttl").write_text("<urn:a> <urn:b> [ <urn:c> <urn:d> ] .\n")
    mcp, source = _server(tmp_path, ValueError("a tool is still missing"))
    source.answer = _widgets()

    first, second = finish_seed(mcp), finish_seed(mcp)

    assert first == second == seed_failure(mcp) == "seed not built: seed_blank_node"
    assert (mcp.instructions or "").count("seed_blank_node") == 1
    assert await _seeds(mcp) == {}
    async with Client(mcp) as client:
        assert [t.name for t in await client.list_tools()] == ["demo_ping"]


async def _rebuild(mcp: Any, again: str) -> None:
    """Build again after one more tool is registered."""
    mcp.tool(lambda: "late", name=f"demo_late_{len(await mcp.list_tools())}")
    if again == "refresh":
        await refresh_seed_resource(mcp)
    else:
        finish_seed(mcp)


@pytest.mark.spec(R999_11)
@pytest.mark.parametrize("again", ["finish", "refresh"])
async def test_a_failed_rebuild_withdraws_the_older_seed(
    tmp_path: Path, again: str
) -> None:
    mcp, source = _server(tmp_path, _widgets())
    serve_change_subscriptions(mcp)
    before = await _seeds(mcp)
    assert before

    source.answer = ValueError("gone")
    with suppress(ValueError):
        await _rebuild(mcp, again)
    assert await _seeds(mcp) == {}
    reason = seed_failure(mcp)
    assert reason is not None and reason in (mcp.instructions or "")

    source.answer = _widgets()
    await _rebuild(mcp, again)
    assert await _seeds(mcp) == before


@pytest.mark.spec(R999_11)
@pytest.mark.parametrize("again", ["finish", "refresh"])
async def test_a_build_that_succeeds_later_clears_the_failure(
    tmp_path: Path, again: str
) -> None:
    mcp, source = _server(tmp_path, ValueError("not yet"))
    serve_change_subscriptions(mcp)
    assert finish_seed(mcp) is not None and mcp.instructions != OWN

    source.answer = _widgets()
    await _rebuild(mcp, again)
    assert seed_failure(mcp) is None
    assert mcp.instructions == OWN


@pytest.mark.spec(R999_11)
async def test_a_tool_replaced_under_its_name_gets_a_new_catalog(
    tmp_path: Path,
) -> None:
    mcp, source = _server(tmp_path, _widgets())
    assert finish_seed(mcp) is None
    source.answer = _widgets("gadgets")
    assert finish_seed(mcp) is None
    catalog = (await _seeds(mcp))["seed://seedless/catalog.ttl"]
    assert "resource/gadgets" in catalog and "resource/widgets" not in catalog


class Settings(BaseModel):
    port: int


def _bad_settings() -> None:
    Settings.model_validate({"port": SECRET})


def _bad_mapping() -> None:
    class Closed(BaseModel, extra="forbid"):
        ports: dict[str, int]

    Closed.model_validate({"ports": {SECRET: "x"}, f"{SECRET}_key": 1})


@pytest.mark.spec(R999_11)
@pytest.mark.parametrize(
    ("fault", "expected"),
    [
        (_bad_settings, "Settings is not valid (port int_parsing)"),
        (_bad_mapping, "Closed is not valid (ports int_parsing, extra_forbidden)"),
        (ValueError(f"cannot read {SECRET}"), "unexpected error"),
        (KeyError(SECRET), "unexpected error"),
    ],
)
async def test_neither_client_nor_log_reads_a_value(
    tmp_path: Path,
    fault: Exception | Callable[[], None],
    expected: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mcp, _ = _server(tmp_path, fault)
    assert finish_seed(mcp) == f"seed not built: {expected}"
    assert expected in (mcp.instructions or "") and expected.split()[0] in caplog.text
    for text in (mcp.instructions or "", caplog.text):
        assert SECRET not in text


@pytest.mark.spec(R999_11)
@pytest.mark.parametrize(
    ("error", "client", "log"),
    [
        (
            ResourceDeclarationError("RESOURCE_UNMAPPED", "demo_internal: no class"),
            "RESOURCE_UNMAPPED: a data resource is refused",
            "RESOURCE_UNMAPPED: demo_internal: no class",
        ),
        (
            ResourceDeclarationError("FIELD_INVALID", f"bad field entry {SECRET}"),
            "FIELD_INVALID: a data resource is refused",
            "FIELD_INVALID",
        ),
        (
            DeclarationError("duplicate source_id 'demo-items'"),
            "the declared sources are refused",
            "duplicate source_id 'demo-items'",
        ),
    ],
)
def test_a_declaration_error_is_detailed_in_the_log_only(
    error: Exception, client: str, log: str
) -> None:
    assert describe_seed_failure(FastMCP("seedless"), error) == SeedFailure(
        f"seed not built: {client}", f"seed not built: {log}"
    )


@pytest.fixture
def democonn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    def forget() -> None:
        for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
            del sys.modules[name]

    monkeypatch.syspath_prepend(str(tmp_path))
    forget()
    yield tmp_path
    forget()


@pytest.mark.spec(R999_11)
async def test_a_hidden_tool_is_not_named_to_a_client(
    democonn: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from scion_sdk.connector import build_server

    monkeypatch.setenv("MCP_DISABLED_TOOLS", "demo_internal")
    build(
        democonn,
        sources=SOURCES
        + "\nSOURCES += (source_meta(tool='demo_internal', source_id='demo-hidden',"
        " record_type='DemoHidden', id_field='id'),)\n",
    )
    mcp = build_server("democonn", command_args=["--transport", "stdio"])[1]
    async with Client(mcp) as client:
        status = json.loads((await client.read_resource("connector://status"))[0].text)
        seen = f"{client.instructions}{status}"
    assert status["seed"] == (
        "seed not built: connector_sources declares an unknown tool"
    )
    assert "demo_internal" not in seen
    assert "demo_internal" in capsys.readouterr().err


@pytest.mark.spec(R999_11)
def test_two_classes_with_nearly_one_name_are_both_declared(democonn: Path) -> None:
    ontology = ONTOLOGY + "demo:Demo_Item a owl:Class ; rdfs:subClassOf kg:Document .\n"
    assert {f"{DEMO}DemoItem", f"{DEMO}Demo_Item"} <= scan_ontology(
        [ontology]
    ).class_iris
    build(democonn, ontology=ontology)
    run_check("seed_served", resolve_connector("democonn"))
