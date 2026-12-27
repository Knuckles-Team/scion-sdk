"""Move a connector to this SDK by script (SCION-CONNECTOR-BUILDER-R062.7).

``scion-connector move [repo]`` makes every change that needs no decision, in the
working tree, and names the rest:

1. the own version of the MCP library goes, ingest bindings name their contract and
   pass no digest, a test transport accepts the version of the connector, and an
   edge carries the key relationship of its link contract;
2. the HTTP method of an operation is stated where the source proves it
   (``scion-connector verbs``), and an argument by which the caller confirms its own
   call goes where every tool behind it is served and proven to ask without it;
3. a tool that is marked as a read and not proven to read, and a write without a
   statement, get the entry ``not stated``, so they ask and nothing is claimed. A tool
   that asks already, because nobody states its effect, stands in the
   report with its method, the reason and the place in the source;
4. each prompt lists the destructive tools it names under ``approval_required``;
5. the files that are rendered from the connector are rendered again.

It never declares a read, and it never lowers an effect that is stated. It sets the range of this
SDK in ``pyproject.toml``; it raises no version of the connector and writes no lock. It
imports and runs the code of the connector, so the command starts itself again with an
empty environment and a home of its own. A second run changes nothing.

Its last check compares the whole connector with its state before: no tool may run that
asked, refused or stopped the start, unless it is proven to read (R062.8). A move that
fails this check, or that stops with an error, leaves the checkout as it was.
"""

from __future__ import annotations

import importlib
import inspect
import json
import re
import sys
import tomllib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from scion_sdk.tool_labels import NOT_STATED, needs_approval, stated_effect

from . import guard_removal, move_edits, verb_statements, verb_tables
from ._verb_sources import WRITE_VERBS
from .agent_approvals import proven_reads
from .guard_removal import MoveUnsafe
from .ingest_proof import IngestProof, ingest_proofs
from .sdk_line import require_sdk, restate_line, stated_line
from .tool_requests import READ_STATED_AS_CHANGE, reads_stated_as_changes
from .verb_statements import READS
from .verb_trace import followed_verbs, proposed_verb

if TYPE_CHECKING:
    from scion_sdk.surface_contracts import UpstreamTool

from .whole_surface import SURFACE_NOT_WHOLE, surface_fault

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

#: The records that the SDK forms itself: their fields, and the class of the core.
_RECORDS: dict[str, tuple[dict[str, str], str | None]] = {
    "document": (
        {
            "content_hash": "xsd:string",
            "source_uri": "xsd:string",
            "text": "body",
            "title": "xsd:string",
        },
        "Document",
    ),
    "media": (
        {
            "blob_digest": "xsd:string",
            "mime_type": "xsd:string",
            "name": "xsd:string",
            "size_bytes": "xsd:integer",
        },
        None,
    ),
}
#: What the SDK's test plugin says of a field that the pack does not declare, and
#: of a value that does not fit its declared datatype.
_UNDECLARED = re.compile(
    r"(?:does not declare these ingested fields|batch for these values): ([^\n;]+)"
)
_SENT_FIELD = re.compile(r"\b(\w+)\.([\w-]+)")
#: The engine reads the text of a document from a field mapped to one of these.
_READABLE = ("body", "content_ref")


