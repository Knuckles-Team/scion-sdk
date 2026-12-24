"""Typed transport declarations and the live access-contract parser."""

from __future__ import annotations

import json
import os
import shutil
import ssl
import threading
import time
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import cast

import certifi
import httpx2
import pytest
import uvicorn
from fastmcp import FastMCP
from mcp.shared._httpx_utils import create_mcp_http_client

from scion_sdk.access_contract import (
    AccessContractError,
    TransportContract,
    parse_access_contracts,
)
from scion_sdk.contract_fields import AUTH_MODELS, STREAM_MODES
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport, client_target
from tests.declared_nothing import NOTHING


def _contract(kind: str, pushdown: str = '"time_range"') -> str:
    return f'''@prefix ac: <https://knuckles-team.github.io/ontology/access#> .
@prefix ex: <https://example.invalid/> .
ex:feed a ac:AccessContract ; ac:classIri ex:Event ; ac:sourceId "source" ;
 ac:entity "event" ; ac:keyField "id" ; ac:accessKind "{kind}" ;
 ac:operation "read" ; ac:authModel "sasl" ; ac:streaming "offset" ;
 ac:pushdown {pushdown} .'''


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R069.1")
def test_transport_contract_round_trips() -> None:
    assert "sasl" in AUTH_MODELS
    assert "offset" in STREAM_MODES
    mutable = {"time_range"}
    value = TransportContract(
        "stream_topic",
        "sasl",
        streaming="offset",
        pushdown=cast(frozenset[str], mutable),
    )
    mutable.add("filter")
    assert value.pushdown == frozenset({"time_range"})
    assert TransportContract(**asdict(value)) == value
    assert TransportContract.from_json(json.loads(json.dumps(value.to_json()))) == value
    with pytest.raises(ValueError, match="duplicate"):
        TransportContract.from_json(
            value.to_json() | {"pushdown": ["time_range", "time_range"]}
        )
    with pytest.raises(ValueError, match="protocol"):
        TransportContract("unknown", "none")
    with pytest.raises(ValueError, match="pushdown"):
        TransportContract("http_endpoint", "none", pushdown=frozenset({"unknown"}))


def test_turtle_reads_stream_contract_and_refuses_unsupported_pushdown() -> None:
    (value,) = parse_access_contracts(_contract("stream_topic"))
    assert value.transport == TransportContract(
        "stream_topic", "sasl", streaming="offset", pushdown=frozenset({"time_range"})
    )
    with pytest.raises(AccessContractError, match="invalid transport declaration"):
        parse_access_contracts(_contract("stream_topic", '"filter"'))


def test_stream_transport_requires_auth_model() -> None:
    with pytest.raises(AccessContractError, match="missing ac:authModel"):
        parse_access_contracts(
            _contract("stream_topic").replace(' ac:authModel "sasl" ;', "")
        )


@pytest.mark.parametrize(
    "protocol",
    [
        "http_endpoint",
        "graphql_query",
        "grpc_method",
        "odata_entity_set",
        "soap_operation",
        "jsonrpc_method",
        "mcp_tool",
        "a2a_skill",
        "sparql_endpoint",
        "graph_endpoint",
        "virtual_graph",
        "stream_topic",
        "change_feed",
        "webhook_event",
        "event_stream",
        "file_store",
        "directory",
        "mailbox",
        "calendar_collection",
    ],
)
def test_declared_protocols_round_trip(protocol: str) -> None:
    contract = TransportContract(protocol, "none")
    assert TransportContract(**asdict(contract)) == contract


def _served_server(descriptors, contracts_ttl: str = ""):  # type: ignore[no-untyped-def]
    from fastmcp import FastMCP
    from fastmcp.resources import TextResource
    from pydantic import AnyUrl

    from scion_sdk.ingest.live_declaration import source_meta
    from scion_sdk.mcp.declaration_resource import register_live_declaration

    server = FastMCP("demo-mcp")

    @server.tool(
        meta=source_meta(
            source_id="demo",
            record_type="Item",
            id_field="id",
            records_path="items",
            preset={
                "pagination": "cursor",
                "cursor_param": "cursor",
                "cursor_path": "cursor",
                "params_style": "args",
            },
        )
    )
    def read_items(cursor: str = ""):
        return {"items": [], "cursor": cursor}

    register_live_declaration(server, "demo-mcp", lambda: descriptors, declared=NOTHING)
    if contracts_ttl:
        uri = "ontology://demo-mcp/contracts.ttl"
        server.add_resource(
            TextResource(
                uri=AnyUrl(uri), name=uri, text=contracts_ttl, mime_type="text/turtle"
            )
        )
    return server


async def _certify(server):  # type: ignore[no-untyped-def]
    from scion_sdk.certify.certification import certify_connector
    from scion_sdk.ports.session import TransportEndpoint
    from scion_sdk.transports.mcp import McpTransport

    return await certify_connector(
        McpTransport(), TransportEndpoint(in_process=server), timeout_seconds=10
    )


def _descriptor(name: str, access_kind: str) -> dict[str, object]:
    return {
        "name": name,
        "uri": f"data://demo-mcp/{name}",
        "kind": "data",
        "origin": "declared",
        "ontology_class": None,
        "mapping_status": "unmapped",
        "fields": [],
        "access_kind": access_kind,
        "operation": "read_items",
        "pagination": "cursor",
    }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R069.2")
