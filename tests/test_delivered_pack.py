"""A released connector brings its finished pack along, and the pack is checked."""

from __future__ import annotations

import gzip
import json
import shutil
import tracemalloc
import zipfile
from pathlib import Path
from typing import Any

import pytest
from connector_dist import build
from fastmcp import FastMCP
from fastmcp.resources import TextResource
from pydantic import AnyUrl

from scion_sdk.artifacts import delivered_pack
from scion_sdk.artifacts.delivered_pack import (
    CONTENT_PIN,
    PACK_FILE,
    PACK_PIN,
    PACK_URI,
    DeliveredPack,
    DeliveredPackError,
    content_digest,
    document_pin,
    pack_document,
    pack_file,
    read_pack_document,
    read_pack_file,
    wheel_pack_document,
    wheel_pack_pins,
)
from scion_sdk.artifacts.served_pack import build_served_pack, pack_named
from scion_sdk.mcp.content import ConnectorContent, register_pack_resource
from scion_sdk.ports.errors import MalformedArtifactError, McpTransportError
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.testing import pack_cli
from scion_sdk.testing.release_pack import (
    PackBuildError,
    build_release_pack,
    require_no_secret_answers,
)
from scion_sdk.transports.mcp import McpTransport

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R650.1.6")

_SWITCHED = """
import dataclasses, os

def _hook(context):
    from scion_sdk.config import setting
    if setting("DEMO_ENABLE_REPORTS", "") == "true":
        @context.server.tool(annotations={"readOnlyHint": True})
        def demo_report() -> str:
            "Give the report."
            return ""
    if setting("DEMO_EXTRA_URL", ""):
        @context.server.tool(annotations={"readOnlyHint": True})
        def demo_extra() -> str:
            "Read the second backend."
            return ""

connector = dataclasses.replace(connector, extra_registrations=(_hook,))
"""


_ONTOLOGY = """\
@prefix owl: <http://www.w3.org/2002/07/owl#> .
<https://knuckles-team.github.io/ontology/core#Widget> a owl:Class .
"""
_WIDGETS = {
    "name": "widgets",
    "uri": "data://demo-mcp/widgets",
    "ontology_class": "https://knuckles-team.github.io/ontology/core#Widget",
    "mapping_status": "proposed",
    "operation": "list_widgets",
    "key_field": "id",
    "pagination": "none",
    "origin": "derived",
}
_RESOURCES = {
    "ontology://demo-mcp/demo.ttl": _ONTOLOGY,
    "data://demo-mcp/widgets": json.dumps(_WIDGETS),
    "connector://resources": json.dumps(
        {"connector": "demo-mcp", "descriptors": [_WIDGETS]}
    ),
}


async def _pack(name: str = "demo-mcp", *, data: bool = True) -> DeliveredPack:
    """A small pack with a tool, a declared resource and so a source contract."""
    server: FastMCP[Any] = FastMCP("demo", version="1.0.0")
    for uri, body in _RESOURCES.items() if data else ():
        server.add_resource(TextResource(uri=AnyUrl(uri), name=uri, text=body))

    @server.tool(annotations={"readOnlyHint": True})
    def demo_list(limit: int = 3) -> list[str]:
        """List the demo items: Ä."""
        return []

    endpoint = TransportEndpoint(in_process=server)
    async with McpTransport().session(endpoint) as session:
        pack = await build_served_pack(session, connector=name)
    return DeliveredPack(pack, {"demo_list": ("B", "A")})


def _tree(root: Path) -> Path:
    build(root)
    (root / "pyproject.toml").write_text(
        '[project.entry-points."scion_sdk.connector"]\ndemo-mcp = "democonn:connector"\n',
        encoding="utf-8",
    )
    return root


async def test_a_pack_comes_back_as_it_was_and_the_same_pack_gives_the_same_bytes() -> (
    None
):
    delivered = await _pack()
    document = pack_document(delivered)
    back = read_pack_document(read_pack_file(pack_file(document)))
    assert back.pack == delivered.pack
    assert back.conditions == {"demo_list": ("A", "B")}
    assert pack_document(back) == document == pack_document(await _pack())
    assert document_pin(document).startswith(PACK_PIN)


async def test_a_host_that_serves_it_under_another_name_gets_the_pack_of_that_name() -> (
    None
):
    pack = (await _pack(data=False)).pack
    other = (await _pack("other-mcp", data=False)).pack
    assert content_digest(pack) != content_digest(other)
    assert pack_named(pack, "other-mcp") == other
    assert pack_named(pack, "demo-mcp") is pack


