"""A retired ontology address is found, named with what replaced it, and never released."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import FastMCP
from fastmcp.resources import TextResource
from pydantic import AnyUrl

from scion_sdk.artifacts.delivered_pack import DeliveredPack
from scion_sdk.artifacts.served_pack import build_served_pack
from scion_sdk.ontology.core_catalog import RetiredAddresses, retired_addresses
from scion_sdk.ontology.retired_addresses import (
    RetiredUse,
    current_address,
    retired_in_pack,
)
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.testing import release_pack
from scion_sdk.testing.release_pack import PackBuildError
from scion_sdk.transports.mcp import McpTransport
from tests.ontology.test_core_catalog import RETIRED_SOURCE, _load_generator

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R939.1")

BASE = "https://knuckles-team.github.io/ontology/"
OLD = "http://knuckles.team/kg"


async def _pack(turtle: str) -> CapturedConnectorPack:
    server: FastMCP[object] = FastMCP("demo", version="1.0.0")
    uri = "ontology://demo/demo.ttl"
    server.add_resource(
        TextResource(uri=AnyUrl(uri), name=uri, text=turtle, mime_type="text/turtle")
    )
    endpoint = TransportEndpoint(in_process=server)
    async with McpTransport().session(endpoint) as session:
        return await build_served_pack(session, connector="demo-mcp")


@pytest.mark.parametrize(
    ("address", "current"),
    [
        (f"{BASE}core#Person", None),
        ("https://example.test/onto#Thing", None),
        (f"{BASE}catalog#Team", f"{BASE}catalog#TeamAsset"),
        (f"{BASE}catalog#TeamMember", None),  # a whole name, not the start of one
        (f"{OLD}#Service", f"{BASE}core#Service"),
        (f"{OLD}/demo#Thing", f"{BASE}demo#Thing"),
        (f"{OLD}/catalog#Team", f"{BASE}catalog#TeamAsset"),  # moved and renamed
        ("http://knuckles.team/other", ""),
    ],
)
def test_an_address_is_current_replaced_or_without_a_name(
    address: str, current: str | None
) -> None:
    assert current_address(address) == current


def test_no_replacement_is_retired_itself() -> None:
    retired = retired_addresses()
    assert isinstance(retired, RetiredAddresses)
    assert len(retired.terms) > 30 and len(retired.namespaces) > 30
    replacements = {new for _, new in (*retired.terms, *retired.namespaces)}
    assert {new: current_address(new) for new in replacements} == dict.fromkeys(
        replacements
    )


async def test_a_term_behind_a_prefix_is_found_and_the_build_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pack = await _pack(
        f"@prefix i: <{BASE}infrastructure#> .\n"
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        f"i:Host a owl:Class . <{BASE}demo#Box> a owl:Class .\n"
    )
    entry = "ontology://demo/demo.ttl"
    use = RetiredUse(entry, f"{BASE}infrastructure#Host", f"{BASE}core#Machine")
    assert list(retired_in_pack(pack)) == [use]
    assert str(use) == f"{use.address} in {entry} is now {use.current}"
    built = DeliveredPack(pack)
    monkeypatch.setattr(release_pack, "_built", lambda *_: built)
    monkeypatch.setattr(release_pack, "package_folder", lambda _: Path())
    monkeypatch.setattr(release_pack, "census", lambda _: ())
    with pytest.raises(PackBuildError) as refused:
        release_pack.build_release_pack("demo")
    assert str(refused.value) == f"RETIRED_ADDRESS: {use}"


async def test_a_pack_with_current_addresses_names_nothing() -> None:
    pack = await _pack(f"<{BASE}demo#Box> a <http://www.w3.org/2002/07/owl#Class> .\n")
    assert not list(retired_in_pack(pack))


def test_the_lists_are_read_from_the_source_of_the_engine() -> None:
    gen = _load_generator()
    base = (
        'macro_rules! ontology_base {\n () => {\n "https://example.test/onto/"\n };\n}'
    )
    assert gen.retired_addresses(RETIRED_SOURCE, base) == {
        "terms": [
            [
                "https://example.test/onto/mini#Old",
                "https://example.test/onto/mini#Thing",
            ]
        ],
        "namespaces": [
            ["http://old.example/kg#", "https://example.test/onto/core#"],
            ["http://old.example/kg/", "https://example.test/onto/"],
        ],
        "hosts": ["old.example/"],
    }
    unread = RETIRED_SOURCE.replace('"http://old.example/kg#"', "OLD_NAME")
    for source in (unread, "", RETIRED_SOURCE.replace("REWRITES", "OTHERS")):
        with pytest.raises(gen.CatalogError):
            gen.retired_addresses(source, base)
