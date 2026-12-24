"""A declared connector cannot build a server that serves none of its content."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from scion_sdk.connector_builder import check_connector_contract
from scion_sdk.mcp.content import ConnectorContent
from scion_sdk.mcp.server import create_mcp_server

_SERVER = """\
from scion_sdk.mcp.server import create_mcp_server


def build(content=None):
    return create_mcp_server("demo", version="1.0.0", command_args=[]{extra})
"""


def _connector(root: Path, name: str, extra: str) -> Path:
    package = root / name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "server.py").write_text(_SERVER.format(extra=extra), encoding="utf-8")
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "1.0.0"\n'
        f'[project.entry-points."scion_sdk.connector"]\n"demo-mcp" = "{name}"\n',
        encoding="utf-8",
    )
    return package


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R019.1")
def test_a_server_of_a_connector_without_content_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = _connector(tmp_path, "bare_content_mcp", "")
    monkeypatch.syspath_prepend(str(tmp_path))
    server = importlib.import_module("bare_content_mcp.server")

    with pytest.raises(ValueError, match="CONNECTOR_CONTENT_MISSING"):
        server.build()
    found = check_connector_contract._content_violations(package)
    assert len(found) == 1 and "CONNECTOR_CONTENT_MISSING" in found[0]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R019.1")
def test_a_package_beside_the_connector_declares_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _connector(tmp_path, "neighbour_content_mcp", "")
    beside = tmp_path / "neighbour_tests"
    beside.mkdir()
    (beside / "__init__.py").write_text(_SERVER.format(extra=""), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert importlib.import_module("neighbour_tests").build()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R019.1")
def test_a_server_with_content_and_a_caller_that_is_no_connector_are_served(
    tmp_path: Path,
) -> None:
    package = _connector(tmp_path, "full_content_mcp", ", content=content")
    content = ConnectorContent("demo-mcp", package, "1.0.0")
    assert check_connector_contract._content_violations(package) == []
    for given in (content, None):
        _, server, _ = create_mcp_server(
            "demo", version="1.0.0", command_args=[], content=given
        )
        assert server is not None