def test_registry_one_transport_per_protocol() -> None:
    import importlib

    from scion_sdk.manifest import resource_descriptor_model
    from scion_sdk.transports.registry import registered_transport, transport_matrix

    assert [
        r["protocol"]
        for r in transport_matrix(["mcp_tool", "stream_topic", "a2a_skill"])
    ] == ["a2a_skill", "mcp_tool"]
    expected = {
        "http_endpoint": (
            "scion_sdk.http.client",
            "api_key",
            "cursor",
            {"filter", "project", "sort", "limit"},
        ),
        "graphql_query": (
            "scion_sdk.transports.graphql",
            "bearer",
            "cursor",
            {"filter", "project", "limit"},
        ),
        "mcp_tool": (
            "scion_sdk.transports.mcp",
            "bearer",
            "cursor",
            {"filter", "limit"},
        ),
        "a2a_skill": ("scion_sdk.a2a.client", "bearer", "none", {"filter"}),
        "virtual_graph": (
            "scion_sdk.source_connectors.universal",
            "password",
            "cursor",
            {"filter", "project", "join", "aggregate", "limit", "time_range"},
        ),
    }
    for protocol, (module, auth, paging, pushdown) in expected.items():
        registration = registered_transport(protocol)
        assert registration is not None
        assert registration.module == module
        importlib.import_module(module)
        assert registration.contract.auth_model == auth
        assert registration.contract.paging == paging
        assert registration.contract.pushdown == pushdown
    assert registered_transport("stream_topic") is None
    assert not hasattr(resource_descriptor_model, "_RESOURCE_ACCESS_KINDS")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R069.3")
async def test_certification_checks_registry() -> None:
    clean = await _certify(_served_server([_descriptor("items", "http_endpoint")]))
    assert clean.transport_defects == ()
    assert clean.passed
    bad = await _certify(_served_server([_descriptor("feed", "stream_topic")]))
    assert any(d.startswith("TRANSPORT_UNIMPLEMENTED") for d in bad.transport_defects)
    assert not bad.passed


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R069.4")
async def test_transport_refusals() -> None:
    from scion_sdk.transports import registry
    from scion_sdk.transports.registry import (
        TransportRegistration,
        TransportRegistryError,
        check_declared_transports,
        register_transport,
        registered_transport,
    )

    before = dict(registry._REGISTRY)
    existing = registered_transport("mcp_tool")
    assert existing is not None
    with pytest.raises(TransportRegistryError) as duplicate:
        register_transport(
            TransportRegistration(TransportContract("mcp_tool", "none"), "x.y")
        )
    assert duplicate.value.code == "DUPLICATE_TRANSPORT"
    assert before == registry._REGISTRY
    (contract,) = parse_access_contracts(
        _contract("mcp_tool", '"filter", "join"').replace(
            'ac:authModel "sasl" ; ac:streaming "offset" ;', ""
        )
    )
    assert check_declared_transports([], [contract])[0].startswith(
        "PUSHDOWN_UNSUPPORTED"
    )
    unregistered = {"name": "n", "access_kind": "grpc_method"}
    assert check_declared_transports([unregistered], [])[0].startswith(
        "TRANSPORT_UNIMPLEMENTED"
    )
    unknown = {"name": "n", "access_kind": "carrier_pigeon"}
    assert check_declared_transports([unknown], [])[0].startswith("ACCESS_KIND_UNKNOWN")
    assert before == registry._REGISTRY


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R069.5")
async def test_certification_records_matrix() -> None:
    descriptors = [
        _descriptor("a", "http_endpoint"),
        _descriptor("b", "graphql_query"),
        _descriptor("c", "mcp_tool"),
    ]
    report = await _certify(_served_server(descriptors))
    matrix = report.document()["transports"]
    assert [row["protocol"] for row in matrix] == [
        "graphql_query",
        "http_endpoint",
        "mcp_tool",
    ]
    http = matrix[1]
    assert http["module"] == "scion_sdk.http.client"
    assert http["pushdown"] == ["filter", "limit", "project", "sort"]
    assert set(http) == {
        "protocol",
        "module",
        "auth_model",
        "paging",
        "streaming",
        "pushdown",
    }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.16")
async def test_sessions_share_the_trusted_authorities_until_they_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / "authorities.pem"
    shutil.copyfile(certifi.where(), store)
    monkeypatch.setenv("SSL_CERT_FILE", str(store))
    read: list[ssl.SSLContext] = []
    real = httpx2.create_ssl_context

    def create() -> ssl.SSLContext:
        read.append(real())
        return read[-1]

    monkeypatch.setattr(httpx2, "create_ssl_context", create)

    def client(name: str) -> httpx2.AsyncClient:
        target = client_target(TransportEndpoint(url=f"https://{name}.invalid/mcp"))
        opened: httpx2.AsyncClient = target.httpx_client_factory()
        return opened

    async with client("one") as one, client("two"):
        library = create_mcp_http_client()
        assert one.timeout == httpx2.Timeout(30.0, read=None)
        assert one.follow_redirects is library.follow_redirects is False
        await library.aclose()
    assert len(read) == 1
    assert read[0].verify_mode is ssl.CERT_REQUIRED and read[0].check_hostname

    os.utime(store, ns=(1, 1))
    async with client("one"):
        assert len(read) == 2


@pytest.fixture
def served_url() -> Iterator[str]:
    """A connector over streamable HTTP on a loopback port."""
    connector = FastMCP("served")
    connector.tool(lambda: "here", name="where")
    options = uvicorn.Config(connector.http_app(), port=0, log_level="error")
    server = uvicorn.Server(options)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until = time.monotonic() + 30
    while not server.started and time.monotonic() < until:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(30)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.16")
async def test_a_session_opens_over_http_with_the_installed_library(
    served_url: str,
) -> None:
    """The library decides with which options it calls the factory of the client."""
    endpoint = TransportEndpoint(url=served_url, timeout_seconds=20.0)
    async with McpTransport().session(endpoint) as session:
        assert [tool.name for tool in await session.list_tools()] == ["where"]
