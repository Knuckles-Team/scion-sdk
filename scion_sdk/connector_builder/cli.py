"""The `scion-connector` command: generate, regenerate, check and draft a connector (SCION-CONNECTOR-BUILDER-R040).

    scion-connector new brief.yml                        generate the whole connector repository
    scion-connector brief --openapi <file>               draft the brief from an OpenAPI 3 document
    scion-connector regenerate [repo]                    render the committed brief into the checkout
    scion-connector move [repo]                          move the checkout to this SDK, list what a person decides
    scion-connector check [repo]                         the contract, drift and lock validations
    scion-connector verbs [repo] [--write]               state the HTTP method of each operation that states none
    scion-connector name <creative-name>-connector       is the fleet name free
    scion-connector scaffold <fleet> [recipe flags]      the recipe modes (wrap an MCP server, an API listing, geospatial)
    scion-connector complete <repo>                      add what an existing connector lacks
    scion-connector tool <name> [arguments]              a maintenance tool: readiness, readiness-tck, openapi-parity,
                                                         tool-parity, source-drift, codemod, publish, openapi, proposed-surfaces, skill-budget

One run without installing anything: `uvx --from "scion-sdk[builder]" scion-connector new brief.yml`.
Every refusal prints `refused: <CODE>: <detail>` and exits 2; a failed check exits 1.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import sysconfig
import tomllib
from collections.abc import Callable, Iterable
from pathlib import Path

from . import (
    _own_environment,
    agent_readiness,
    agent_readiness_tck,
    brief_draft,
    check_connector_contract,
    check_openapi_parity,
    check_tool_parity,
    check_workspace_source_drift,
    connector_codemod,
    connector_move,
    github_publish,
    openapi_converter,
    proposed_surfaces,
    readme_check,
    scaffold_brief,
    scaffold_connector,
    scaffold_regenerate,
    skill_budget_codemod,
    verb_statements,
    verb_tables,
)
from .api_surface import SurfaceError
from .guard_removal import MoveUnsafe
from .readme_tools import served_tools
from .scaffold_catalog import CatalogError
from .scaffold_overlap import OverlapError
from .tool_requests import declared_sign_in

_REFUSALS = (SurfaceError, CatalogError, OverlapError)


def _package_of(repo: Path) -> str:
    """The package of the connector at `repo`, read from its `scion_sdk.connector` entry point."""
    try:
        project = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))[
            "project"
        ]
        target = next(iter(project["entry-points"]["scion_sdk.connector"].values()))
    except (OSError, KeyError, StopIteration, tomllib.TOMLDecodeError):
        raise SurfaceError(
            "CHECK_NO_CONNECTOR",
            f"{repo}: no scion_sdk.connector entry point in pyproject.toml",
        ) from None
    return str(target).split(":", 1)[0]


def _new(args: argparse.Namespace) -> int:
    argv = ["--brief", str(args.brief), "--output-dir", str(args.output_dir)]
    if args.workspace:
        argv += ["--workspace", str(args.workspace)]
    if args.catalog:
        argv += ["--catalog", str(args.catalog)]
    return scaffold_connector.main(argv)


def _regenerate(args: argparse.Namespace) -> int:
    argv = ["--regenerate", str(args.repo)]
    if args.brief:
        argv += ["--brief", str(args.brief)]
    if args.catalog:
        argv += ["--catalog", str(args.catalog)]
    return scaffold_connector.main(argv)


_EFFECT_GATE = (
    "import sys; from pipelines_hooks.connector import effects; "
    "sys.exit(effects.main([]))"
)
_GATE_MISSING = (
    "pipelines-hooks is not installed, so the effect gate did not run: uv pip install "
    '"pipelines-hooks @ git+https://github.com/Knuckles-Team/pipelines@main"'
)


def check_commands(repo: Path, python: Path) -> list[tuple[str, str]]:
    """Run the repository's tests and the fleet effect gate (SCION-CONNECTOR-BUILDER-R054).

    ``python`` is the interpreter that holds the connector. Returns the name and
    the output of each that did not pass; a gate that cannot run did not pass.
    """
    runs = {
        "tests": [str(python), "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        "effects": [sys.executable, "-c", _EFFECT_GATE],
    }
    failed: list[tuple[str, str]] = []
    for name, command in runs.items():
        if name == "effects" and importlib.util.find_spec("pipelines_hooks") is None:
            failed.append((name, _GATE_MISSING))
            continue
        done = scaffold_brief.run_fixed(
            command,
            cwd=repo,
            timeout=1800,
            env={**os.environ, "PIPELINES_CONNECTOR_PYTHON": str(python)},
        )
        if done.returncode != 0:
            failed.append((name, (done.stdout + done.stderr)[-4000:]))
    return failed


def _connector_python(repo: Path) -> Path:
    """The interpreter of the repository's own environment, else this one."""
    own = repo / ".venv" / "bin" / "python"
    return own if own.is_file() else Path(sys.executable)