@dataclass
class Move:
    """What one run changed and what a person has to decide."""

    changed: list[str] = field(default_factory=list)
    #: Tools that ask because nothing proves that they read, with the reason.
    doubtful: dict[str, str] = field(default_factory=dict)
    #: Reads that a person declared and the source does not prove.
    declared: dict[str, str] = field(default_factory=dict)
    decide: list[str] = field(default_factory=list)
    #: Tools that ask until a person states their effect, with the reason and the place.
    unstated: dict[str, str] = field(default_factory=dict)
    #: Tools whose caller confirmed the call before; each of them has to ask.
    unconfirmed: list[str] = field(default_factory=list)
    #: Tools proven to push their own records only; they ask no question.
    settled: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        """The report as text."""
        parts = {
            "changed": self.changed,
            "asks, not proven to read": [f"{k}: {v}" for k, v in self.doubtful.items()],
            "declared as a read, not proven": [
                f"{k}: {v}" for k, v in self.declared.items()
            ],
            "asks, effect not stated": [f"{k}: {v}" for k, v in self.unstated.items()],
            "only ingest, proven": self.settled,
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
    tested: str = "",
) -> Move:
    """Change the checkout ``repo`` and say what is left.

    ``tested`` is the output of the connector's own tests. The fields that they
    sent and the pack does not declare are declared from it.
    """
    from scion_sdk.mcp import declared_names, self_approval

    move = Move()
    stale: set[str] = set()

    def note(server: Any) -> None:
        stale.update(declared_names.unserved_entries(server))

    # The start refuses such a tool and such an entry; here it is changed or named
    # (R994.4, R960.21).
    with (
        patch.object(declared_names, "check_declared_names", note),
        patch.object(self_approval, "check_self_approvals", lambda _: None),
        _whole_or_nothing(repo),
    ):
        _require_whole(package)
        before = _move(repo, package, sign_in, tested, move)
        with _attempt(move, "render"):
            move.changed += render()
        _name_confirmations(repo, package, move)
        _name_checks(package, move)
        _name_tests(repo, package, move)
        _prove(package, sign_in, before, move)
        move.decide += [
            f"{entry}: names no served tool, so the server does not start; correct the "
            "name, or take the entry out when the tool is gone"
            for entry in sorted(stale)
        ]
    return move


def _require_whole(package: str) -> None:
    """Refuse a connector of which this environment serves only a part (R960.25)."""
    from scion_sdk.connector import build_server

    guard_removal.forget(package)
    with _unstated_verbs():
        try:
            _, server = build_server(package, command_args=[])
        except Exception:
            # Nothing is served at all; the first step names the reason.
            return
        fault = surface_fault(package, server)
    guard_removal.forget(package)
    if fault:
        raise MoveUnsafe(f"{SURFACE_NOT_WHOLE}: {fault}")


@contextmanager
def _whole_or_nothing(repo: Path) -> Iterator[None]:
    """An error leaves the checkout as it was (R062.8)."""
    before = {path: path.read_bytes() for path in _files(repo, "*") if path.is_file()}
    try:
        yield
    except BaseException:
        for path in [each for each in _files(repo, "*") if each.is_file()]:
            if path not in before:
                path.unlink()
        for path, data in before.items():
            if not path.is_file() or path.read_bytes() != data:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        raise


def _state(
    package: str, sign_in: list[tuple[str, str]]
) -> tuple[dict[str, bool], set[str]]:
    """For each tool whether it runs without a question, and the proven reads."""
    guard_removal.forget(package)
    with _unstated_verbs() as unstated:
        importlib.import_module(package)
        found = verb_statements.judged_operations(package, sign_in=sign_in)
        tools = guard_removal.tools_of(package)
        held = set()
        for function in unstated:
            code = inspect.unwrap(function).__code__
            held.add((Path(code.co_filename).resolve(), code.co_firstlineno))
    refused = {
        each.tool for each in found if (Path(each.file).resolve(), each.line) in held
    }
    running = {
        name: runs and name not in refused
        for name, runs in guard_removal.running_tools(tools, held).items()
    }
    proven = {
        each.tool
        for each in found
        if each.effect == READS and not each.described and each.verb is not None
    }
    guard_removal.forget(package)
    return running, proven


def _prove(
    package: str,
    sign_in: list[tuple[str, str]],
    before: dict[str, bool] | None,
    move: Move,
) -> None:
    """The last check: no tool runs that did not run before, unless it is proven to read.

    Raises:
        MoveUnsafe: every such tool, and every tool without its guard that is not served.
    """
    if before is None:
        # The connector did not load, so no guard was taken out and no effect was stated.
        return
    try:
        running, proven = _state(package, sign_in)
    except Exception as error:
        if move.unconfirmed:
            raise MoveUnsafe(
                "the connector does not load after the move, so nothing proves that "
                f"these tools ask: {', '.join(move.unconfirmed)}"
            ) from error
        return
    if gone := sorted(set(move.unconfirmed) - running.keys()):
        raise MoveUnsafe(
            f"no server shows these tools, whose guard was taken out: {', '.join(gone)}"
        )
    allowed = (proven | set(move.settled)) - set(move.unconfirmed)
    if loose := sorted(
        name
        for name, runs in running.items()
        if runs and not before.get(name) and name not in allowed
    ):
        raise MoveUnsafe(
            "these tools asked, refused or stopped the start before, and would run now: "
            f"{', '.join(loose)}"
        )


