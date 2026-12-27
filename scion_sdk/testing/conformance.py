"""Connector conformance checks, derived from the declared connector.

Each check takes the :class:`~scion_sdk.connector.ResolvedConnector`
and raises ``ConformanceFailure`` (an ``AssertionError``) on a violation. They run only in
the process that :mod:`scion_sdk.testing.conformance_run` starts. The pytest plugin
(:mod:`scion_sdk.testing.plugin`) runs them for any repository whose
``pyproject.toml`` declares an ``scion_sdk.connector`` entry point, so
a connector repository copies no conformance test (SCION-QUALITY-RELEASE-R005.1).
"""

from __future__ import annotations

import ast
import asyncio
import importlib
import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from scion_sdk.connector import ResolvedConnector, build_server
from scion_sdk.testing._conformance_declared import (
    _check_config_mounts,
    _check_one_entry_point,
    _check_ontology_rollup,
    check_schema_vocabulary_only,
)
from scion_sdk.testing._conformance_static import (
    REMOVED_PROVIDER_GROUPS,
    ConformanceFailure,
    _check_fleet_name,
    _check_version_from_metadata,
    _require,
    check_error_redaction,
    check_repository_hydration,
    trees,
)
from scion_sdk.testing.approval_path import check_approval_path

__all__ = [
    "CHECKS",
    "REMOVED_PROVIDER_GROUPS",
    "Check",
    "ConformanceFailure",
    "run_check",
]

_ROW = "SCION-QUALITY-RELEASE-R005.1"


@dataclass(frozen=True)
class Check:
    """One generated conformance test."""

    name: str
    spec: str
    run: Callable[[ResolvedConnector], None]


def _server(resolved: ResolvedConnector, *args: str) -> Any:
    return build_server(resolved.package, command_args=list(args))[1]


def _listings(resolved: ResolvedConnector) -> tuple[set[str], dict[str, str]]:
    from fastmcp import Client

    async def read() -> tuple[set[str], dict[str, str]]:
        async with Client(_server(resolved)) as client:
            resources = {str(r.uri) for r in await client.list_resources()}
            prompts = {
                p.name: (p.description or "") for p in await client.list_prompts()
            }
            return resources, prompts

    return asyncio.run(read())


def _health_status(mcp: Any) -> int:
    """GET ``/health`` through the server's own ASGI app."""
    from starlette.testclient import TestClient

    with TestClient(mcp.http_app()) as client:
        return client.get("/health").status_code


def check_startup(resolved: ResolvedConnector) -> None:
    """The connector builds over each transport, reports its version and answers health."""
    try:
        _server(resolved, "--help")
    except SystemExit as exit_:
        _require(exit_.code in (0, None), "--help exited non-zero")
    else:  # pragma: no cover - --help always exits
        raise ConformanceFailure("--help did not exit")
    mcp = _server(resolved, "--transport", "stdio")
    _require(
        str(getattr(mcp, "version", resolved.version)) == resolved.version,
        "server version differs from metadata",
    )
    _require(mcp.name == resolved.name, "server name differs from the fleet name")
    _require(_health_status(mcp) == 200, "/health did not answer 200")
    if (resolved.dirs.root / "__main__.py").is_file():
        spec = importlib.util.find_spec(f"{resolved.package}.__main__")
        _require(spec is not None, "module has no spec")


def check_content_surfaces(resolved: ResolvedConnector) -> None:
    """The server lists its packaged skills, ontology and shapes by default."""
    resources, _ = _listings(resolved)
    dirs = resolved.dirs
    if list(dirs.skills.glob("*/SKILL.md")):
        _require(any(u.startswith("skill://") for u in resources), "skills not served")
    for path in dirs.ontology.glob("*.ttl"):
        _require(f"ontology://{resolved.name}/{path.name}" in resources, path.name)
    for path in (dirs.ontology / "shapes").glob("*.ttl"):
        _require(f"shapes://{resolved.name}/{path.name}" in resources, path.name)


def check_prompts_served(resolved: ResolvedConnector) -> None:
    """Every packaged prompt is a native MCP prompt."""
    _, prompts = _listings(resolved)
    for path in resolved.dirs.prompts.glob("*.json"):
        if not path.name.startswith("_"):
            _require(path.stem in prompts, f"prompt {path.stem} not served")


def check_seed_served(resolved: ResolvedConnector) -> None:
    """The seed builds with everything registered, and contracts are in it."""
    from fastmcp import Client

    from scion_sdk.mcp.content import seed_failure

    mcp = _server(resolved)

    async def read() -> set[str]:
        async with Client(mcp) as client:
            return {str(r.uri) for r in await client.list_resources()}

    served = asyncio.run(read())
    _require(seed_failure(mcp) is None, str(seed_failure(mcp)))
    if (resolved.dirs.content / "connector_contracts.py").is_file():
        catalog = f"seed://{resolved.name}/catalog"
        _require(
            any(uri.startswith(catalog) for uri in served),
            "contracts are declared and no seed catalog is served",
        )