def _check(args: argparse.Namespace) -> int:
    """Validate a connector repository with every validator the builder has.

    The SDK connector contract (dependencies, sources, identity, delivery files,
    version and hooks), the regeneration drift when the repository commits its
    brief, a current lock, the README, the repository's tests and the fleet
    effect gate. Generated and hand-written repositories are held to the same
    contract.
    """
    repo: Path = args.repo
    package = args.package or _package_of(repo)
    violations = [
        *check_connector_contract.check_project(repo, package),
        *check_connector_contract.check_sdk_rules(repo, package),
    ]
    print(f"contract: {'passed' if not violations else 'FAILED'}")
    for violation in violations:
        print(f"  {violation}")
    if (repo / scaffold_brief.BRIEF_PATH).is_file():
        scaffold_regenerate.check_regenerate(repo, args.catalog)
        print("regeneration: the committed brief renders the tree unchanged")
    else:
        print(
            f"regeneration: skipped, {scaffold_brief.BRIEF_PATH} is absent (a hand-written connector)"
        )
    scaffold_brief.check_lock(repo)
    print("lock: uv.lock is present and current")
    if violations:
        print("readme: not checked, the contract failed and the package may not load")
        return 1
    _importable(repo)
    readme_check.check_readme(repo, package)
    print("readme: it is the one the declared profile and the served tools render")
    failed = check_commands(repo.resolve(), _connector_python(repo.resolve()))
    # Needs the mcp extra; the command line itself loads without it.
    from scion_sdk.mcp.method_tools import APPROVAL_FLAG_MISSING, misstated_tools
    from scion_sdk.mcp.plain_writes import WRITE_DOUBTED, WRITE_NEEDS_REASON

    # The server starts with such a tool and asks before each call; a release does not.
    misstated = misstated_tools(served_tools(package))
    print(f"stated effects: {'passed' if not misstated else 'FAILED'}")
    for tool, code in misstated.items():
        cure = (
            "state its HTTP method, or owner_approval_required when it merges"
            if code == APPROVAL_FLAG_MISSING
            else "a person says in PLAIN_WRITES why nothing is lost, or it states no write"
            if code == WRITE_NEEDS_REASON
            else "name what a person has weighed in 'considered', or state no write"
            if code == WRITE_DOUBTED
            else "it states two different effects; keep the right one"
        )
        print(f"  {code}: {tool}: {cure}")
    _tell_who_asks(package)
    print("\n".join(_link_lines(package)))
    judged = verb_statements.judged_operations(package, sign_in=declared_sign_in(repo))
    unreviewed = _unreviewed(package, judged)
    print(f"reviewed reads: {'passed' if not unreviewed else 'FAILED'}")
    for each, code in unreviewed:
        said = each.reason or f"described as: {each.described}"
        if code == "SECRET_READ":
            print(f"  {code}: {each.tool}: its answer is a secret; it has to ask")
            continue
        print(
            f"  {code}: {each.tool}: {said} ({each.file}:{each.line}); "
            f'when it only reads: {verb_tables.REVIEWS} (why, "{each.digest}")'
        )
    shown = _tell_secrets(repo, package, judged)
    unproven = _unproven_ingests(package, judged)
    print(f"ingest tools: {'passed' if not unproven else 'FAILED'}")
    for tool, doubt in unproven.items():
        print(f"  INGEST_NOT_PROVEN: {tool}: {doubt}; state it as destructive")
    wrong = verb_statements.contradictions(judged)
    print(f"stated methods: {'passed' if not wrong else 'FAILED'}")
    for each in wrong:
        print(
            f"  EFFECT_VERB_CONTRADICTED: {each.tool}: states {each.stated}, "
            f"sends {each.verb} ({each.file}:{each.line})"
        )
    for name in ("tests", "effects"):
        output = dict(failed).get(name)
        print(f"{name}: passed" if output is None else f"{name}: FAILED\n{output}")
    return 1 if failed or misstated or unreviewed or shown or unproven or wrong else 0