def _move(
    repo: Path, package: str, sign_in: list[tuple[str, str]], tested: str, move: Move
) -> dict[str, bool] | None:
    """Run each step; what ran before the first step that can change an effect."""
    before = None
    _edit_files(repo, package, move)
    with _attempt(move, "load"):
        before, _ = _state(package, sign_in)
    if before is not None:
        _state_verbs(repo, package, sign_in, move)
        _drop_guards(repo, package, move)
    _state_effects(repo, package, sign_in, move)
    _list_approvals(repo, package, sign_in, move)
    _correct_ontology(repo, package, move)
    _map_records(repo, package, move)
    _declare_fields(repo, package, tested, move)
    return before


def _drop_guards(repo: Path, package: str, move: Move) -> None:
    with _attempt(move, "confirm guards"):
        root = repo / package
        done = guard_removal.remove_guards(
            package, list(_files(root, "*.py")), root / "connector_contracts.py"
        )
        for path in done.changed:
            name = path.relative_to(repo).as_posix()
            move.changed.append(f"{name}: tools no longer confirm themselves")
        move.unconfirmed = done.tools
        for (path, line), name in sorted(done.kept.items()):
            move.decide.append(
                f"{name}: its confirm guard stays; no served tool is proven to ask "
                f"without it{_where(repo, (str(path), line))}"
            )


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


def _raise_line(repo: Path, project: Path, text: str, move: Move) -> None:
    """The range of the SDK, and each place that repeats it."""
    new, old = version("scion-sdk"), stated_line(text)
    _write(repo, project, require_sdk(text, new), "the range of this SDK", move)
    plain = repo / "requirements.txt"
    if plain.is_file():
        stated = require_sdk(plain.read_text(encoding="utf-8"), new, plain=True)
        _write(repo, plain, stated, "the range of this SDK", move)
    if old is None:
        return
    for path in _files(repo, "tests/test_*.py", "specs/**/*.md"):
        text = path.read_text(encoding="utf-8")
        _write(repo, path, restate_line(text, old, new), "the line of this SDK", move)
        dated = re.fullmatch(r"test_scion_\d+_\d+\.py", path.name)
        named = path.with_name("test_scion_sdk_line.py")
        if dated and "scion_sdk_line_is_served" in path.read_text(encoding="utf-8"):
            if named.exists():
                move.decide.append(f"{path.name}: {named.name} exists already")
            else:
                path.rename(named)
                move.changed.append(f"{named.relative_to(repo)}: was {path.name}")


def _edit_files(repo: Path, package: str, move: Move) -> None:
    project = repo / "pyproject.toml"
    text = project.read_text(encoding="utf-8")
    with _attempt(move, project.name):
        text = move_edits.drop_driver_override(text)
        what = "the SDK names the version of the MCP library"
        _write(repo, project, text, what, move)
        _raise_line(repo, project, text, move)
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


@contextmanager
def _unstated_verbs() -> Iterator[list[Any]]:
    """Let a connector that refuses an unstated verb at import load once.

    It gets the verb that the source sends, or ``POST`` when nobody can tell. The
    functions are collected, so that the answer is not taken for a statement.
    """
    from scion_sdk.mcp import destructive, method_tools

    real, declare = method_tools.operation_verb, destructive.destructive_operation
    unstated: list[Any] = []

    def answer(function: Any, *rest: Any, **named: Any) -> str | None:
        verb = real(function, *rest, **named)
        if verb is None:
            unstated.append(function)
            return _sent(function) or "POST"
        return verb

    def declared(function: Any = None, **named: Any) -> Any:
        """A connector that declares its writes by the verb takes ours for one."""
        if any(function is each for each in unstated):
            return function
        return declare(function, **named)

    with (
        patch.object(method_tools, "operation_verb", answer),
        patch.object(destructive, "destructive_operation", declared),
    ):
        yield unstated


def _sent(function: Any) -> str | None:
    owner: Any = sys.modules.get(function.__module__)
    for part in function.__qualname__.split(".")[:-1]:
        owner = getattr(owner, part, None)
    if not isinstance(owner, type):
        return None
    before = {each: set(vars(each)) for each in owner.__mro__}
    verb = proposed_verb(followed_verbs(function, owner))
    # Python keeps read annotations in the class, and the connector may walk it now.
    for each, names in before.items():
        for name in vars(each).keys() - names:
            delattr(each, name)
    return verb


