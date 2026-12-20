"""Certification checks the link edges a connector declares (SCION-SOURCE-INGEST-R926.4)."""

from __future__ import annotations

from typing import Any

import pytest
from fastmcp import FastMCP
from mcp_types import ToolAnnotations

from scion_sdk.certify.certification import CertificationReport, certify_connector
from scion_sdk.certify.read_only_check import ToolFixture
from scion_sdk.ingest.live_declaration import source_meta
from scion_sdk.links.conformance import LinkEdgeVerdict, check_link_edges
from scion_sdk.manifest.live_contract import validate_live_tool_contract
from scion_sdk.manifest.sources import IngestSourceSpec
from scion_sdk.mcp.declaration_resource import register_live_declaration
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport
from tests.declared_nothing import NOTHING
from tests.links.link_support import (
    UNDECLARED_PROPERTY,
    install,
    peer_contract,
    source,
    ticket_contract,
)

ANCHOR = {
    "relationship": "hasLinkKey",
    "target_field": "number",
    "contract": "ticket-link",
    "role": "anchor",
}


def _specs(record_type: str, edge: dict[str, Any]) -> list[IngestSourceSpec]:
    return [IngestSourceSpec.model_validate(source(record_type, [edge]))]


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.4")
def test_each_refusal_code_has_a_failing_declaration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(
        monkeypatch,
        ticket_contract(),
        peer_contract(),
        ticket_contract(name="orphan-link", derived_property=UNDECLARED_PROPERTY),
    )
    good: LinkEdgeVerdict
    (good,) = check_link_edges(_specs("Ticket", ANCHOR))
    assert good.certified and good.code == ""
    unknown = check_link_edges(_specs("Ticket", ANCHOR | {"contract": "nope"}))
    wrong_class = check_link_edges(_specs("ChatRoom", ANCHOR))
    wrong_role = check_link_edges(_specs("Ticket", ANCHOR | {"role": "peer"}))
    peer_as_anchor = check_link_edges(
        _specs("Node", ANCHOR | {"contract": "host-link"})
    )
    undeclared = check_link_edges(
        _specs("Ticket", ANCHOR | {"contract": "orphan-link"})
    )
    codes = [
        v.code
        for v in (*unknown, *wrong_class, *wrong_role, *peer_as_anchor, *undeclared)
    ]
    assert codes == [
        "LINK_CONTRACT_UNKNOWN",
        "LINK_ROLE_CLASS_MISMATCH",
        "LINK_ROLE_CLASS_MISMATCH",
        "LINK_ROLE_CLASS_MISMATCH",
        "LINK_PROPERTY_UNDECLARED",
    ]
    assert not any(v.certified for v in (*unknown, *undeclared))
    assert check_link_edges(
        _specs("Node", ANCHOR | {"contract": "host-link", "role": "peer"})
    )[0].certified


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.4")
def test_a_declaration_with_no_contract_edge_has_no_link_verdict() -> None:
    plain = {"relationship": "owner", "target_field": "owner", "target_type": "Person"}
    assert check_link_edges(_specs("Ticket", plain)) == ()


def _server(edge: dict[str, Any]) -> FastMCP:
    server = FastMCP("demo")
    meta = source_meta(
        source_id="tickets",
        record_type="Ticket",
        id_field="id",
        preset={"params_style": "args"},
        edges=[edge],
    )

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True), meta=meta)
    def read_tickets() -> dict:
        return {"items": []}

    register_live_declaration(server, "demo", declared=NOTHING)
    return server


async def _certify(server: FastMCP) -> CertificationReport:
    transport = McpTransport()
    endpoint = TransportEndpoint(in_process=server)
    async with transport.session(endpoint) as session:
        pin = validate_live_tool_contract(
            await session.list_tools(), tool_name="read_tickets"
        ).compatibility_sha256
    fixture = ToolFixture(
        tool="read_tickets",
        fingerprint=pin,
        arguments={},
        observed_effects=frozenset(),
    )
    return await certify_connector(
        transport, endpoint, timeout_seconds=10, fixtures={"read_tickets": fixture}
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.4")
async def test_certification_refuses_a_link_edge_with_the_wrong_role_or_class(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install(monkeypatch, ticket_contract())
    valid = await _certify(_server(ANCHOR))
    assert valid.passed
    (verdict,) = valid.link_edges
    assert verdict.certified and (verdict.contract, verdict.role) == (
        "ticket-link",
        "anchor",
    )
    assert valid.document()["link_edges"] == [verdict.document()]

    wrong = await _certify(
        _server(ANCHOR | {"relationship": "timelineOf", "role": "reference"})
    )
    assert not wrong.passed
    assert wrong.link_edges[0].code == "LINK_ROLE_CLASS_MISMATCH"
    assert wrong.document()["link_edges"][0]["certified"] is False

    unknown = await _certify(_server(ANCHOR | {"contract": "nope"}))
    assert not unknown.passed
    assert unknown.link_edges[0].code == "LINK_CONTRACT_UNKNOWN"


@pytest.mark.spec("SCION-SOURCE-INGEST-R926.4")
async def test_a_connector_with_no_contract_edge_certifies_as_before() -> None:
    server = FastMCP("demo")

    @server.tool(
        annotations=ToolAnnotations(readOnlyHint=True),
        meta=source_meta(
            source_id="items",
            record_type="Item",
            id_field="id",
            preset={"params_style": "args"},
        ),
    )
    def read_tickets() -> dict:
        return {"items": []}

    register_live_declaration(server, "demo", declared=NOTHING)
    report = await _certify(server)
    assert report.passed and report.link_edges == ()
