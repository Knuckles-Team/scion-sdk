"""What the source of a function proves to be data (SCION-CONNECTOR-CONTROL-R960.13)."""

from __future__ import annotations

import ast
import os
from pathlib import Path

import pytest

from scion_sdk.connector_builder._own_environment import is_own, run_again
from scion_sdk.connector_builder._plain_values import PlainValues, plain_annotation

_CODE = """
def tool(rows: list[str], options: dict[str, Any], thing, *rest, **more: str):
    text = ", ".join(rows)
    both = text if rows else thing
    alias = thing
    kept = [thing]
    text = text.strip()
    for each in rows:
        pass
    with thing as held:
        pass
"""


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.13")
@pytest.mark.parametrize("wire", [True, False])
def test_a_name_is_data_only_when_each_of_its_values_is(wire: bool) -> None:
    (node,) = ast.parse(_CODE).body
    assert isinstance(node, ast.FunctionDef)
    plain = PlainValues(
        node, (), lambda call, held: held.holds(call.func), lambda _: False, wire
    )
    for name in ("rows", "text", "each", "more"):
        assert plain.name(name), name
    for name in ("thing", "both", "alias", "kept", "held", "rest", "unknown"):
        assert not plain.name(name), name
    assert plain.name("options") is wire, "Any can hide a service"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.13")
@pytest.mark.parametrize(
    ("text", "plain", "wire"),
    [
        ("dict[str, int]", True, True),
        ("list[dict[str, Any]]", False, True),
        ("Any", False, False),
        ("Tracker", False, False),
        ("list[Tracker]", False, False),
        ("str | None", True, True),
    ],
)
def test_an_annotation_with_a_name_of_its_own_is_no_data(
    text: str, plain: bool, wire: bool
) -> None:
    said = ast.parse(text, mode="eval").body
    assert plain_annotation(said) is plain
    assert plain_annotation(said, wire=True) is wire


@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.7")
def test_the_new_process_has_nothing_of_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEMO_TOKEN", "zz9")
    assert not is_own(os.environ)
    program = tmp_path / "seen.py"
    program.write_text(
        "import os, sys\n"
        "from scion_sdk.connector_builder._own_environment import is_own\n"
        "sys.exit(7 if is_own(os.environ) else 1)\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    assert run_again("seen", []) == 7