def _judged(
    package: str, sign_in: list[tuple[str, str]]
) -> tuple[list[verb_statements.Judgement], set[tuple[str, int]]]:
    """Each judgement, and the places of the functions the import itself refuses."""
    guard_removal.forget(package)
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
        asks = {each.tool: NOT_STATED for each in doubtful}
        if asks and _declare(repo, package, asks, move):
            move.doubtful |= {each.tool: _reason(each) for each in doubtful}
            held = [replace(each, effect=READS) for each in doubtful]
            verb_statements.write_statements(repo, held)


def _state_effects(
    repo: Path, package: str, sign_in: list[tuple[str, str]], move: Move
) -> None:
    from scion_sdk.mcp.declared_effects import declared_effects
    from scion_sdk.surface_contracts import names_an_effect
    from scion_sdk.testing.secret_answers import published_answers, secret_answers

    from .readme_tools import stated_identifiers

    with _attempt(move, "effects"):
        found, _ = _judged(package, sign_in)
        guard_removal.forget(package)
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
        for each, code in verb_statements.unreviewed_reads(found, reads, reviews):
            if code == "SECRET_READ":
                asks[each.tool] = "its answer is a secret"
                if own.get(each.tool) == "read":
                    move.decide.append(
                        f"{each.tool}: states a read and gives away a secret; "
                        "state it as destructive"
                    )
            elif own.get(each.tool) == "read":
                move.declared[each.tool] = _reason(each)
            else:
                asks[each.tool] = _reason(each)
        for name in move.unconfirmed:
            if name in tools and stated_effect(tools[name]) is None:
                asks[name] = "its caller confirmed the call before"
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
        plain = stated_identifiers(package)
        for line in secret_answers(
            [tool for name, tool in tools.items() if name not in asks],
            {each.tool: each.requests for each in found},
            published_answers(repo / package),
            plain.places,
        ):
            move.decide.append(f"{line}: let the tool ask, or return named fields")
        move.decide += plain.faults
        for name, sends in reads_stated_as_changes(
            guard_removal.tools_of(package).values(), package, sign_in=sign_in
        ).items():
            move.decide.append(
                f"{READ_STATED_AS_CHANGE} {name}: it sends only {sends}; name the "
                "consequence in CONSEQUENCES or take the statement away"
            )
        # The tools of an upstream are not served here; without an effect they ask.
        passed_on = {
            tool.name: "tool of an upstream, states no effect"
            for tool in _passed_on(package)
            if tool.name not in own and not tool.destructive
        }
        raw = _registered(package)
        proofs = ingest_proofs(package, found, asks)
        spoken = _stated_to_ask(repo, package, tools)
        # A caller had to confirm these, so no proof lets them run without a question.
        spoken |= {name: ["its confirm guard"] for name in move.unconfirmed}
        settled = _only_ingest(proofs, spoken, move)
        for name, proof in proofs.items():
            if name in settled:
                continue
            # It changes the graph, so it is no read; what else it does is not known.
            move.declared.pop(name, None)
            asks[name] = (
                f"ingests, and more: {proof.doubts[0]}"
                if proof.doubts
                else ("only ingests, but declares itself destructive")
            )
        for name in settled:
            asks.pop(name, None)
            for part in (move.doubtful, move.declared):
                part.pop(name, None)
        # Whether a POST, PUT or PATCH only writes is a person's statement: this command
        # makes none, so such a tool stays without an effect and asks (R960.15).
        changing = {
            each.tool
            for each in found
            if each.stated in WRITE_VERBS and not each.declared
        }
        # The same holds for a tool that asks already: to call it destructive would say
        # more than anybody knows.
        asking = {
            name
            for name, tool in tools.items()
            if stated_effect(tool) is None and needs_approval(tool)
        }
        move.unstated = {
            name: _known(tools[name], asks.get(name), judged.get(name))
            + _where(repo, _source(raw.get(name), judged.get(name)))
            for name in sorted(asking - set(settled))
        }
        kept = changing | asking
        doubtful = move.doubtful | passed_on | asks
        move.doubtful = {
            name: why for name, why in sorted(doubtful.items()) if name not in kept
        }
        new = {name: NOT_STATED for name in sorted(asks.keys() - kept) if name in tools}
        _declare(repo, package, new, move)
        # A stated ``destructive`` is lowered by a person only.
        for name in settled:
            if own.get(name) == "destructive":
                move.decide.append(
                    f"{name} is stated as destructive and only ingests by its source; "
                    "it still asks until a person states it as write"
                )
        ingests = {name: "write" for name in settled if name not in own}
        if not _declare(repo, package, ingests, move, "tools only ingest"):
            return
        reasons = {name: _ingest_reason(tools[name]) for name in settled}
        contracts = repo / package / "connector_contracts.py"
        if reasons:
            text = contracts.read_text(encoding="utf-8")
            text = verb_tables.set_entries(text, "PLAIN_WRITES", reasons)
            _write(repo, contracts, text, "the reason of each ingest", move)
        move.settled = settled


