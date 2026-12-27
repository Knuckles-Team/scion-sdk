"""The check refuses what the server only marks (SCION-CONNECTOR-CONTROL-R960.6)."""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from scion_sdk.connector_builder import cli, readme_tools
from scion_sdk.mcp.plain_types import PlainTable


# spec: SCION-CONNECTOR-CONTROL-R960.6
@pytest.mark.parametrize(
    ("reason", "status"),
    [
        ("EFFECT_VERB_CONTRADICTED", 1),
        ("EFFECT_DECLARED_BELOW_VERB", 1),
        ("TOOL_APPROVAL_FLAG_MISSING", 1),
        ("EFFECT_NOT_STATED", 0),
        (None, 0),
    ],
)
def test_the_check_refuses_two_statements_that_differ(
    reason: str | None,
    status: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def nothing(*_: Any) -> list[Any]:
        return []

    monkeypatch.setattr(cli.check_connector_contract, "check_project", nothing)
    monkeypatch.setattr(cli.check_connector_contract, "check_sdk_rules", nothing)
    monkeypatch.setattr(cli.scaffold_brief, "check_lock", nothing)
    monkeypatch.setattr(cli.readme_check, "check_readme", nothing)
    monkeypatch.setattr(cli, "check_commands", nothing)
    # The methods themselves are judged in test_verb_statements.py.
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    monkeypatch.setattr(cli.verb_statements, "judged_operations", lambda *_, **__: [])
    monkeypatch.setattr(cli.verb_tables, "reviewed_reads", lambda _: {})
    # The proof of an ingest tool is judged in test_ingest_proof.py.
    monkeypatch.setattr(cli, "_unproven_ingests", lambda *_: {})
    monkeypatch.syspath_prepend(str(tmp_path))
    tool = SimpleNamespace(
        name="demo_look", annotations=None, meta={"effect_unresolved_reason": reason}
    )
    monkeypatch.setattr(cli, "served_tools", lambda _: [tool])
    # The identifiers of a real server are judged in test_plain_types_served.py.
    monkeypatch.setattr(readme_tools, "stated_identifiers", lambda _: PlainTable())
    args = argparse.Namespace(repo=tmp_path, package="demo", catalog=None)
    assert cli._check(args) == status
    assert (f"{reason}: demo_look" in capsys.readouterr().out) == bool(status)
