"""What a connector does not load before its first answer."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_BUILD = """
import sys
from pathlib import Path

from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.mcp.server import create_mcp_server

content = ConnectorContent("demo", Path(sys.argv[1]), "1.0.0")
create_mcp_server("demo", version="1.0.0", command_args=[], content=content)
print(sorted(set(sys.modules) & {
    "medulla", "fastmcp.server.auth.oauth_proxy", "fastmcp.server.auth.oidc_proxy"
}))
"""


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R990")
def test_a_start_loads_no_engine_client_and_no_oauth_proxy(tmp_path: Path) -> None:
    package = tmp_path / "demo_mcp"
    (package / "ontology").mkdir(parents=True)
    (package / "ontology" / "demo.ttl").write_text(
        "<urn:demo:Item> a <http://www.w3.org/2002/07/owl#Class> .\n", encoding="utf-8"
    )
    done = subprocess.run(
        [sys.executable, "-c", _BUILD, str(package)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert done.stdout.strip().splitlines()[-1] == "[]"
