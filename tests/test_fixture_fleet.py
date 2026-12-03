"""The bundled fixture fleet covers the city coverage manifest (SCION-CONNECTOR-CONTROL-R932)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client

from scion_sdk.fixtures.coverage import FleetCoverageError, check_fleet_coverage
from scion_sdk.fixtures.fleet import (
    FLEET_ROOT,
    load_descriptor,
    load_descriptors,
    profile_roles,
)
from scion_sdk.fixtures.fleet.__main__ import build_server, main
from scion_sdk.mcp.fixture_mode import EVENTS_TOOL

_MANIFEST = Path(__file__).parent / "fixtures" / "city_coverage_manifest.json"


def _manifest() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(_MANIFEST.read_text(encoding="utf-8"))
    return document


async def _answer_one_call(role: str) -> None:
    _args, mcp = build_server(role, 8000)
    async with Client(mcp) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert "describe_role" in names
        result = await client.call_tool("describe_role", {})
        assert result.structured_content is not None
        assert result.structured_content["role"] == role
        assert result.meta is not None and result.meta["fixture_mode"] is True
        descriptor = load_descriptors()[role]
        assert (EVENTS_TOOL in names) == bool(descriptor["streams"])
        if descriptor["streams"]:
            events = (await client.call_tool(EVENTS_TOOL, {})).structured_content
            assert events is not None
            assert {e["stream"] for e in events["events"]} == set(descriptor["streams"])


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932")
def test_manifest_vector_is_the_city_coverage_manifest_shape() -> None:
    manifest = _manifest()
    assert set(manifest) == {
        "version",
        "catalogVersion",
        "roles",
        "capabilities",
        "streamKinds",
    }
    assert manifest["version"] == 1
    assert manifest["catalogVersion"] == 1
    for section in ("roles", "capabilities"):
        keys = [entry["key"] for entry in manifest[section]]
        assert keys == sorted(keys)
    assert manifest["streamKinds"] == sorted(manifest["streamKinds"])


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932")
def test_fleet_covers_every_role_capability_and_stream_of_the_manifest() -> None:
    manifest = _manifest()
    roles = tuple(role["key"] for role in manifest["roles"])
    assert profile_roles() == roles
    assert len(roles) == 35
    descriptors = load_descriptors()
    for role, descriptor in descriptors.items():
        assert descriptor["server"] == f"fixture-{role}"
        assert set(descriptor) == {"server", "classes", "capabilities", "streams"}
        asyncio.run(_answer_one_call(role))
    check_fleet_coverage(manifest, descriptors)

    # Removing one profile fails the check and names its role.
    reduced = {k: v for k, v in descriptors.items() if k != "fire-watch"}
    with pytest.raises(FleetCoverageError) as gap:
        check_fleet_coverage(manifest, reduced)
    assert gap.value.code == "COVERAGE_GAP"
    assert "role:fire-watch" in gap.value.missing
    assert "capability:alerts_fires" in gap.value.missing
    # A role added to the catalog fails until its profile exists.
    grown = {**manifest, "roles": [*manifest["roles"], {"key": "new-role"}]}
    with pytest.raises(FleetCoverageError, match="role:new-role"):
        check_fleet_coverage(grown, descriptors)
    # A stream kind or version the fleet does not know is refused.
    with pytest.raises(FleetCoverageError, match=r"stream:new\.kind"):
        check_fleet_coverage({**manifest, "streamKinds": ["new.kind"]}, descriptors)
    with pytest.raises(FleetCoverageError) as version:
        check_fleet_coverage({**manifest, "version": 2}, descriptors)
    assert version.value.code == "COVERAGE_VERSION"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932")
def test_list_prints_the_profile_names_and_serve_refuses_an_unknown_role(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["list"]) == 0
    assert capsys.readouterr().out.split() == list(profile_roles())
    assert main(["serve", "no-such-role"]) == 2
    assert (FLEET_ROOT / "port" / "descriptor.json").is_file()
    assert load_descriptor("port")["server"] == "fixture-port"
    with pytest.raises(KeyError):
        load_descriptor("no-such-role")
