"""Move a connector to this SDK by script (SCION-CONNECTOR-BUILDER-R062.7).

``scion-connector move [repo]`` makes every change that needs no decision, in the
working tree, and names the rest:

1. the own version of the MCP library goes, ingest bindings name their contract and
   pass no digest, a test transport accepts the version of the connector, and an
   edge carries the key relationship of its link contract;
2. the HTTP method of an operation is stated where the source proves it
   (``scion-connector verbs``);
3. every tool that is not proven to read is declared ``destructive``, so it asks;
4. each prompt lists the destructive tools it names under ``approval_required``;
5. the files that are rendered from the connector are rendered again.

It never declares a read. It raises no version: the pin and the lock move when the
SDK is published. A second run changes nothing.
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
import sys
import tomllib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from . import move_edits, verb_statements, verb_tables
from ._verb_sources import WRITE_VERBS
from .verb_statements import READS
from .verb_trace import followed_verbs, proposed_verb

if TYPE_CHECKING:
    from scion_sdk.surface_contracts import UpstreamTool

__all__ = ["Move", "move_connector"]

_SKIPPED = frozenset(
    {".git", ".venv", "build", "dist", "node_modules", "site", "__pycache__"}
)
#: A check that only a test run can make: it needs the approval verifier for tests.
_IN_TESTS = "approval_path"
_PATCHED_CLIENT = re.compile(
    r"patch(?:\.object)?\(\s*[\"']?[\w.]*httpx[\"']?[.,]\s*[\"']?(?:Async)?Client\b"
    r"|setattr\(\s*[\"']?[\w.]*httpx[\"']?[.,]\s*[\"'](?:Async)?Client\b"
)
_MOVED_FILE = re.compile(r"ontology://[^\"']*/contracts\.ttl\b")


@dataclass
class Move:
    """What one run changed and what a person has to decide."""

    changed: list[str] = field(default_factory=list)
    #: Tools that ask because nothing proves that they read, with the reason.
    doubtful: dict[str, str] = field(default_factory=dict)
    #: Reads that a person declared and the source does not prove.
    declared: dict[str, str] = field(default_factory=dict)
    decide: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        """The report as text."""
        parts = {
            "changed": self.changed,
            "asks, not proven to read": [f"{k}: {v}" for k, v in self.doubtful.items()],
            "declared as a read, not proven": [
                f"{k}: {v}" for k, v in self.declared.items()
            ],
            "to decide": self.decide,
        }
        found = []
        for title, rows in parts.items():
            found.append(f"{title}: {len(rows)}")
            found += [f"  {row}" for row in rows]
        return found

    def json(self) -> str:
        """The report as one JSON document."""
        return json.dumps(asdict(self), indent=2, sort_keys=True)


def move_connector(
    repo: Path,
    package: str,
    *,
    sign_in: list[tuple[str, str]],
    render: Callable[[], list[str]],
) -> Move:
    """Change the checkout ``repo`` and say what is left."""
    move = Move()
    _edit_files(repo, package, move)
    _state_verbs(repo, package, sign_in, move)
    _state_effects(repo, package, sign_in, move)
    _list_approvals(repo, package, move)
    with _attempt(move, "render"):
        move.changed += render()
    _name_checks(package, move)
    _name_records(repo, package, move)
    _name_tests(repo, package, move)
    return move


@contextmanager
def _attempt(move: Move, step: str) -> Iterator[None]:
    """A step that cannot run is something to decide and stops no other step."""
    try:
        yield
    except Exception as error:
        text = str(error).partition("\n")[0][:300]
        move.decide.append(f"{step}: {type(error).__name__}: {text}")


def _files(root: Path, *patterns: str) -> Iterator[Path]:
    for pattern in patterns:
        for path in sorted(root.rglob(pattern)):
            if not _SKIPPED & set(path.relative_to(root).parts):
                yield path


def _write(repo: Path, path: Path, text: str, what: str, move: Move) -> None:
    if text != path.read_text(encoding="utf-8"):
        path.write_text(text, encoding="utf-8")
        move.changed.append(f"{path.relative_to(repo).as_posix()}: {what}")


def _edit_files(repo: Path, package: str, move: Move) -> None:
    project = repo / "pyproject.toml"
    text = move_edits.drop_driver_override(project.read_text(encoding="utf-8"))
    _write(repo, project, text, "the SDK names the version of the MCP library", move)
    own = [path.read_text(encoding="utf-8") for path in _files(repo / package, "*.py")]
    whole = move_edits.scoped_link_key(own)
    distribution = str(tomllib.loads(text)["project"]["name"])
    for path in _files(repo / "tests", "*.py"):
        text = path.read_text(encoding="utf-8")
        with _attempt(move, path.relative_to(repo).as_posix()):
            text = move_edits.accept_version(text, distribution)
            what = "the test transport accepts the version of the connector"
            _write(repo, path, text, what, move)
            text = move_edits.refer_to_mappings(text)
            _write(repo, path, text, "mapping reference of the engine", move)
            text = move_edits.bind_approvals(text)
            _write(repo, path, text, "approvals bound to their call", move)
    for path in _files(repo, "*.py"):
        text = path.read_text(encoding="utf-8")
        with _attempt(move, path.relative_to(repo).as_posix()):
            bound = move_edits.bind_contracts(text)
            _write(repo, path, bound, "ingest contract without a digest", move)
            one = move_edits.scoped_link_key([bound])
            keyed = move_edits.rename_link_keys(bound, one or whole)
            _write(repo, path, keyed, "key relationship of the link contract", move)
    if whole is None:
        return
    for path in _files(repo, "*.md", "*.ttl"):
        if path.name == "CHANGELOG.md":
            continue
        text = path.read_text(encoding="utf-8")
        new = re.sub(r"\bhasLinkKey\b", whole, text)
        _write(repo, path, new, "key relationship of the link contract", move)


def _forget(package: str) -> None:
    """The next import reads the changed files."""
    for name in [n for n in sys.modules if n.partition(".")[0] == package]:
        del sys.modules[name]
    importlib.invalidate_caches()


@contextmanager
def _unstated_verbs() -> Iterator[list[Any]]:
    """Let a connector that refuses an unstated verb at import load once.

    It gets the verb that the source sends, or ``POST`` when nobody can tell. The
    functions are collected, so that the answer is not taken for a statement.
    """
    from scion_sdk.mcp import method_tools

    real = method_tools.operation_verb
    unstated: list[Any] = []

    def answer(function: Any, *rest: Any, **named: Any) -> str | None:
        verb = real(function, *rest, **named)
        if verb is None:
            unstated.append(function)
            return _sent(function) or "POST"
        return verb

    with patch.object(method_tools, "operation_verb", answer):
        yield unstated


def _sent(function: Any) -> str | None:
    owner: Any = sys.modules.get(function.__module__)
    for part in function.__qualname__.split(".")[:-1]:
        owner = getattr(owner, part, None)
    if not isinstance(owner, type):
        return None
    return proposed_verb(followed_verbs(function, owner))


def _judged(
    package: str, sign_in: list[tuple[str, str]]
) -> tuple[list[verb_statements.Judgement], set[tuple[str, int]]]:
    """Each judgement, and the places of the functions the import itself refuses."""
    _forget(package)
    with _unstated_verbs() as unstated:
        importlib.import_module(package)
        refused = set()
        for function in unstated:
            vars(function).pop("__http_method__", None)
            code = inspect.unwrap(function).__code__
            refused.add((code.co_filename, code.co_firstlineno))
        found = verb_statements.judged_operations(package, sign_in=sign_in)
        # What the connector itself takes from the answer here is no statement.
        found = [
            replace(each, stated=None) if (each.file, each.line) in refused else each
            for each in found
        ]
        return found, refused


def _state_verbs(
    repo: Path, package: str, sign_in: list[tuple[str, str]], move: Move
) -> None:
    with _attempt(move, "verbs"):
        found, _ = _judged(package, sign_in)
        # A description that names an action speaks against a read, not for one.
        sure = [each for each in found if not each.described or each.effect != READS]
        written = verb_statements.write_statements(repo, sure)
        if written:
            move.changed.append(f"HTTP method stated: {len(written)} operations")
        # A connector that refuses an unstated method at import does not start. A
        # doubtful GET is stated there only after its tool is declared to ask.
        found, refused = _judged(package, sign_in)
        doubtful = [
            each
            for each in found
            if (each.file, each.line) in refused
            and each.stated is None
            and each.verb in ("GET", "HEAD")
        ]
        asks = {each.tool: "destructive" for each in doubtful}
        if asks and _declare(repo, package, asks, move):
            move.doubtful |= {each.tool: _reason(each) for each in doubtful}
            held = [replace(each, effect=READS) for each in doubtful]
            verb_statements.write_statements(repo, held)


def _state_effects(
    repo: Path, package: str, sign_in: list[tuple[str, str]], move: Move
) -> None:
    from scion_sdk.mcp.declared_effects import declared_effects
    from scion_sdk.surface_contracts import names_an_effect

    with _attempt(move, "effects"):
        found, _ = _judged(package, sign_in)
        _forget(package)
        tools = {tool.name: tool for tool in _served(package)}
        own = declared_effects(package)
        reads = [n for n, tool in tools.items() if _hint(tool, "read_only_hint")]
        why = {each.tool: _reason(each) for each in found}
        asks = {}
        for name, tool in tools.items():
            unsettled = (tool.meta or {}).get("effect_unresolved") is True
            silent = name not in reads and not _hint(tool, "destructive_hint")
            stated = (tool.meta or {}).get("effect") in ("write", "dispatch")
            if unsettled or (silent and (not stated or names_an_effect(name))):
                asks[name] = why.get(name) or "states no effect"
        reviews = _reviews(package)
        for each, _code in verb_statements.unreviewed_reads(found, reads, reviews):
            if own.get(each.tool) == "read":
                move.declared[each.tool] = _reason(each)
            else:
                asks[each.tool] = _reason(each)
        # What an earlier run declared stays in the report until a person settles it.
        judged = {each.tool: each for each in found}
        for name in sorted(set(own) & set(tools) - set(asks)):
            by_verb = judged.get(name)
            if own[name] == "destructive" and (
                by_verb is None or by_verb.verb not in WRITE_VERBS
            ):
                move.doubtful[name] = why.get(name) or "hand-written tool"
        for name in sorted(set(reads) - set(judged)):
            # No request of it was read. A name that speaks of an action asks, unless
            # a person stated the read.
            words = tools[name].description or ""
            said = verb_statements.spoken_action(package, name, words)
            if said and own.get(name) != "read":
                asks[name] = f"a read by its mark, an action by its words: {said}"
            else:
                move.declared[name] = "hand-written tool"
        # The tools of an upstream are not served here; without an effect they ask.
        passed_on = {
            tool.name: "tool of an upstream, states no effect"
            for tool in _passed_on(package)
            if tool.name not in own and not tool.destructive
        }
        move.doubtful = dict(sorted((move.doubtful | passed_on | asks).items()))
        # A write needs a declaration of its own; its verb alone is none.
        writes = {
            each.tool
            for each in found
            if each.stated in WRITE_VERBS and not each.declared and each.tool not in own
        }
        new = {
            name: "destructive"
            for name in sorted(asks.keys() | writes)
            if name in tools
        }
        _declare(repo, package, new, move)


def _reviews(package: str) -> dict[str, tuple[str, str]]:
    try:
        return verb_tables.reviewed_reads(package)
    except ModuleNotFoundError:
        return {}


def _declare(repo: Path, package: str, effects: dict[str, str], move: Move) -> bool:
    """Write the effects of these tools; ``False`` when there is no table for them."""
    if not effects:
        return True
    path = repo / package / "connector_contracts.py"
    if not path.is_file():
        names = ", ".join(effects)
        move.decide.append(f"no {path.name} to declare the effect of: {names}")
        return False
    text = path.read_text(encoding="utf-8")
    new = verb_tables.set_entries(text, "EFFECTS", effects)
    _write(repo, path, new, f"{len(effects)} tools ask", move)
    return True


def _reason(found: verb_statements.Judgement) -> str:
    said = found.reason or (
        f"described as: {found.described}" if found.described else ""
    )
    return said or (f"sends {found.verb}" if found.verb else "not followed")


def _passed_on(package: str) -> tuple[UpstreamTool, ...]:
    from scion_sdk.surface_contracts import load_surface

    surface = load_surface(package)
    return surface.upstream_tools if surface else ()


def _served(package: str) -> list[Any]:
    from .readme_tools import served_tools

    return list(served_tools(package))


def _hint(tool: Any, name: str) -> bool:
    return getattr(tool.annotations, name, None) is True


def _list_approvals(repo: Path, package: str, move: Move) -> None:
    with _attempt(move, "prompts"):
        _forget(package)
        asking = {t.name for t in _served(package) if _hint(t, "destructive_hint")}
        asking |= {tool.name for tool in _passed_on(package) if tool.destructive}
        for path in _files(repo / package, "prompts/*.json", "prompts/**/*.json"):
            text = move_edits.list_approvals(path.read_text(encoding="utf-8"), asking)
            _write(repo, path, text, "approval_required", move)


def _name_checks(package: str, move: Move) -> None:
    """Every conformance check that still fails, with its finding."""
    from scion_sdk.connector import resolve_connector
    from scion_sdk.testing.conformance import CHECKS

    _forget(package)
    for check in (each for each in CHECKS if each.name != _IN_TESTS):
        with _attempt(move, f"check {check.name}"):
            check.run(resolve_connector(package))


def _name_records(repo: Path, package: str, move: Move) -> None:
    """The record types without a mapping: the engine refuses every such batch."""
    from scion_sdk.ingest.live_declaration import load_declaration

    with _attempt(move, "records"):
        declared = load_declaration(package).schema_mappings
        for path in _files(repo / package, "*.py"):
            sent = move_edits.sent_record_types(path.read_text(encoding="utf-8"))
            for name in sorted(sent - declared.keys()):
                move.decide.append(
                    f"{path.relative_to(repo).as_posix()}: sends records of {name}, "
                    "which has no schema mapping; the engine refuses them"
                )


def _name_tests(repo: Path, package: str, move: Move) -> None:
    """Tests that hold what the SDK does no longer; a person changes them."""
    own = any(
        "/contracts.ttl" in p.read_text("utf-8") for p in _files(repo / package, "*.py")
    )
    for path in _files(repo / "tests", "*.py"):
        where = path.relative_to(repo).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _PATCHED_CLIENT.search(line):
                move.decide.append(
                    f"{where}:{number}: replaces httpx.Client; use the test server of "
                    "scion_sdk.testing.http_server"
                )
            if not own and _MOVED_FILE.search(line):
                move.decide.append(
                    f"{where}:{number}: expects the tool-use contracts in the ontology; "
                    "they are in seed://<name>/catalog.ttl"
                )