def _ingest_reason(tool: Any) -> dict[str, Any]:
    """The reason of a proven ingest; it answers each doubt that the proof settles."""
    from scion_sdk.mcp.plain_writes import weighable_doubts

    words = [tool.name, (tool.description or "").partition(".")[0]]
    return {
        "why": "only stores its own records in the graph and sends nothing to the system",
        "considered": weighable_doubts(words, tool.input_schema),
    }


def _known(tool: Any, why: str | None, found: verb_statements.Judgement | None) -> str:
    """What is known of a tool without an effect."""
    said = [why or "nobody states what it does"]
    if found is not None:
        method = found.verb or found.stated
        said.insert(0, f"sends {method}" if method else "method not found")
    said.append(str((tool.meta or {}).get("scion/effectDoubt") or ""))
    return "; ".join(dict.fromkeys(filter(None, said)))


def _source(
    tool: Any, found: verb_statements.Judgement | None = None
) -> tuple[str, int] | None:
    """The file and the line of the client method, or of a function written by hand."""
    if found is not None:
        return found.file, found.line
    function = getattr(tool, "fn", None)
    code = getattr(inspect.unwrap(function), "__code__", None) if function else None
    return (code.co_filename, code.co_firstlineno) if code else None


def _where(repo: Path, place: tuple[str, int] | None) -> str:
    if place is None:
        return ""
    path = Path(place[0]).resolve()
    root = repo.resolve()
    inside = path.is_relative_to(root)
    return f" ({path.relative_to(root).as_posix() if inside else path.name}:{place[1]})"


def _name_confirmations(repo: Path, package: str, move: Move) -> None:
    """Every argument that still confirms its own call; the server does not start with it."""
    from scion_sdk.mcp.self_approval import self_approvals

    with _attempt(move, "confirm arguments"):
        guard_removal.forget(package)
        tools = guard_removal.tools_of(package)
        for each in self_approvals(tools.values()):
            name = each.partition(" ")[2].rpartition(".")[0]
            move.decide.append(
                f"{each}: its caller confirms its own call; take the argument out"
                f"{_where(repo, _source(tools[name]))}"
            )


def _only_ingest(
    proofs: Mapping[str, IngestProof], spoken: Mapping[str, list[str]], move: Move
) -> list[str]:
    """The tools that the source proves to push their own records and nothing else.

    A tool that the connector states as destructive in any place keeps asking: only a
    person takes such a statement back.
    """
    proven = [name for name, proof in sorted(proofs.items()) if proof.only_ingests]
    for name in proven:
        if name in spoken:
            move.decide.append(
                f"{name} only ingests by its source and is stated to ask in "
                f"{', '.join(spoken[name])}; it asks until a person changes that"
            )
    return [name for name in proven if name not in spoken]


def _stated_to_ask(
    repo: Path, package: str, served: Mapping[str, Any]
) -> dict[str, list[str]]:
    """Each tool that the connector states as destructive, with every place that says so."""
    from scion_sdk.mcp.declared_effects import CONSEQUENCES_META_KEY, declared_effects
    from scion_sdk.mcp.destructive import (
        declared_destructive_actions,
        is_declared_destructive,
    )
    from scion_sdk.mcp.dispatch_effect import _declared_by_call

    table = declared_effects(package)
    asked = _asked_by_text(repo, package)
    raw = _registered(package)
    found = {}
    for name in {*raw, *served, *table, *asked}:
        forms = [each for each in (raw.get(name), served.get(name)) if each is not None]
        metas = [each.meta or {} for each in forms]
        functions: list[Any] = [each.fn for each in forms if hasattr(each, "fn")]
        said = {
            "EFFECTS": table.get(name) == "destructive",
            # The SDK sets the hint too, for a tool that nobody judged.
            "its destructive hint": any(
                _hint(each, "destructive_hint")
                and (each.meta or {}).get("effect_unresolved") is not True
                for each in forms
            ),
            "its metadata": any(
                meta.get("effect") == "destructive"
                or meta.get("owner_approval_required")
                or meta.get(CONSEQUENCES_META_KEY)
                for meta in metas
            ),
            "@destructive_operation": any(map(is_declared_destructive, functions)),
            "@destructive_actions": any(map(declared_destructive_actions, functions)),
            "@effect_by_call": any(map(_declared_by_call, functions)),
            "a prompt or a contract": name in asked,
        }
        if places := [place for place, states in said.items() if states]:
            found[name] = places
    return found