def _tell_who_asks(package: str) -> None:
    """How many tools ask for each reason, and the name of each that nobody stated."""
    from scion_sdk.testing.asking_tools import asking_tools, tool_classes

    tools = served_tools(package)
    counted = tool_classes(tools)
    print("tools: " + ", ".join(f"{name} {count}" for name, count in counted.items()))
    for reason, names in asking_tools(tools).items():
        print(f"asks, {reason}: {len(names)}")
        if reason == "unstated":
            for name in names:
                print(f"  {name}")


def _tell_secrets(
    repo: Path, package: str, judged: Iterable[verb_statements.Judgement]
) -> list[str]:
    """Each secret that a tool shows without asking, and how many answers are unknown."""
    from scion_sdk.mcp.plain_fields import declared_plain_fields
    from scion_sdk.mcp.plain_types import declared_plain_types
    from scion_sdk.testing import secret_answers

    from .readme_tools import stated_identifiers

    known = (
        served_tools(package),
        {each.tool: each.requests for each in judged},
        secret_answers.published_answers(repo / package),
    )
    plain, types = stated_identifiers(package), declared_plain_types(package)
    by_hand = declared_plain_fields(package)
    print(f"plain fields stated by hand: {sum(map(len, by_hand.values()))}")
    for tool, fields in sorted(by_hand.items()):
        for field, reason in sorted(fields.items()):
            print(f"plain field: {tool}: {field}: {reason}")
    for name, reason in sorted(types.items()):
        print(f"plain type: {name}: {reason}")
    for tool, places in sorted(plain.places.items()):
        for path, name in places.paths():
            print(f"  {tool}: {path}: {name}")
    shown = [*plain.faults, *secret_answers.secret_answers(*known, plain.places)]
    print(f"secret answers: {'passed' if not shown else 'FAILED'}")
    for each in shown:
        advice = (
            "" if each in plain.faults else ": let the tool ask, or return named fields"
        )
        print(f"  {each}{advice}")
    unknown = secret_answers.unknown_answers(*known)
    print(f"answers with unknown fields: {len(unknown)}")
    for tool, record in secret_answers.open_answers(*known).items():
        if record != "system":
            print(f"  OPEN_ANSWER: {tool}: the system holds a secret in {record}")
    return shown


def _link_lines(package: str) -> list[str]:
    """Each link that the records can take, and why the connector declares none."""
    from scion_sdk.ingest.live_declaration import DeclarationError, load_declaration
    from scion_sdk.links.proposals import link_proposals, no_link_reason

    try:
        declared = load_declaration(package)
    except DeclarationError as exc:
        return [f"links: not read: {exc}"]
    reason = no_link_reason(declared)
    lines = [f"links: none declared: {reason}" if reason else "links: declared"]
    for each in link_proposals(declared):
        place = f"{each.source_id}: {each.record_type}"
        place += f".{each.field}" if each.field else ""
        what = (
            json.dumps(each.edge())
            if each.code == "LINK_PROPOSED"
            else " ".join(filter(None, (each.key, each.contract)))
        )
        lines.append(f"  {each.code}: {place}: {what}")
    return lines


def _links(args: argparse.Namespace) -> int:
    repo: Path = args.repo
    package = args.package or _package_of(repo)
    _importable(repo)
    print("\n".join(_link_lines(package)))
    return 0


def _importable(repo: Path) -> None:
    """Make the repository's package importable, after the modules of Python itself."""
    own = {sysconfig.get_path(name) for name in ("stdlib", "platstdlib")}
    first = [
        each
        for each in sys.path
        if each in own or Path(each).name == "lib-dynload" or each.endswith(".zip")
    ]
    sys.path[:] = [*first, str(repo), *(p for p in sys.path if p not in first)]


def _readme(args: argparse.Namespace) -> int:
    repo: Path = args.repo
    package = args.package or _package_of(repo)
    _importable(repo)
    text = readme_check.rendered_readme(repo, package)
    path = repo / "README.md"
    if args.write:
        path.write_text(text, encoding="utf-8")
        print(f"readme: wrote {path}")
    else:
        sys.stdout.write(text)
    return 0


def _unreviewed(
    package: str, judged: list[verb_statements.Judgement]
) -> list[tuple[verb_statements.Judgement, str]]:
    """The tools served as a read that the rule does not call one and no review covers."""
    reads = [
        tool.name
        for tool in served_tools(package)
        if getattr(tool.annotations, "read_only_hint", None) is True
    ]
    reviews = verb_tables.reviewed_reads(package)
    return verb_statements.unreviewed_reads(judged, reads, reviews)


