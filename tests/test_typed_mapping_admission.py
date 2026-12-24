"""A typed mapping reaches the engine, and a malformed one is refused before it."""

import json

import pytest
from live_engine import live_ingest  # noqa: F401
from live_pack import enroll, import_captured, importer_client
from medulla.connector_pack import (
    ConnectorPackArchiveBuilder,
    ConnectorPackEntryContent,
)
from medulla.generated.connector_pack import PackEntryKind

from scion_sdk.artifacts.pack import declaration_content_schema
from scion_sdk.ontology_namespaces import CORE_NAMESPACE
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.sinks.medulla import (
    MedullaSink,
    _require_supported_mapping_contract,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.19")


def _pack(datatypes, *, declaration=None):
    server = ConnectorPackEntryContent(
        kind=PackEntryKind.MCP_SERVER,
        uri="mcp-server://typed-test",
        name="typed-test",
        media_type="application/json",
        body=b'{"name":"typed-test"}',
    )
    mapping = {
        "ontology_class": f"{CORE_NAMESPACE}Observation",
        "fields": {"time": "observationTime"},
    }
    if datatypes is not None:
        mapping["datatypes"] = datatypes
    resource = ConnectorPackEntryContent(
        kind=PackEntryKind.RESOURCE,
        uri="connector://resources",
        name="resources",
        media_type="application/json",
        body=declaration
        if declaration is not None
        else json.dumps(
            {"connector": "typed-test", "schema_mappings": {"Observation": mapping}}
        ).encode(),
        output_schema=declaration_content_schema(),
    )
    return CapturedConnectorPack(
        connector="typed-test",
        server_package_version="1",
        archive=ConnectorPackArchiveBuilder.build(server, (resource,)),
        resource_uris=frozenset({resource.uri}),
    )


async def _unexpected_authority(connector):
    raise AssertionError(f"authority requested for refused pack {connector}")


@pytest.mark.parametrize("datatypes", [[], "xsd:dateTime"])
async def test_malformed_mapping_refused_before_pack_authority(datatypes):
    pack = _pack(datatypes)
    sink = MedullaSink(object(), _unexpected_authority)
    with pytest.raises(ValueError, match="datatypes of a schema mapping"):
        await sink.import_pack(pack)


@pytest.mark.parametrize("datatypes", [None, {}, {"time": "xsd:dateTime"}])
def test_a_mapping_with_or_without_datatypes_is_admissible(datatypes):
    _require_supported_mapping_contract(_pack(datatypes))


async def test_duplicate_nested_datatypes_refused_before_pack_authority():
    declaration = (
        b'{"connector":"typed-test","schema_mappings":{"Observation":'
        b'{"datatypes":{"time":"xsd:dateTime"},"datatypes":{}}}}'
    )
    sink = MedullaSink(object(), _unexpected_authority)
    with pytest.raises(ValueError, match="connector resource declaration is invalid"):
        await sink.import_pack(_pack(None, declaration=declaration))


async def test_the_engine_reads_a_known_datatype_and_refuses_an_unknown_one(
    live_ingest,  # noqa: F811
):
    enroll()
    client = await importer_client()
    try:
        await import_captured(client, _pack({"time": "xsd:dateTime"}), "none")
        with pytest.raises(AssertionError, match="schema mappings are invalid"):
            await import_captured(client, _pack({"time": "xsd:invented"}))
    finally:
        await client.close()
