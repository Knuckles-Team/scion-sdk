"""One refusal registry: owners, emitters, classes and the conformance command (R025.10)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from mcp.shared.exceptions import MCPError

from scion_sdk.exceptions import RefusalError
from scion_sdk.mcp.middleware import build_middleware
from scion_sdk.refusals import load_registry, lookup
from scion_sdk.refusals.conformance import check, main

CONTRACT = (
    Path(__file__).parent.parent
    / "specs/scion-connector-control/contracts/refusal-registry.md"
)


def _tree(tmp_path: Path, row_id: str, refuses: str, name: str = "specs") -> Path:
    specs = tmp_path / name
    specs.mkdir(parents=True, exist_ok=True)
    (specs / "requirements.md").write_text(
        "| ID | Requirement | Test |\n|---|---|---|\n"
        f"| `{row_id}` | **A row.** Trigger: t. Outcome: o. Refuses: {refuses}. "
        "Caller chain: c. | `tests/x.py::t` |\n",
        encoding="utf-8",
    )
    return specs


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.10")
def test_the_registry_holds_every_seed_vector_of_the_contract() -> None:
    seeds = re.findall(
        r"^\| `([A-Z_]+)` \| ([^|]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$",
        CONTRACT.read_text("utf-8"),
        re.M,
    )
    assert len(seeds) >= 60
    for code, owner, emitters, refusal_class, _meaning in seeds:
        entry = lookup(code)
        assert entry is not None, code
        assert entry.owner == owner.strip(), code
        assert ", ".join(entry.emitters) == emitters.strip(), code
        assert entry.refusal_class == refusal_class.strip(), code
    assert lookup("PATH_ESCAPES_ROOT") is None and lookup("PATH_ESCAPE")
    assert lookup("ERR_SOMETHING") is None


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.10")
def test_every_spec_refusal_code_is_registered_with_one_owner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ok = _tree(
        tmp_path / "ok", "IDE-EDITOR-R001.1", "PATH_ESCAPE and FILE_NOT_FOUND", "a"
    )
    assert check([ok]) == []
    # a repository that emits a code it does not own passes
    assert (
        check([_tree(tmp_path / "rm", "RM-WORKSPACE-FILES-R001.1", "PATH_ESCAPE")])
        == []
    )
    # an ERR_ platform name and a row outside the prefix list are not read
    assert check([_tree(tmp_path / "err", "IDE-X-R001", "ERR_TIMEOUT")]) == []
    assert check([_tree(tmp_path / "other", "MEDULLA-X-R001", "MADE_UP_CODE")]) == []

    unregistered = _tree(tmp_path / "u", "IDE-EDITOR-R001.1", "PATH_ESCAPES_ROOT")
    (line,) = check([unregistered])
    assert "PATH_ESCAPES_ROOT" in line and "registry lacks" in line

    not_emitter = _tree(tmp_path / "e", "IDE-EDITOR-R002.1", "PATH_NOT_REVIEWED")
    (line,) = check([not_emitter])
    assert "arbora-ide is not among its emitters" in line

    assert main([str(unregistered)]) == 1
    assert "PATH_ESCAPES_ROOT" in capsys.readouterr().out
    assert main([str(ok)]) == 0
    assert main([]) == 2


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.10")
def test_a_broken_registry_fails_the_command(monkeypatch: pytest.MonkeyPatch) -> None:
    import scion_sdk.refusals.conformance as conformance

    good = load_registry()
    base = good["codes"][0]
    broken = {
        **good,
        "codes": [
            *good["codes"],
            dict(base),  # a second entry for one code
            {**base, "code": "NO_OWNER", "owner": ""},
            {**base, "code": "NO_EMITTER", "emitters": []},
            {**base, "code": "BAD_CLASS", "class": "weird"},
        ],
    }
    monkeypatch.setattr(conformance, "load_registry", lambda: broken)
    text = "\n".join(check([]))
    assert f"{base['code']} has 2 entries" in text
    assert "NO_OWNER has no owner" in text
    assert "NO_EMITTER has no emitter" in text
    assert "BAD_CLASS has class 'weird'" in text
    assert check([]) != [] and load_registry() is good
    monkeypatch.setattr(conformance, "load_registry", lambda: good)
    assert check([]) == []


def test_the_shipped_registry_is_well_formed() -> None:
    registry = load_registry()
    codes = [entry["code"] for entry in registry["codes"]]
    assert len(codes) == len(set(codes))
    assert registry["schema_version"] == 1
    assert check([Path(__file__).parent.parent / "specs"]) == []


def _server() -> FastMCP[Any]:
    mcp: FastMCP[Any] = FastMCP("refusals")

    @mcp.tool
    def registered() -> str:
        raise RefusalError("WORKSPACE_NOT_FOUND", "no such workspace")

    @mcp.tool
    def connector_code() -> str:
        raise RefusalError("BAD_BBOX", "bad box")

    @mcp.tool
    def platform_name() -> str:
        raise RefusalError("ERR_TIMEOUT", "slow")

    for middleware in build_middleware():
        mcp.add_middleware(middleware)
    return mcp


async def _data(tool: str) -> tuple[str, dict[str, Any]]:
    async with Client(_server()) as client:
        try:
            await client.call_tool(tool, {})
        except Exception as error:
            cause = error.__cause__ if isinstance(error.__cause__, MCPError) else error
            return str(error), getattr(cause, "error", cause).data
    raise AssertionError("expected a refusal")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.10")
async def test_a_registered_refusal_carries_its_class() -> None:
    message, data = await _data("registered")
    assert "WORKSPACE_NOT_FOUND: no such workspace" in message
    assert data == {"reason": "WORKSPACE_NOT_FOUND", "class": "not_found"}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R025.10")
async def test_an_unregistered_code_passes_through_unchanged() -> None:
    assert (await _data("connector_code"))[1] == {"reason": "BAD_BBOX"}
    assert (await _data("platform_name"))[1] == {"reason": "ERR_TIMEOUT"}
