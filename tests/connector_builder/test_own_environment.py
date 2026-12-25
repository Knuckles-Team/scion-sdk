"""The process of the move command holds nothing of its caller (SCION-CONNECTOR-BUILDER-R062.7)."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import scion_sdk
from scion_sdk.connector_builder import _own_environment, cli
from scion_sdk.connector_builder._own_environment import is_own, run_again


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
    # The module is found by the search path of the SDK, never by the folder it starts in.
    root = Path(scion_sdk.__file__).parent.parent
    monkeypatch.setattr(_own_environment, "_search_path", lambda: f"{tmp_path}:{root}")
    assert run_again("seen", []) == 7


@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R062.7")
@pytest.mark.parametrize("name", ["json", "tomllib", "wave"])
def test_no_file_of_the_repository_takes_the_place_of_a_module(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = tmp_path / "ran"
    (tmp_path / f"{name}.py").write_text(
        f"open({str(ran)!r}, 'w').close()\nloads = load = None\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    run_again("scion_sdk.connector_builder.cli", ["move", str(tmp_path)])
    assert not ran.exists()
    monkeypatch.setattr(sys, "path", list(sys.path))
    cli._importable(tmp_path)
    found = importlib.util.find_spec(name)
    assert found is not None and str(tmp_path) not in str(found.origin)
    (tmp_path / "ownpart.py").touch()
    assert importlib.util.find_spec("ownpart") is not None
