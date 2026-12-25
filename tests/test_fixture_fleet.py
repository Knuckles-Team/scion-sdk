"""The bundled fixture fleet covers the city coverage manifest (SCION-CONNECTOR-CONTROL-R932)."""

from __future__ import annotations

import asyncio
import json
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from mcp.shared.exceptions import MCPError

from scion_sdk.fixtures.coverage import FleetCoverageError, check_fleet_coverage
from scion_sdk.fixtures.fleet import (
    FLEET_ROOT,
    load_descriptor,
    load_descriptors,
    profile_roles,
)
from scion_sdk.fixtures.fleet.__main__ import build_server, main
from scion_sdk.manifest.release_digest import (
    ReleaseDigestError,
    ReleaseEvidence,
    read_release_evidence,
)
from scion_sdk.mcp.content import RELEASE_URI
from scion_sdk.mcp.fixture_mode import EVENTS_TOOL, FixtureStore
from scion_sdk.runner.errors import ReleaseVerificationError
from scion_sdk.runner.provisioning import verify_release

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


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932.2")
async def test_each_recorded_tool_states_its_effect_and_a_destructive_one_asks() -> (
    None
):
    kinds: dict[str, set[str]] = {}
    for role in profile_roles():
        _args, mcp = build_server(role, 8000)
        async with Client(mcp) as client:
            for tool in await client.list_tools():
                hints = tool.annotations
                assert hints is not None, (role, tool.name)
                kind = "read" if hints.read_only_hint else "write"
                kind = "destructive" if hints.destructive_hint else kind
                kinds.setdefault(kind, set()).add(role)
                if tool.name.startswith(("read_", "describe_")):
                    assert kind == "read", (role, tool.name)
                if kind == "destructive":
                    with pytest.raises(MCPError, match="approval_required"):
                        await client.call_tool(tool.name, {})
                else:
                    assert not (await client.call_tool(tool.name, {})).is_error
    assert kinds["read"] == set(profile_roles())
    assert len(kinds["write"]) == 5 and len(kinds["destructive"]) == 3


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932.2")
@pytest.mark.parametrize("second", ["write", "harmless"])
def test_two_effects_or_an_unknown_one_refuse_to_load(
    tmp_path: Path, second: str
) -> None:
    entries = [
        {"tool": "look", "effect": effect, "arguments": {"n": n}, "result": {}}
        for n, effect in enumerate(("read", second))
    ]
    (tmp_path / "calls.json").write_text(json.dumps(entries), "utf-8")
    with pytest.raises(ValueError, match="look needs one effect"):
        FixtureStore.load(tmp_path)


def _ontology_classes() -> set[str]:
    from medulla import ontology as medulla_ontology
    from rdflib import RDF, RDFS, Graph, URIRef
    from rdflib.namespace import OWL

    graph = Graph()
    root = Path(next(iter(medulla_ontology.__path__)))
    for path in sorted(root.glob("*.ttl")):
        graph.parse(path, format="turtle")
    return {
        str(subject)
        for kind in (OWL.Class, RDFS.Class)
        for subject in graph.subjects(RDF.type, kind)
        if isinstance(subject, URIRef)
    }


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932")
def test_every_fixture_class_iri_is_a_class_of_the_engine_ontology() -> None:
    known = _ontology_classes()
    unknown = {
        role: sorted(iri for iri in descriptor["classes"] if iri not in known)
        for role, descriptor in load_descriptors().items()
    }
    assert {role: iris for role, iris in unknown.items() if iris} == {}
    anchors = {iri for role in _manifest()["roles"] for iri in role["classAnchors"]}
    assert sorted(anchors - known) == []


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


class _View:
    """The two reads ``verify_release`` makes, over an in-process client."""

    def __init__(self, client: Client[Any]) -> None:
        self._client = client

    async def list_resources(self) -> list[Any]:
        return list(await self._client.list_resources())

    async def read_resource(self, uri: str) -> str:
        contents = await self._client.read_resource(uri)
        return str(contents[0].text)  # type: ignore[union-attr]


class _Pins:
    def __init__(self, *digests: str) -> None:
        self._digests = frozenset(digests)
        self.asked: list[tuple[str, str]] = []

    async def pinned_digests(self, distribution: str, version: str) -> frozenset[str]:
        self.asked.append((distribution, version))
        return self._digests


_WHEEL_DIGEST = "ab" * 32


def _serve_installed(
    monkeypatch: pytest.MonkeyPatch, digest: str | None = _WHEEL_DIGEST
) -> list[str]:
    """Stand in for the installed wheel: the digest it would hash, or none for a source checkout."""
    asked: list[str] = []

    def installed(distribution: str) -> ReleaseEvidence:
        asked.append(distribution)
        if digest is None:
            raise ReleaseDigestError("the distribution is not installed")
        return ReleaseEvidence(distribution, metadata.version(distribution), digest)

    monkeypatch.setattr("scion_sdk.mcp.content.installed_release_evidence", installed)
    return asked


async def _verify(role: str, pins: _Pins) -> None:
    _args, mcp = build_server(role, 8000)
    async with Client(mcp) as client:
        await verify_release(_View(client), f"fixture-{role}", pins)  # type: ignore[arg-type]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932.1")
async def test_every_profile_serves_the_scion_sdk_release_evidence_and_the_gate_admits_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _serve_installed(monkeypatch)
    version = metadata.version("scion-sdk")
    for role in profile_roles():
        pins = _Pins(f"content-sha256:{_WHEEL_DIGEST}")
        _args, mcp = build_server(role, 8000)
        async with Client(mcp) as client:
            view = _View(client)
            evidence = read_release_evidence(await view.read_resource(RELEASE_URI))
            assert evidence == ReleaseEvidence("scion-sdk", version, _WHEEL_DIGEST)
            await verify_release(view, f"fixture-{role}", pins)  # type: ignore[arg-type]
        assert pins.asked == [("scion-sdk", version)]
    assert set(asked) == {"scion-sdk"}
    assert len(profile_roles()) == 35


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R932.1")
async def test_tampered_or_missing_evidence_is_refused_by_the_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The served digest is not the one the release recorded.
    _serve_installed(monkeypatch, digest="cd" * 32)
    with pytest.raises(ReleaseVerificationError) as mismatch:
        await _verify("bank", _Pins(f"content-sha256:{_WHEEL_DIGEST}"))
    assert mismatch.value.code == "RELEASE_DIGEST_MISMATCH"
    # No release record exists for the distribution.
    _serve_installed(monkeypatch)
    with pytest.raises(ReleaseVerificationError) as missing:
        await _verify("bank", _Pins())
    assert missing.value.code == "RELEASE_PIN_MISSING"
    # A source checkout serves no evidence at all.
    _serve_installed(monkeypatch, digest=None)
    with pytest.raises(ReleaseVerificationError) as unreported:
        await _verify("bank", _Pins(f"content-sha256:{_WHEEL_DIGEST}"))
    assert unreported.value.code == "RELEASE_DIGEST_UNREPORTED"
