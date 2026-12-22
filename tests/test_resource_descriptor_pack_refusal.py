"""Resource declarations must be validated at the actual pack boundary."""

from __future__ import annotations

import json

import pytest
from fastmcp import FastMCP

from scion_sdk.artifacts.pack import build_content_pack
from scion_sdk.artifacts.resources import ResourceArtifactKind
from scion_sdk.manifest.resource_descriptor import ResourceDeclarationError
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R074.5")
@pytest.mark.parametrize(
    ("override", "reason"),
    [
        ({"ontology_class": "urn:test:Missing"}, "RESOURCE_UNMAPPED"),
        ({"access_kind": "invalid"}, "ACCESS_KIND_UNKNOWN"),
        ({"access_kind": "stream_topic"}, "TRANSPORT_UNIMPLEMENTED"),
        ({"pagination": "sync_token"}, "PAGINATION_UNDECLARED"),
        ({"pagination": None}, "PAGINATION_UNDECLARED"),
        ({"credential_ref": "test-secret"}, "SECRET_IN_CONTRACT"),
        ({"credential_ref": "env://SAFE_REFERENCE"}, None),
    ],
)
async def test_pack_refuses_invalid_served_resource_descriptors(override, reason):
    server = FastMCP("test-connector")
    descriptor = {
        "name": "items",
        "uri": "data://test-connector/items",
        "kind": "data",
        "origin": "declared",
        "mapping_status": "declared",
        "ontology_class": "urn:test:Item",
        "access_kind": "mcp_tool",
        "operation": "list_items",
        "key_field": "id",
        "pagination": "cursor",
        **override,
    }

    @server.resource("ontology://test/schema.ttl")
    def ontology() -> str:
        return "<urn:test:Item> a <http://www.w3.org/2002/07/owl#Class> ."

    @server.resource("connector://resources")
    def declaration() -> str:
        return json.dumps({"connector": "test-connector", "descriptors": [descriptor]})

    @server.resource("data://test-connector/items")
    def data() -> str:
        return json.dumps(descriptor)

    async with McpTransport().session(TransportEndpoint(in_process=server)) as session:
        if reason is None:
            pack = await build_content_pack(
                session, connector="test-connector", kinds=(ResourceArtifactKind(),)
            )
            assert "connector://resources" in pack.resource_uris
        else:
            with pytest.raises(ResourceDeclarationError) as raised:
                await build_content_pack(
                    session, connector="test-connector", kinds=(ResourceArtifactKind(),)
                )
            assert raised.value.code == reason
            assert "test-secret" not in str(raised.value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R979")
async def test_a_derived_resource_with_no_class_is_served_without_a_contract():
    server = FastMCP("test-connector")
    descriptor = {
        "name": "items",
        "uri": "data://test-connector/items",
        "kind": "data",
        "origin": "derived",
        "mapping_status": "unmapped",
        "access_kind": "mcp_tool",
        "operation": "list_items",
    }

    @server.resource("connector://resources")
    def declaration() -> str:
        return json.dumps({"connector": "test-connector", "descriptors": [descriptor]})

    @server.resource("data://test-connector/items")
    def data() -> str:
        return json.dumps(descriptor)

    async with McpTransport().session(TransportEndpoint(in_process=server)) as session:
        pack = await build_content_pack(
            session, connector="test-connector", kinds=(ResourceArtifactKind(),)
        )

    assert pack.unmapped_resources == ("items",)
    assert "connector://resources" in pack.resource_uris
    assert "contract://test-connector" not in pack.resource_uris