def _unproven_ingests(
    package: str, judged: list[verb_statements.Judgement]
) -> dict[str, str]:
    """The tools that ingest without a question and may do more, with the first doubt."""
    # Needs the mcp extra; the command line itself loads without it.
    from .ingest_proof import ingest_proofs

    asks = {
        tool.name
        for tool in served_tools(package)
        if getattr(tool.annotations, "destructive_hint", None) is True
    }
    return {
        name: proof.doubts[0]
        for name, proof in ingest_proofs(package, judged).items()
        if proof.doubts and name not in asks
    }


def _verbs(args: argparse.Namespace) -> int:
    repo: Path = args.repo
    package = args.package or _package_of(repo)
    _importable(repo)
    found = verb_statements.judged_operations(package, sign_in=declared_sign_in(repo))
    if args.write:
        written = verb_statements.write_statements(repo, found)
        print(f"verbs: stated {len(written)} operation(s)")
    for each in found:
        if each.stated is None or args.all:
            where = " ".join(each.addresses) or "-"
            print(
                f"{each.effect:8} {each.verb or '-':7} {each.tool} {where} {each.reason}"
            )
    wrong = verb_statements.contradictions(found)
    for each in wrong:
        print(
            f"EFFECT_VERB_CONTRADICTED: {each.tool}: states {each.stated}, "
            f"sends {each.verb} ({each.file}:{each.line})"
        )
    return 1 if wrong else 0


def _render(repo: Path, package: str, catalog: Path | None) -> list[str]:
    """Render again what the connector is the source of; the names of what changed."""
    from scion_sdk.ingest.live_declaration import load_connector_declaration

    if (repo / scaffold_brief.BRIEF_PATH).is_file():
        scaffold_regenerate.regenerate(None, repo, catalog)
        return ["rendered from the brief"]
    declaration = load_connector_declaration(repo / package)
    if declaration is None or declaration.profile is None:
        return []
    text = readme_check.rendered_readme(repo, package)
    path = repo / "README.md"
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return []
    path.write_text(text, encoding="utf-8")
    return ["README.md: rendered from the profile"]


def _move(args: argparse.Namespace) -> int:
    repo: Path = args.repo.resolve()
    if not _own_environment.is_own(os.environ):
        given = [str(repo)]
        for name in ("package", "catalog", "json", "tested"):
            value = getattr(args, name)
            if value is not None:
                path = value.resolve() if isinstance(value, Path) else value
                given += [f"--{name}", str(path)]
        return _own_environment.run_again(
            "scion_sdk.connector_builder.cli", ["move", *given]
        )
    package = args.package or _package_of(repo)
    _importable(repo)
    found = connector_move.move_connector(
        repo,
        package,
        sign_in=declared_sign_in(repo),
        render=lambda: _render(repo, package, args.catalog),
        tested=args.tested.read_text(encoding="utf-8") if args.tested else "",
    )
    if args.json:
        args.json.write_text(found.json() + "\n", encoding="utf-8")
    print("\n".join(found.lines()))
    return 1 if found.decide else 0


