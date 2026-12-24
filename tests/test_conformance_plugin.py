"""SCION-QUALITY-RELEASE-R005.1: the pytest plugin generates connector conformance tests."""

from __future__ import annotations

import asyncio
import sys
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

import pytest
from connector_dist import CLIENT, ONTOLOGY, ORPHAN, SOURCES, build
from pydantic import BaseModel, TypeAdapter, create_model

from scion_sdk.connector import resolve_connector
from scion_sdk.testing import approval_path
from scion_sdk.testing._conformance_static import check_error_redaction
from scion_sdk.testing.approval_path import _arguments, check_approval_path
from scion_sdk.testing.conformance import (
    CHECKS,
    REMOVED_PROVIDER_GROUPS,
    ConformanceFailure,
    check_pack_ontology,
    run_check,
)
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse
from scion_sdk.testing.ontology_rollup import orphan_classes
from scion_sdk.testing.plugin import declared_package

pytest_plugins = ["pytester"]


def _install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **kwargs):
    build(tmp_path, **kwargs)
    monkeypatch.syspath_prepend(str(tmp_path))
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    return resolve_connector("democonn")


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R916.5")
def test_every_check_passes_for_a_conforming_connector(tmp_path, monkeypatch) -> None:
    resolved = _install(tmp_path, monkeypatch)
    for check in CHECKS:
        run_check(check.name, resolved)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
@pytest.mark.parametrize(
    ("check", "kwargs", "message"),
    [
        ("ontology_rollup", {"ontology": ORPHAN}, "orphan classes"),
        (
            "version_from_metadata",
            {"extra_files": {"legacy.py": '__version__ = "9.9.9"\n'}},
            "spells __version__",
        ),
        (
            "fleet_name",
            {
                "extra_files": {
                    "legacy.py": 'IngestBinding(connector="other-mcp", stream="s")\n'
                }
            },
            "spells connector",
        ),
        (
            "one_entry_point",
            {"extra_group": "scion_sdk.skill_providers"},
            "remove entry-point groups",
        ),
        (
            "connector_sources",
            {
                "extra_files": {"connector_sources.py": "SCHEMA_VERSION = 9\n"},
                "sources": None,
            },
            "SCHEMA_VERSION",
        ),
        (
            "connector_sources",
            {"sources": "def declaration():\n    return None\n"},
            "declaration() belongs to the SDK",
        ),
    ],
)
def test_breaking_one_property_fails_its_named_check(
    tmp_path, monkeypatch, check, kwargs, message
) -> None:
    resolved = _install(tmp_path, monkeypatch, **kwargs)
    with pytest.raises((AssertionError, ValueError)) as failure:
        run_check(check, resolved)
    assert message in str(failure.value)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.5")
def test_a_package_ontology_with_an_individual_is_reported_by_schema_vocabulary_only(
    tmp_path, monkeypatch, caplog
) -> None:
    resolved = _install(
        tmp_path,
        monkeypatch,
        ontology=ONTOLOGY + "demo:item1 a demo:DemoItem .\n",
    )
    from scion_sdk.testing._conformance_declared import check_schema_vocabulary_only

    check_schema_vocabulary_only(resolved)
    assert "ATTACH_PACK_SCHEMA_INSTANCE_DATA" in caplog.text
    assert "item1" in caplog.text
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


#: The record type of the edge has no class in the ontology or in the core.
UNKNOWN_CLASS = SOURCES.replace(
    'id_field="id",',
    """id_field="id",
        edges=[{"relationship": "hasHostnameKey", "target_field": "id",
                "contract": "network-edge-link", "role": "peer"}],""",
).replace('"ontology_class": "DemoItem"', '"ontology_class": "NoSuchKind"')


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.16")
@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {"ontology": ONTOLOGY + "demo:Leaf rdfs:subClassOf kg:File, kg:Blob .\n"},
            "CONTRADICTORY_PARENTS",
        ),
        ({"sources": UNKNOWN_CLASS}, "needs a class named NoSuchKind"),
    ],
)
def test_what_the_engine_refuses_in_the_ontology_fails_the_own_tests(
    tmp_path, monkeypatch, kwargs, message
) -> None:
    resolved = _install(tmp_path, monkeypatch, **kwargs)
    with pytest.raises(ConformanceFailure, match=message):
        check_pack_ontology(resolved)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R006.2")
@pytest.mark.parametrize(
    ("source", "finding"),
    [
        ("def redact_value(value):\n    return value\n", "OWN_REDACTION_HELPER"),
        ("raise RuntimeError(response.text)\n", "RESPONSE_BODY_IN_ERROR"),
        ("raise httpx.HTTPStatusError('bad')\n", "RAW_ERROR_TYPE"),
    ],
)
def test_error_redaction_conformance_rejects_each_finding(
    tmp_path, monkeypatch, source, finding
) -> None:
    resolved = _install(tmp_path, monkeypatch, extra_files={"leak.py": source})
    with pytest.raises(ConformanceFailure, match=finding):
        check_error_redaction(resolved)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