def check_pack_ontology(resolved: ResolvedConnector) -> None:
    """The engine takes the ontology that the package ships and the SDK derives."""
    from scion_sdk.mcp.content import ConnectorContent
    from scion_sdk.mcp.derived_ontology import derived_ontologies
    from scion_sdk.ontology.served_ontology import ontology_faults, read_ontology_files

    root = resolved.dirs.ontology.parent
    faults = ontology_faults(read_ontology_files(resolved.dirs.ontology))
    content = ConnectorContent(resolved.name, root, resolved.version)
    try:
        derived_ontologies(_server(resolved), content)
    except ValueError as conflict:
        faults.append(f"{type(conflict).__name__}: {conflict}")
    _require(not faults, "the engine refuses the ontology: " + "; ".join(faults))


def check_connector_sources(resolved: ResolvedConnector) -> None:
    """Declared sources load as typed data and name tools the server registers."""
    if importlib.util.find_spec(f"{resolved.package}.connector_sources") is None:
        return
    from scion_sdk.ingest.live_declaration import (
        build_declaration,
        load_declaration,
        load_sources_module,
    )
    from scion_sdk.mcp.tool_surface import registered_tools

    declaration = load_declaration(resolved.package)
    _require(
        declaration.connector == resolved.name, "declaration names another connector"
    )
    mcp = _server(resolved)
    build_declaration(
        resolved.name,
        registered_tools(mcp).values(),
        declared=load_sources_module(resolved.dirs.root),
    )
    for item in trees(resolved):
        names = {n.name for n in ast.walk(item[1]) if isinstance(n, ast.FunctionDef)}
        if item[0].name == "connector_sources.py":
            _require("declaration" not in names, "declaration() belongs to the SDK")


def check_surface_complete(resolved: ResolvedConnector) -> None:
    """The served surface and its contracts, links and locations are complete."""
    from scion_sdk.testing.surface_check import surface_check

    findings = surface_check(resolved.package)
    _require(not findings, "surface incomplete: " + "; ".join(findings))


def check_agent_coverage(resolved: ResolvedConnector) -> None:
    """Every tool, skill and resource belongs to an agent, and every name exists."""
    from scion_sdk.testing.agent_coverage import coverage_faults
    from scion_sdk.testing.release_pack import whole_pack_here

    found = coverage_faults(asyncio.run(whole_pack_here(resolved.package)))
    _require(not found, f"agent coverage:\n{found}")


def check_dispatch_reach(resolved: ResolvedConnector) -> None:
    """Every call a served tool makes reaches a method that exists and takes its arguments."""
    from scion_sdk.testing.dispatch_reach import dead_calls

    findings = dead_calls(resolved).findings
    _require(not findings, "dead tool calls: " + "; ".join(map(str, findings)))


def check_self_approval(resolved: ResolvedConnector) -> None:
    """No tool lets its caller answer the question that belongs to a person."""
    from scion_sdk.mcp.self_approval import self_approvals

    mcp = _server(resolved, "--transport", "stdio")
    found = self_approvals(asyncio.run(mcp.list_tools(run_middleware=False)))
    _require(
        not found,
        "an argument of the call is never an approval; remove it: " + ", ".join(found),
    )


def check_money_declared(resolved: ResolvedConnector) -> None:
    """No tool that pays leaves out that it moves money."""
    from scion_sdk.testing.money_tools import undeclared_payments

    mcp = _server(resolved, "--transport", "stdio")
    found = undeclared_payments(asyncio.run(mcp.list_tools(run_middleware=False)))
    _require(
        not found,
        "a standing approval would cover a payment; state the consequences: "
        + ", ".join(found),
    )


def check_log_tools(resolved: ResolvedConnector) -> None:
    """Every tool that returns the log of a program says so."""
    from scion_sdk.mcp.declared_effects import _declared_table
    from scion_sdk.testing.log_tools import unmarked_logs

    mcp = _server(resolved, "--transport", "stdio")
    found = unmarked_logs(
        asyncio.run(mcp.list_tools(run_middleware=False)),
        _declared_table(resolved.package, "SENSITIVE"),
    )
    _require(
        not found,
        "a log can hold a secret; state it in SENSITIVE: " + ", ".join(found),
    )


def check_secret_answers(resolved: ResolvedConnector) -> None:
    """No tool that runs without a question shows the field of a secret."""
    from scion_sdk.mcp.secret_redaction import plain_table_of
    from scion_sdk.testing.secret_answers import (
        published_answers,
        secret_answers,
        stated_requests,
    )

    mcp = _server(resolved, "--transport", "stdio")
    tools = asyncio.run(mcp.list_tools(run_middleware=False))
    plain = plain_table_of(mcp)
    found = secret_answers(
        tools,
        stated_requests(tools),
        published_answers(resolved.dirs.root),
        plain.places,
    )
    _require(not plain.faults, "a stated type is wrong: " + ", ".join(plain.faults))
    _require(
        not found,
        "let the tool ask, or return named fields: " + ", ".join(found),
    )