def _brief(args: argparse.Namespace) -> int:
    text = brief_draft.draft(args.openapi, args.name, args.workspace, args.catalog)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
        print(f"brief: wrote {args.output}")
    else:
        sys.stdout.write(text)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scion-connector", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser(
        "new", help="generate the connector repository from a brief"
    )
    new.add_argument("brief", type=Path)
    new.add_argument("--output-dir", type=Path, default=Path.cwd())
    new.add_argument(
        "--workspace",
        type=Path,
        help="a workspace manifest for the overlap search (default: the published fleet manifest)",
    )
    new.add_argument(
        "--catalog",
        type=Path,
        help="a core catalog document instead of the installed SDK's",
    )
    new.set_defaults(run=_new)
    regenerate = commands.add_parser(
        "regenerate",
        help="render the committed brief into an existing connector checkout",
    )
    regenerate.add_argument("repo", type=Path, nargs="?", default=Path.cwd())
    regenerate.add_argument(
        "--brief",
        type=Path,
        help="render this brief instead of the one the checkout commits",
    )
    regenerate.add_argument("--catalog", type=Path)
    regenerate.set_defaults(run=_regenerate)
    check = commands.add_parser("check", help="validate a connector repository")
    check.add_argument("repo", type=Path, nargs="?", default=Path.cwd())
    check.add_argument(
        "--package", help="the package directory (default: from the entry point)"
    )
    check.add_argument("--catalog", type=Path)
    check.set_defaults(run=_check)
    readme = commands.add_parser(
        "readme",
        help="render the README from the declared profile and the served tools",
    )
    readme.add_argument("repo", type=Path, nargs="?", default=Path.cwd())
    readme.add_argument("--package")
    readme.add_argument(
        "--write", action="store_true", help="write README.md instead of printing"
    )
    readme.set_defaults(run=_readme)
    verbs = commands.add_parser(
        "verbs", help="find the HTTP method of each operation that states none"
    )
    verbs.add_argument("repo", type=Path, nargs="?", default=Path.cwd())
    verbs.add_argument("--package")
    verbs.add_argument(
        "--write", action="store_true", help="write the sure ones into the docstrings"
    )
    verbs.add_argument(
        "--all", action="store_true", help="also list operations that state theirs"
    )
    verbs.set_defaults(run=_verbs)
    links = commands.add_parser(
        "links", help="propose the links to records of other systems"
    )
    links.add_argument("repo", type=Path, nargs="?", default=Path.cwd())
    links.add_argument(
        "--package", help="the package directory (default: from the entry point)"
    )
    links.set_defaults(run=_links)
    move = commands.add_parser(
        "move", help="move a connector to this SDK and list what a person decides"
    )
    move.add_argument("repo", type=Path, nargs="?", default=Path.cwd())
    move.add_argument("--package")
    move.add_argument("--catalog", type=Path)
    move.add_argument("--json", type=Path, help="also write the report to this file")
    move.add_argument(
        "--tested",
        type=Path,
        metavar="LOG",
        help="output of the connector's tests; the fields they sent are declared",
    )
    move.set_defaults(run=_move)
    brief = commands.add_parser(
        "brief", help="draft a brief from an OpenAPI 3 document"
    )
    brief.add_argument("--openapi", required=True, metavar="FILE")
    brief.add_argument(
        "--name", help="the creative name (default: from the document title)"
    )
    brief.add_argument("--output", "-o", type=Path)
    brief.add_argument(
        "--workspace",
        type=Path,
        help="a workspace manifest to pick join partners from (default: the published fleet manifest)",
    )
    brief.add_argument("--catalog", type=Path)
    brief.set_defaults(run=_brief)
    for command, text in (
        (
            "scaffold",
            "recipe modes: <fleet> with --wrap-mcp, --openapi, --spec-surface or --geospatial",
        ),
        ("complete", "add what an existing connector repository lacks"),
        ("name", "check that a <creative-name>-connector fleet name is free"),
        ("tool", "run a maintenance tool: " + ", ".join(sorted(_TOOLS))),
    ):
        commands.add_parser(command, help=text, add_help=False).add_argument(
            "rest", nargs=argparse.REMAINDER
        )
    return parser


#: The maintenance tools, each the `main` of its module; they read their own arguments.
_TOOLS: dict[str, Callable[[], object]] = {
    "readiness": agent_readiness.main,
    "readiness-tck": agent_readiness_tck.main,
    "openapi-parity": check_openapi_parity.main,
    "tool-parity": check_tool_parity.main,
    "source-drift": check_workspace_source_drift.main,
    "codemod": connector_codemod.main,
    "publish": github_publish.main,
    "openapi": openapi_converter.main,
    "proposed-surfaces": proposed_surfaces.main,
    "skill-budget": skill_budget_codemod.main,
}


def _tool(rest: list[str]) -> int:
    if not rest or rest[0] not in _TOOLS:
        print(
            f"usage: scion-connector tool {{{'|'.join(sorted(_TOOLS))}}} [arguments]",
            file=sys.stderr,
        )
        return 2
    sys.argv = [f"scion-connector tool {rest[0]}", *rest[1:]]
    result = _TOOLS[rest[0]]()
    return result if isinstance(result, int) else 0


def _name(rest: list[str]) -> int:
    if len(rest) != 1:
        print("usage: scion-connector name <creative-name>-connector", file=sys.stderr)
        return 2
    return scaffold_brief.check_name(rest[0])


#: The commands that hand their remaining arguments to the generator unchanged.
_PASSTHROUGH: dict[str, Callable[[list[str]], int]] = {
    "scaffold": scaffold_connector.main,
    "complete": lambda rest: scaffold_connector.main(["complete", *rest]),
    "name": _name,
    "tool": _tool,
}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1] and argv[0] in _PASSTHROUGH:
            return int(_PASSTHROUGH[argv[0]](argv[1:]))
        args = _parser().parse_args(argv)
        return int(args.run(args))
    except MoveUnsafe as error:
        print(f"MOVE_UNSAFE: nothing was changed: {error}", file=sys.stderr)
        return 2
    except (*_REFUSALS, scaffold_brief.BriefError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