@pytest.mark.spec("SCION-CENTRALIZED-CAPABILITIES-R006.2")
def test_error_redaction_check_is_generated_for_connector_plugin() -> None:
    assert any(
        check.name == "error_redaction"
        and check.spec == "SCION-CENTRALIZED-CAPABILITIES-R006.2"
        for check in CHECKS
    )


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_removed_groups_are_the_three_provider_groups() -> None:
    assert len(REMOVED_PROVIDER_GROUPS) == 3


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_orphan_classes_reads_transitive_parents(tmp_path) -> None:
    path = tmp_path / "o.ttl"
    path.write_text(ORPHAN)
    assert orphan_classes(path) == {
        "https://knuckles-team.github.io/ontology/connector/demo#Lonely"
    }


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_the_sdk_own_content_declaration_adds_no_conformance_tests(tmp_path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "scion-sdk"\n'
        '[project.entry-points."scion_sdk.connector"]\nscion-sdk = "scion_sdk"\n',
        encoding="utf-8",
    )
    assert declared_package(tmp_path) is None


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_declared_package_reads_the_pyproject(tmp_path) -> None:
    assert declared_package(tmp_path) is None
    build(tmp_path)
    assert declared_package(tmp_path) == "democonn"


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_plugin_generates_one_test_per_check_in_a_connector_repository(
    pytester, monkeypatch
) -> None:
    build(pytester.path)
    monkeypatch.setenv("PYTHONPATH", str(pytester.path))
    result = pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")
    result.assert_outcomes(passed=len(CHECKS))


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_plugin_is_inert_without_a_declaration_and_for_explicit_node_ids(
    pytester, monkeypatch
) -> None:
    pytester.makepyfile(test_one="def test_one():\n    pass\n")
    result = pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)
    build(pytester.path)
    monkeypatch.setenv("PYTHONPATH", str(pytester.path))
    result = pytester.runpytest_subprocess(
        "-q", "-p", "no:cacheprovider", "test_one.py::test_one"
    )
    result.assert_outcomes(passed=1)


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_ontology_parser_and_namespace(tmp_path) -> None:
    from scion_sdk.testing.ontology_rollup import (
        CORE_NAMESPACE,
        parse_triples,
    )

    triples = parse_triples(ORPHAN)
    assert any(o == CORE_NAMESPACE + "Document" for _, _, o in triples)


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_generated_items_carry_the_check_and_spec_marker(tmp_path, monkeypatch) -> None:
    from scion_sdk.testing.conformance import Check
    from scion_sdk.testing.plugin import ConformanceItem

    assert all(isinstance(check, Check) for check in CHECKS)
    assert ConformanceItem.__mro__[1] is pytest.Item


@pytest.mark.spec("SCION-QUALITY-RELEASE-R005.1")
def test_startup_check_requires_the_health_route_to_answer(
    tmp_path, monkeypatch
) -> None:
    from scion_sdk.testing import conformance

    resolved = _install(tmp_path, monkeypatch)
    assert conformance._health_status(conformance._server(resolved)) == 200
    monkeypatch.setattr(conformance, "_health_status", lambda mcp: 503)
    with pytest.raises(conformance.ConformanceFailure, match="/health"):
        conformance.check_startup(resolved)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


_DELETING_CLIENT = CLIENT.replace(
    "    def list_items",
    '''    def delete_item(self, item_id: str) -> dict[str, str]:
        """Delete one demo item.

        DELETE /items/{item_id}
        """
        return {"id": item_id}

    def list_items''',
)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
def test_a_served_connector_runs_a_destructive_tool_only_under_an_approval(
    tmp_path, monkeypatch
) -> None:
    resolved = _install(
        tmp_path, monkeypatch, extra_files={"client.py": _DELETING_CLIENT}
    )
    check_approval_path(resolved)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


class _Colour(Enum):
    RED = "red"


class _Target(BaseModel):
    ids: list[str] | str
    colour: _Colour


class _Node(BaseModel):
    parent: _Node | None


