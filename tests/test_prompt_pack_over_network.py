"""A pack captured over HTTP from a server process takes its prompts from that server."""

import hashlib
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scion_sdk.artifacts.pack import build_content_pack
from scion_sdk.artifacts.prompts import BLUEPRINT_META_KEY as SERVED_KEY
from scion_sdk.artifacts.prompts import MAX_BLUEPRINT_BYTES, PromptArtifactKind
from scion_sdk.manifest.prompt_source import (
    BLUEPRINT_META_KEY,
    completed_blueprint,
    served_blueprint,
)
from scion_sdk.ports.session import TransportEndpoint
from scion_sdk.transports.mcp import McpTransport

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R970")

_SERVER = """
import sys
from pathlib import Path
from fastmcp import FastMCP
from scion_sdk.mcp.content import ConnectorContent, register_connector_content

mcp = FastMCP("demo-agent", version="1.0.0")
root = Path(sys.argv[1])
register_connector_content(
    mcp, ConnectorContent(connector="demo-agent", package_root=root, package_version="1.0.0")
)

@mcp.prompt
def hand_written() -> str:
    return "a prompt with no blueprint"

mcp.run(transport="streamable-http", host="127.0.0.1", port=int(sys.argv[2]))
"""


def _write(root: Path, name: str, **fields: object) -> None:
    document = {"instructions": {"core_directive": f"Do {name}."}, **fields}
    (root / "prompts" / f"{name}.json").write_text(json.dumps(document))


def _port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _capture(url: str):
    async with McpTransport().session(TransportEndpoint(url=url)) as session:
        listed = {prompt.name: prompt for prompt in await session.list_prompts()}
        assert BLUEPRINT_META_KEY in listed["triage"].meta
        assert SERVED_KEY == BLUEPRINT_META_KEY
        return await build_content_pack(
            session, connector="demo-agent", kinds=(PromptArtifactKind(),)
        )


async def test_prompts_are_packed_from_a_server_over_the_network(tmp_path: Path):
    root = tmp_path / "package"
    (root / "prompts").mkdir(parents=True)
    _write(root, "triage")
    _write(root, "follow-up", extends="prompt://demo-agent/triage", compose="append")
    _write(root, "huge", notes="x" * MAX_BLUEPRINT_BYTES)
    _write(root, "broken", content="a body outside its place")
    script = tmp_path / "server.py"
    script.write_text(_SERVER)
    port = _port()
    process = subprocess.Popen([sys.executable, str(script), str(root), str(port)])
    try:
        deadline = time.monotonic() + 30
        while socket.socket().connect_ex(("127.0.0.1", port)):
            assert process.poll() is None and time.monotonic() < deadline
            time.sleep(0.1)
        # The packer has no sources: nothing is read from this disk by it.
        pack = await _capture(f"http://127.0.0.1:{port}/mcp")
    finally:
        process.terminate()
        process.wait(timeout=10)
    assert sorted(pack.refused_prompts) == [
        ("broken", "PROMPT_BLUEPRINT_INVALID"),
        ("hand_written", "PROMPT_BLUEPRINT_UNSERVED"),
        ("huge", "PROMPT_BLUEPRINT_UNSERVED"),
    ]
    packed = {
        entry.name: entry.body.sha256
        for entry in pack.archive.entries
        if str(entry.uri).startswith("prompt://")
    }
    # A build beside the files gives the same bytes, so the same digests.
    built = {}
    for name in ("triage", "follow-up"):
        path = root / "prompts" / f"{name}.json"
        body = served_blueprint(path, connector="demo-agent")
        assert json.loads(body) == completed_blueprint(
            name, path, connector="demo-agent"
        )
        built[name] = hashlib.sha256(body.encode()).hexdigest()
    assert packed == built