async def test_a_connector_with_data_resources_keeps_its_name_in_both_ways() -> None:
    pack = (await _pack()).pack
    assert "contract://demo-mcp" in pack.resource_uris
    with pytest.raises(MalformedArtifactError, match="RESOURCE_URI_INVALID"):
        pack_named(pack, "other-mcp")
    with pytest.raises(ValueError, match="RESOURCE_URI_INVALID"):
        await _pack("other-mcp")


async def test_what_is_not_a_pack_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = pack_document(await _pack())
    head, _, data = document.partition(b"\n")
    newer = json.dumps({**json.loads(head), "schema": 2}).encode() + b"\n" + data
    with pytest.raises(DeliveredPackError, match="PACK_FORMAT_UNKNOWN"):
        read_pack_document(newer)
    for wrong in (b"", b"{}\n", head, document[:-1], b"[]\n" + data):
        with pytest.raises(DeliveredPackError, match="PACK_INVALID"):
            read_pack_document(wrong)
    packed = pack_file(document)
    for wrong in (b"", packed[:-1], packed + b"x", document):
        with pytest.raises(DeliveredPackError, match="PACK_INVALID"):
            read_pack_file(wrong)
    monkeypatch.setattr(delivered_pack, "MAX_DOCUMENT_BYTES", len(document) - 1)
    for call, value in ((read_pack_file, packed), (pack_file, document)):
        with pytest.raises(DeliveredPackError, match="PACK_TOO_LARGE"):
            call(value)


def test_a_small_file_is_not_unpacked_beyond_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ten_thousand_tools = 63_500_000
    assert 2 * ten_thousand_tools <= delivered_pack.MAX_DOCUMENT_BYTES
    bound = 1 << 20
    monkeypatch.setattr(delivered_pack, "MAX_DOCUMENT_BYTES", bound)
    bomb = gzip.compress(bytes(32 * bound))
    assert len(bomb) < delivered_pack.MAX_FILE_BYTES
    tracemalloc.start()
    try:
        with pytest.raises(DeliveredPackError, match="PACK_TOO_LARGE"):
            read_pack_file(bomb)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 4 * bound


async def test_the_pack_of_a_wheel_gives_the_entries_of_its_release_record(
    tmp_path: Path,
) -> None:
    delivered = await _pack()
    document = pack_document(delivered)

    def wheel(name: str, *files: str, owner: str = "demo-mcp") -> Path:
        with zipfile.ZipFile(tmp_path / name, "w") as archive:
            archive.writestr(
                "democonn-1.0.0.dist-info/entry_points.txt",
                f"[scion_sdk.connector]\n{owner} = democonn:connector\n"
                if owner
                else "",
            )
            for file in files:
                archive.writestr(file, pack_file(document))
        return tmp_path / name

    held = wheel("held.whl", f"democonn/{PACK_FILE}")
    assert wheel_pack_document(held) == document
    assert wheel_pack_pins(held) == (
        document_pin(document),
        CONTENT_PIN + content_digest(delivered.pack),
    )
    assert wheel_pack_pins(wheel("none.whl", "democonn/__init__.py")) == ()
    with pytest.raises(DeliveredPackError, match="two packs"):
        wheel_pack_document(wheel("two.whl", f"a/{PACK_FILE}", f"b/{PACK_FILE}"))
    # The digest proves the bytes; only the wheel says whose pack may lie in it.
    for owner in ("other-mcp", ""):
        foreign = wheel("foreign.whl", f"democonn/{PACK_FILE}", owner=owner)
        for read in (wheel_pack_document, wheel_pack_pins):
            with pytest.raises(DeliveredPackError, match="PACK_OWNER_MISMATCH"):
                read(foreign)


async def test_the_running_connector_serves_the_file_and_no_pack_holds_it(
    tmp_path: Path,
) -> None:
    content = ConnectorContent("demo-mcp", tmp_path, "1.0.0")
    server: FastMCP[Any] = FastMCP("demo", version="1.0.0")
    assert not register_pack_resource(server, content), "a checkout holds no pack"
    packed = pack_file(pack_document(await _pack()))
    (tmp_path / PACK_FILE).write_bytes(packed)
    assert register_pack_resource(server, content)
    server.add_resource(
        TextResource(uri=AnyUrl("connector://note"), name="note", text="text")
    )
    async with McpTransport().session(TransportEndpoint(in_process=server)) as session:
        assert await session.read_resource_bytes(PACK_URI, len(packed)) == packed
        with pytest.raises(McpTransportError, match="is over"):
            await session.read_resource_bytes(PACK_URI, len(packed) - 3)
        with pytest.raises(McpTransportError, match="not one binary"):
            await session.read_resource_bytes("connector://note", 100)
        pack = await build_served_pack(session, connector="demo-mcp")
    assert PACK_URI not in {entry.uri for entry in pack.archive.entries}