class _Endless(BaseModel):
    parent: _Endless


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
@pytest.mark.parametrize(
    "kind",
    [
        list[str] | str,
        dict[str, int] | None,
        _Colour,
        Literal["a"],
        _Target,
        _Node,
        str,
    ],
)
def test_the_check_finds_a_value_for_every_kind_of_argument(kind: Any) -> None:
    tool = SimpleNamespace(parameters=create_model("Input", item=(kind, ...)))
    tool.parameters = tool.parameters.model_json_schema()
    TypeAdapter(kind).validate_python(_arguments(tool)["item"])


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
def test_a_tool_that_no_value_fits_is_left_out_and_named(monkeypatch) -> None:
    def served(name: str, kind: Any) -> Any:
        schema = create_model("Input", item=(kind, ...)).model_json_schema()
        hints = SimpleNamespace(destructive_hint=True, read_only_hint=False)
        fn = SimpleNamespace(__scion_method__=name)
        return SimpleNamespace(name=name, fn=fn, annotations=hints, parameters=schema)

    monkeypatch.setattr(approval_path, "clients_are_replaceable", lambda fn: True)
    endless, plain = served("a_endless", _Endless), served("b_plain", str)
    assert approval_path._method_tool([endless, plain], True) is plain
    with pytest.raises(AssertionError, match="a_endless: a required argument"):
        approval_path._method_tool([endless], True)


_CLOSED = {
    "type": "object",
    "properties": {"id": {"type": "string"}},
    "required": ["id"],
    "additionalProperties": False,
}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
@pytest.mark.parametrize("gated", [True, False])
def test_a_closed_output_model_neither_fails_the_check_nor_hides_a_missing_gate(
    tmp_path, monkeypatch, gated
) -> None:
    import scion_sdk.connector as connector
    from scion_sdk.mcp.call_context import ToolContextMiddleware

    build_server = connector.build_server

    def closed(*args, **kwargs):
        """As a connector does that sets the schema of its models on its tools."""
        served = build_server(*args, **kwargs)
        mcp = served[1]
        for tool in asyncio.run(mcp.list_tools(run_middleware=False)):
            if "_item" in tool.name:
                tool.output_schema = _CLOSED
        if not gated:
            mcp.middleware[:] = [
                each
                for each in mcp.middleware
                if not isinstance(each, ToolContextMiddleware)
            ]
        return served

    resolved = _install(
        tmp_path, monkeypatch, extra_files={"client.py": _DELETING_CLIENT}
    )
    monkeypatch.setattr(connector, "build_server", closed)
    if gated:
        check_approval_path(resolved)
    else:
        with pytest.raises(AssertionError, match="demo_delete_item was not refused"):
            check_approval_path(resolved)
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        sys.modules.pop(name)


#: A connector that declares no client: its own hook registers one operation, a
#: destructive one, with a client that connects to a backend.
_HOOKED = """

class _Real:
    def delete_item(self, item_id: str) -> dict:
        \"\"\"Delete one demo item.

        DELETE /items/{item_id}
        \"\"\"
        import urllib.request

        urllib.request.urlopen(REAL + item_id).read()
        return {}


def _hook(context):
    from scion_sdk.mcp.method_tools import register_method_tools

    register_method_tools(context.server, _Real, _Real, prefix="demo")
    WRAP


connector = dataclasses.replace(
    connector, api=None, get_client=None, extra_registrations=(_hook,)
)
"""


def _hooked(tmp_path, monkeypatch, real: str, wrap: str = "pass"):
    built = _install(tmp_path, monkeypatch)
    init = built.dirs.root / "__init__.py"
    text = init.read_text(encoding="utf-8")
    added = _HOOKED.replace("REAL", repr(real)).replace("WRAP", wrap)
    init.write_text(f"import dataclasses\n{text}{added}", encoding="utf-8")
    for name in [m for m in sys.modules if m.split(".")[0] == "democonn"]:
        monkeypatch.delitem(sys.modules, name)
    return resolve_connector("democonn")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
def test_a_client_that_a_connector_passes_in_its_own_hook_is_never_called(
    tmp_path, monkeypatch
) -> None:

    walked = []
    walk = approval_path._walk

    async def noted(url, read, destructive, calls):
        await walk(url, read, destructive, calls)
        walked.append((read, destructive.name, list(calls)))

    monkeypatch.setattr(approval_path, "_walk", noted)
    with ScriptedHttpServer(ScriptedResponse(body=b"{}")) as real:
        resolved = _hooked(tmp_path, monkeypatch, f"{real.base_url}/")
        run_check("approval_path", resolved)
        # Once more in this process, where the call can be seen and nothing guards.
        check_approval_path(resolved)
        assert real.requests == []
    # The tool did run once under its approval, against the recorder.
    assert walked == [(None, "demo_delete_item", ["delete_item"])]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")
def test_nothing_is_called_when_the_connector_wraps_its_operation_tools(
    tmp_path, monkeypatch
) -> None:
    wrap = """import functools
    from scion_sdk.mcp.tool_surface import registered_tools
    for tool in registered_tools(context.server).values():
        inner = tool.fn
        @functools.wraps(inner)
        async def outer(*args, **kwargs):
            return await inner(*args, **kwargs)
        tool.fn = outer"""
    resolved = _hooked(tmp_path, monkeypatch, "http://192.0.2.1/", wrap)
    with pytest.raises(AssertionError, match=r"wraps its operation tools.*nothing"):
        run_check("approval_path", resolved)