def check_write_consequences(resolved: ResolvedConnector) -> None:
    """Each plain write states that it has none of the known consequences."""
    from scion_sdk.testing.money_tools import writes_without_consequences

    mcp = _server(resolved, "--transport", "stdio")
    found = writes_without_consequences(
        asyncio.run(mcp.list_tools(run_middleware=False))
    )
    _require(
        not found,
        "give each its list in CONSEQUENCES, empty when none applies: "
        + ", ".join(found),
    )


def check_open_waits(resolved: ResolvedConnector) -> None:
    """No tool waits for as long as its caller likes."""
    from scion_sdk.testing.open_waits import open_waits

    mcp = _server(resolved, "--transport", "stdio")
    found = open_waits(asyncio.run(mcp.list_tools(run_middleware=False)))
    _require(not found, "give each wait a maximum: " + ", ".join(found))


def check_passing_writes(resolved: ResolvedConnector) -> None:
    """No tool writes to the graph beside the job that it states."""
    from scion_sdk.testing.passing_writes import passing_writes

    found = passing_writes(resolved)
    _require(
        not found,
        "return the result, and store it with an ingest tool of its own: "
        + ", ".join(found),
    )


def check_returned_errors(resolved: ResolvedConnector) -> None:
    """No tool returns an error as if the call had succeeded."""
    from scion_sdk.testing.returned_errors import returned_errors

    found = returned_errors(resolved)
    _require(
        not found,
        "a tool returns only an error, and its caller reads success; raise it: "
        + ", ".join(found),
    )


def check_kg_ingest(resolved: ResolvedConnector) -> None:
    """The ingest module imports and binds under the fleet name."""
    if importlib.util.find_spec(f"{resolved.package}.kg_ingest") is None:
        return
    from scion_sdk.ingest import IngestBinding

    module = importlib.import_module(f"{resolved.package}.kg_ingest")
    for value in vars(module).values():
        if isinstance(value, IngestBinding):
            _require(value.connector == resolved.name, value.connector)


def check_record_mappings(resolved: ResolvedConnector) -> None:
    """The engine takes every record type that the source of the connector sends."""
    from scion_sdk.testing.record_mappings import record_faults

    faults = record_faults(resolved.package, resolved.dirs.root)
    _require(not faults, "the engine refuses these records: " + "; ".join(faults))


CHECKS: tuple[Check, ...] = (
    Check("fleet_name", _ROW, _check_fleet_name),
    Check("version_from_metadata", _ROW, _check_version_from_metadata),
    Check("startup", _ROW, check_startup),
    Check("content_surfaces", _ROW, check_content_surfaces),
    Check("prompts_served", _ROW, check_prompts_served),
    Check("connector_sources", _ROW, check_connector_sources),
    Check("seed_served", "SCION-CONNECTOR-CONTROL-R999.11", check_seed_served),
    Check("ontology_rollup", _ROW, _check_ontology_rollup),
    Check(
        "schema_vocabulary_only",
        "SCION-CONNECTOR-CONTROL-R999.5",
        check_schema_vocabulary_only,
    ),
    Check("pack_ontology", "SCION-CONNECTOR-CONTROL-R999.16", check_pack_ontology),
    Check("kg_ingest", _ROW, check_kg_ingest),
    Check("record_mappings", "SCION-SOURCE-INGEST-R926.27", check_record_mappings),
    Check("one_entry_point", _ROW, _check_one_entry_point),
    Check("config_mounts", "SCION-CONNECTOR-CONTROL-R019.3", _check_config_mounts),
    Check(
        "error_redaction",
        "SCION-CENTRALIZED-CAPABILITIES-R006.2",
        check_error_redaction,
    ),
    Check("surface_complete", "SCION-CONNECTOR-CONTROL-R916.5", check_surface_complete),
    Check("agent_coverage", "SCION-CONNECTOR-CONTROL-R961.2", check_agent_coverage),
    Check("approval_path", "SCION-CONNECTOR-CONTROL-R980", check_approval_path),
    Check("dispatch_reach", "SCION-CONNECTOR-CONTROL-R916.10", check_dispatch_reach),
    Check("self_approval", "SCION-CONNECTOR-CONTROL-R994", check_self_approval),
    Check("money_declared", "SCION-CONNECTOR-CONTROL-R994.1", check_money_declared),
    Check(
        "write_consequences",
        "SCION-CONNECTOR-CONTROL-R960.27",
        check_write_consequences,
    ),
    Check("returned_errors", "SCION-CONNECTOR-CONTROL-R967.1", check_returned_errors),
    Check("open_waits", "SCION-CONNECTOR-CONTROL-R984.2", check_open_waits),
    Check("secret_answers", "SCION-CONNECTOR-CONTROL-R960.26", check_secret_answers),
    Check("log_tools", "SCION-CONNECTOR-CONTROL-R995.4", check_log_tools),
    Check("passing_writes", "SCION-CONNECTOR-CONTROL-R978.1", check_passing_writes),
    Check(
        "repository_hydration",
        "SCION-REPOSITORY-TRANSPORT-R002",
        check_repository_hydration,
    ),
)


def run_check(name: str, resolved: ResolvedConnector) -> None:
    """Run the named check in a process of its own, where nothing real is in reach."""
    from scion_sdk.testing import conformance_run

    conformance_run.run_check(name, resolved.package)