def test_the_release_pack_holds_every_tool_and_names_the_setting_it_needs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tree = _tree(tmp_path / "tree")
    init = tree / "democonn" / "__init__.py"
    init.write_text(init.read_text("utf-8") + _SWITCHED, encoding="utf-8")
    for prompt in (tree / "democonn" / "prompts").glob("*.json"):
        names = '["demo_list_items", "demo_ex*", "demo_re*"]'
        text = prompt.read_text("utf-8").replace('["demo_list_items"]', names)
        prompt.write_text(text, encoding="utf-8")
    monkeypatch.syspath_prepend(str(tree))
    monkeypatch.setenv("DEMO_ENABLE_REPORTS", "false")
    assert pack_cli.main([str(tree)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["conditions"] == {
        "demo_extra": ["DEMO_EXTRA_URL"],
        "demo_report": ["DEMO_ENABLE_REPORTS"],
    }
    file = tree / "democonn" / PACK_FILE
    document = read_pack_file(file.read_bytes())
    tools = {
        entry.name
        for entry in read_pack_document(document).pack.archive.entries
        if entry.kind.value == "tool"
    }
    assert tools == {"demo_list_items", "demo_extra", "demo_report"}
    assert printed["digests"][0] == document_pin(document)
    assert (tree / "MANIFEST.in").read_text(
        "utf-8"
    ) == f"include democonn/{PACK_FILE}\n"
    assert pack_cli.main([str(tree), "--check"]) == 0


_SHOWS_A_SECRET = """
import dataclasses

def _hook(context):
    from pydantic import BaseModel
    from scion_sdk.config import setting

    class Trial(BaseModel):
        api_keys: list[str]

    if setting("DEMO_ENABLE_REPORTS", "") == "true":
        @context.server.tool(annotations={"readOnlyHint": True}, meta={"effect": "read"})
        def demo_report() -> Trial:
            "Give the report."
            raise NotImplementedError

connector = dataclasses.replace(connector, extra_registrations=(_hook,))
"""


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.26")
def test_a_tool_that_shows_a_secret_stops_the_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    tree = _tree(tmp_path / "tree")
    init = tree / "democonn" / "__init__.py"
    init.write_text(init.read_text("utf-8") + _SHOWS_A_SECRET, encoding="utf-8")
    for prompt in (tree / "democonn" / "prompts").glob("*.json"):
        text = prompt.read_text("utf-8")
        names = '["demo_list_items", "demo_re*"]'
        prompt.write_text(text.replace('["demo_list_items"]', names), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tree))
    require_no_secret_answers("democonn", {})
    with pytest.raises(PackBuildError, match="demo_report"):
        require_no_secret_answers("democonn", {"DEMO_ENABLE_REPORTS": "true"})
    # The tool is served only with a setting; the release reads it all the same.
    assert pack_cli.main([str(tree)]) == 2
    assert "SECRET_IN_READ demo_report: api_keys" in caplog.text
    assert not (tree / "democonn" / PACK_FILE).exists()


def test_a_pack_that_another_build_does_not_give_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    tree = _tree(tmp_path / "tree")
    monkeypatch.syspath_prepend(str(tree))
    assert pack_cli.main([str(tree), "--check"]) == 2
    assert "is missing" in caplog.text
    assert pack_cli.main([str(tree)]) == 0
    client = tree / "democonn" / "client.py"
    text = client.read_text("utf-8")
    client.write_text(text.replace("List the demo", "List all demo"), encoding="utf-8")
    shutil.rmtree(tree / "democonn" / "__pycache__", ignore_errors=True)
    assert pack_cli.main([str(tree), "--check"]) == 2
    assert "PACK_NOT_REPRODUCIBLE" in caplog.text
    assert "demo_list_items" in caplog.text


def test_a_connector_that_does_not_start_gives_no_pack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    tree = _tree(tmp_path / "tree")
    init = tree / "democonn" / "__init__.py"
    init.write_text("raise RuntimeError('broken')\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tree))
    with pytest.raises(PackBuildError, match="broken"):
        build_release_pack("democonn")
    assert not (tree / "democonn" / PACK_FILE).exists()
    (tree / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    assert pack_cli.main([str(tree)]) == 2
    assert "declares no connector" in caplog.text