def _asked_by_text(repo: Path, package: str) -> set[str]:
    """The tools that a prompt or a tool-use contract says need an approval."""
    from scion_sdk.surface_contracts import load_surface

    asked: set[str] = set()
    for path in _files(repo / package, "prompts/*.json", "prompts/**/*.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        rails = (document.get("agent") or {}).get("guardrails") or {}
        listed = rails.get("approval_required") or []
        asked |= {each.partition(" ")[0] for each in listed if isinstance(each, str)}
    surface = load_surface(package)
    for contract in surface.contracts if surface else ():
        for step in contract.steps:
            codes = [each.code.casefold() for each in step.refusals]
            if any("approval" in code or "confirm" in code for code in codes):
                asked.add(step.tool)
    return asked


def _reviews(package: str) -> dict[str, tuple[str, str]]:
    try:
        return verb_tables.reviewed_reads(package)
    except ModuleNotFoundError:
        return {}


def _declare(
    repo: Path,
    package: str,
    effects: dict[str, str],
    move: Move,
    what: str = "tools ask",
) -> bool:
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
    _write(repo, path, new, f"{len(effects)} {what}", move)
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


def _registered(package: str) -> dict[str, Any]:
    """Each tool as it is registered: the marks of the table have not covered it yet."""
    from scion_sdk.connector import build_server
    from scion_sdk.mcp.tool_surface import registered_tools

    _, server = build_server(package, command_args=[])
    return {each.name: each for each in registered_tools(server).values()}


def _hint(tool: Any, name: str) -> bool:
    return getattr(tool.annotations, name, None) is True


def _list_approvals(
    repo: Path, package: str, sign_in: list[tuple[str, str]], move: Move
) -> None:
    from scion_sdk.mcp.declared_effects import declared_effects

    with _attempt(move, "prompts"):
        guard_removal.forget(package)
        asking = {tool.name for tool in _served(package) if needs_approval(tool)}
        stated = declared_effects(package)
        asking |= {
            tool.name
            for tool in _passed_on(package)
            if tool.destructive or stated.get(tool.name) == "destructive"
        }
        served = guard_removal.tools_of(package).values()
        reads = proven_reads(served, package, sign_in=sign_in)
        for path in _files(repo / package, "prompts/*.json", "prompts/**/*.json"):
            text = move_edits.list_approvals(
                path.read_text(encoding="utf-8"), asking, reads | {*move.settled}
            )
            _write(repo, path, text, "approval_required", move)


def _name_checks(package: str, move: Move) -> None:
    """Every conformance check that still fails, with its finding."""
    from scion_sdk.connector import resolve_connector
    from scion_sdk.testing.conformance import CHECKS

    guard_removal.forget(package)
    for check in (each for each in CHECKS if each.name != _IN_TESTS):
        with _attempt(move, f"check {check.name}"):
            check.run(resolve_connector(package))


def _correct_ontology(repo: Path, package: str, move: Move) -> None:
    """Write the ontology as the SDK serves it, when no meaning has to be chosen."""
    from scion_sdk.ontology.served_ontology import (
        faults_to_choose,
        read_ontology_files,
        served_ontologies,
    )

    folder = repo / package / "ontology"
    if not folder.is_dir():
        return
    with _attempt(move, "ontology"):
        files = read_ontology_files(folder)
        # A parent that says something, or an approval: a person reads it first.
        if faults_to_choose(files):
            return
        for name, text in served_ontologies(package, files).items():
            _write(repo, folder / name, text, "the text that is served", move)


def _class_names(root: Path) -> dict[str, str | None]:
    """What a mapping states for each known class: a core class by its name.

    A class of the connector stays open: the SDK fills in its address when it reads
    the declaration.
    """
    from scion_sdk.ontology.core_catalog import declared_classes
    from scion_sdk.ontology.served_ontology import own_classes, read_ontology_files

    own = own_classes(read_ontology_files(root / "ontology"))
    core = {iri.rsplit("#", 1)[-1] for iri in declared_classes()}
    return {name: name for name in core} | {iri.rsplit("#", 1)[-1]: None for iri in own}


def _declare_fields(repo: Path, package: str, tested: str, move: Move) -> None:
    """Declare the fields that the tests sent, each under its own name."""
    from scion_sdk.ingest.live_declaration import load_declaration

    named = dict.fromkeys(
        (record_type, name)
        for line in _UNDECLARED.findall(tested)
        for record_type, name in _SENT_FIELD.findall(line)
    )
    if not named:
        return
    with _attempt(move, "fields"):
        guard_removal.forget(package)
        declared = load_declaration(package).schema_mappings
        new: dict[str, dict[str, str]] = {}
        for record_type, name in named:
            if record_type in declared and name not in declared[record_type].fields:
                new.setdefault(record_type, {})[name] = name
        path = repo / package / "connector_sources.py"
        edited, held = verb_tables.add_fields(
            path.read_text(encoding="utf-8"), "SCHEMA_MAPPINGS", new
        )
        # The mapping of the others comes from their source alone: state it whole.
        classes = _class_names(repo / package)
        derived = {
            name: {
                "ontology_class": classes.get(name),
                "fields": {**declared[name].fields, **fields},
            }
            for name, fields in new.items()
            if name not in held
        }
        edited = verb_tables.set_entries(edited, "SCHEMA_MAPPINGS", derived)
        _write(repo, path, edited, f"fields of {', '.join(new)}", move)


def _map_records(repo: Path, package: str, move: Move) -> None:
    """The mappings of the records that the connector sends and does not map."""
    from scion_sdk.ingest.live_declaration import load_declaration
    from scion_sdk.testing.record_mappings import (
        carried_record_types,
        sent_record_types,
    )

    path = repo / package / "connector_sources.py"
    if not path.is_file():
        return
    with _attempt(move, "records"):
        guard_removal.forget(package)
        _served(package)
        declared = load_declaration(package).schema_mappings
        new: dict[str, Any] = {}
        for name, kind in carried_record_types(package, repo / package).items():
            fields, ontology_class = _RECORDS[kind]
            if name not in declared:
                new[name] = {"fields": fields, "ontology_class": ontology_class}
                continue
            kept = declared[name].model_dump(exclude_defaults=True)
            text_field = declared[name].fields.get("text")
            if kind == "document" and text_field not in (None, *_READABLE):
                new[name] = {**kept, "fields": {**kept["fields"], "text": "body"}}
        unmapped = sent_record_types(package, repo / package).keys() - declared.keys()
        classes = _class_names(repo / package)
        for name in sorted((unmapped - new.keys()) & classes.keys()):
            new[name] = {"fields": {}, "ontology_class": classes[name]}
        text = path.read_text(encoding="utf-8")
        edited = verb_tables.set_entries(text, "SCHEMA_MAPPINGS", new)
        _write(repo, path, edited, f"mapping of {', '.join(new)}", move)


def _name_tests(repo: Path, package: str, move: Move) -> None:
    """Tests that hold what the SDK does no longer; a person changes them."""
    own = any(
        "/contracts.ttl" in p.read_text("utf-8") for p in _files(repo / package, "*.py")
    )
    confirms = re.compile(r"\bconfirm(?:ed|ation)?(?:[\"']\s*:|=)\s*True")
    for path in _files(repo / "tests", "*.py"):
        where = path.relative_to(repo).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _PATCHED_CLIENT.search(line):
                move.decide.append(
                    f"{where}:{number}: replaces httpx.Client; use the test server of "
                    "scion_sdk.testing.http_server"
                )
            if confirms.search(line):
                move.decide.append(
                    f"{where}:{number}: the caller confirms the call; issue an approval"
                )
            if not own and _MOVED_FILE.search(line):
                move.decide.append(
                    f"{where}:{number}: expects the tool-use contracts in the ontology; "
                    "they are in seed://<name>/catalog.ttl"
                )
