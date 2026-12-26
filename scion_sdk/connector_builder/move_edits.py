"""The text changes that move a connector to this SDK (SCION-CONNECTOR-BUILDER-R062.7).

Each function takes the text of one file and returns the new text. It changes only
the places it names, keeps every other byte, and changes nothing the second time.
"""

from __future__ import annotations

import ast
import io
import json
import re
import tokenize
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from scion_sdk.connector_builder.toml_entries import without_entries
from scion_sdk.links import HAS_LINK_KEY, LINK_CONTRACTS
from scion_sdk.tool_labels import CALLER_ANSWERS

__all__ = [
    "accept_version",
    "bind_approvals",
    "bind_contracts",
    "confirmed_by_caller",
    "drop_confirmations",
    "drop_driver_override",
    "guarded_functions",
    "list_approvals",
    "refer_to_mappings",
    "referred_to",
    "rename_link_keys",
    "scoped_link_key",
]

#: One replacement: the first byte, the byte after the last, and the new text.
_Edit = tuple[int, int, str]
_APPROVAL_META = "arbora/approval_ref"
_APPROVALS_FIXTURE = '''

@pytest.fixture(autouse=True)
def _approvals(approval_verifier):
    """The verifier that redeems the approvals these tests issue."""
'''
#: The questions of the SDK; from this version on they take no answer of the caller.
_GUARDS = frozenset({"ctx_confirm_destructive", "guard_destructive"})
_LINK_KEY_NAME = "HAS_LINK_KEY"
_APPROVAL_SENTENCE = (
    "Every destructive tool needs an approval before it runs; ask for it first."
)
_OLD_REFERENCE = re.compile(r"\bcontract:([\w.-]+|<\w+>)#(\w+|<\w+>)")


def _spliced(text: str, edits: Iterable[_Edit]) -> str:
    data = text.encode()
    for start, end, new in sorted(set(edits), reverse=True):
        data = data[:start] + new.encode() + data[end:]
    return data.decode()


class _Places:
    """Byte positions of the nodes of one parsed text."""

    def __init__(self, text: str) -> None:
        self.data = text.encode()
        self.tree = ast.parse(text)
        self._lines = [0]
        for line in self.data.splitlines(keepends=True):
            self._lines.append(self._lines[-1] + len(line))

    def start(self, node: Any) -> int:
        return int(self._lines[node.lineno - 1] + node.col_offset)

    def end(self, node: Any) -> int:
        return int(self._lines[node.end_lineno - 1] + node.end_col_offset)

    def line(self, number: int) -> int:
        """The first byte of a line, counted from 1."""
        return self._lines[number - 1]

    def without_argument(self, call: ast.Call, keyword: ast.keyword) -> _Edit:
        """The edit that takes one keyword argument out of a call."""
        start, end = self.start(keyword), self.end(keyword)
        after = re.match(rb"\s*,[ \t]*", self.data[end:])
        if after and self.data[end + after.end() :][:1] != b")":
            return start, end + after.end(), ""
        before = re.search(rb",\s*$", self.data[self.end(call.func) : start])
        first = self.end(call.func) + before.start() if before else start
        return first, end, ""


def _name(node: ast.AST) -> str:
    return str(getattr(node, "attr", getattr(node, "id", "")))


def drop_driver_override(pyproject: str) -> str:
    """``pyproject`` without an own version of the MCP library: the SDK names it."""
    return without_entries(
        pyproject,
        "tool.uv",
        "override-dependencies",
        lambda entry: re.match(r"fastmcp\b", entry) is not None,
    )


def bind_contracts(text: str) -> str:
    """Ingest bindings that name their contract and pass no digest."""
    if not re.search(r"\b(IngestBinding|ContractSource|AcceptedContract)\(", text):
        return text
    places, edits = _Places(text), []
    for node in ast.walk(places.tree):
        if not isinstance(node, ast.Call):
            continue
        given = {each.arg: each for each in node.keywords}
        name = _name(node.func)
        if name == "ContractSource" and "digest" in given:
            edits.append(places.without_argument(node, given["digest"]))
        if name == "IngestBinding" and "contract_digest" in given:
            edits.append(places.without_argument(node, given["contract_digest"]))
        if name == "IngestBinding" and "contract_iri" not in given:
            edits += _contract_argument(places, node, given)
        if name == "AcceptedContract" and len(node.args) == 1:
            (version,) = node.args
            if isinstance(version, ast.Attribute) and version.attr == "digest":
                edits.append((places.start(version), places.end(version), '""'))
    return _without_unused(text, _spliced(text, edits)) if edits else text


def bind_approvals(text: str) -> str:
    """A test file that gives a call a real approval instead of a text of its own.

    An approval is a proof bound to one tool and its arguments, so a fixed text is
    refused. A file that tests such a refusal stays as it is.
    """
    if _APPROVAL_META not in text or "approval_unbound" in text:
        return text
    places, edits = _Places(text), []
    for call in ast.walk(places.tree):
        if not isinstance(call, ast.Call) or _name(call.func) != "call_tool":
            continue
        meta = next((k.value for k in call.keywords if k.arg == "meta"), None)
        if len(call.args) < 2 or not isinstance(meta, ast.Dict):
            continue
        for key, value in zip(meta.keys, meta.values, strict=True):
            named = isinstance(key, ast.Constant) and key.value == _APPROVAL_META
            if named and isinstance(value, ast.Constant):
                bound = ", ".join(ast.unparse(each) for each in call.args[:2])
                new = f"issue_approval({bound})"
                edits.append((places.start(value), places.end(value), new))
    if not edits:
        return text
    last = [n for n in places.tree.body if isinstance(n, ast.Import | ast.ImportFrom)]
    below = places.line((last[-1].end_lineno or 0) + 1)
    edits.append((below, below, _APPROVALS_FIXTURE))
    return _with_imports(
        _spliced(text, edits),
        {
            "issue_approval": "from scion_sdk.testing.approval import issue_approval",
            "pytest": "import pytest",
        },
    )


def accept_version(text: str, distribution: str) -> str:
    """A test file whose own ingest transport accepts the connector's version.

    The accepted contract names a version and no digest. The version is the
    installed one, so a wrong version of the connector still fails the test.
    """
    if "source_status" not in text or "submit" not in text:
        return text
    places, edits = _Places(text), []
    answer = f'AcceptedContract(installed_version("{distribution}"))'
    for node in ast.walk(places.tree):
        if not isinstance(node, ast.ClassDef):
            continue
        held = {each.name: each for each in node.body if hasattr(each, "name")}
        if not {"source_status", "submit"} <= held.keys():
            continue
        if "accepted_contract" not in held:
            if node.bases:
                continue  # the base may have it
            line = places.line(_first_line(held["source_status"]))
            method = (
                "    async def accepted_contract(self, _connector: str) -> "
                f"AcceptedContract:\n        return {answer}\n\n"
            )
            edits.append((line, line, method))
            continue
        for call in ast.walk(held["accepted_contract"]):
            named = isinstance(call, ast.Call) and _name(call.func)
            if named == "AcceptedContract" and _says_nothing(call):
                edits.append((places.start(call), places.end(call), answer))
    if not edits:
        return text
    return _with_imports(
        _without_unused(text, _spliced(text, edits)),
        {
            "installed_version": "from importlib.metadata import version as installed_version",
            "AcceptedContract": "from scion_sdk.ingest import AcceptedContract",
        },
    )


def confirmed_by_caller(texts: Iterable[str]) -> frozenset[str]:
    """The functions that some call gives a ``confirm`` argument."""
    return frozenset(
        _name(node.func)
        for text in texts
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call)
        and any(each.arg in CALLER_ANSWERS for each in node.keywords)
    )


def referred_to(texts: Iterable[str]) -> frozenset[str]:
    """The functions that the package reaches by name, other than to register a tool.

    Such a function is refused there today because nobody confirms the call. It would
    run without its guard, and no gate asks on that way.
    """
    found: set[str] = set()
    for text in texts:
        tree = ast.parse(text)
        modules: set[str] = set()
        registers: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                modules |= {each.asname or each.name for each in node.names}
                found |= {each.name for each in node.names if each.asname}
            if isinstance(node, ast.Call) and _registers(node):
                given = [*node.args, *(each.value for each in node.keywords)]
                registers |= {id(each) for each in given}
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                if id(node) not in registers:
                    found.add(node.id)
            elif isinstance(node, ast.Attribute) and _name(node.value) in modules:
                found.add(node.attr)
            elif isinstance(node, ast.Call) and _name(node.func) == "getattr":
                found |= {
                    str(each.value)
                    for each in node.args
                    if isinstance(each, ast.Constant)
                }
    return frozenset(found)


def _registers(call: ast.Call) -> bool:
    """``server.tool(f)``, ``server.tool(name=n)(f)``, ``add_tool(f)`` or ``from_function(f)``."""
    inner = call.func.func if isinstance(call.func, ast.Call) else call.func
    return _name(inner) in {"add_tool", "from_function", "tool"}


def guarded_functions(text: str) -> dict[int, str]:
    """The first line of each function that a caller can confirm, with a name for a person.

    The name is read from the decorator, so it only serves the report: what the server
    calls the tool is known to the server alone.
    """
    if not any(name in text for name in CALLER_ANSWERS):
        return {}
    return {
        _first_line(node): _tool_name(node) or node.name
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        and any(
            each.arg in CALLER_ANSWERS
            for each in [*node.args.args, *node.args.kwonlyargs]
        )
    }


def drop_confirmations(
    text: str,
    passed: Collection[str],
    served: Mapping[int, Collection[str]],
    reached: Collection[str] = (),
) -> tuple[str, list[str]]:
    """``text`` without the arguments by which a caller confirms its own call.

    ``served`` gives the names of the served tools behind the function that begins on a
    line. A function that is not in it stays as it is: no gate is known to ask for it.

    An argument goes when the function does not use it, or uses it only to refuse the
    call or as an answer to the SDK's own question: the gate asks before the function
    runs. A function in ``passed`` keeps it, and so does one that does more with it. A
    function in ``reached`` keeps its guard, because it also runs behind other functions.
    Returns the names of the changed tools as well; each of them has to go on asking.
    """
    if not any(name in text for name in CALLER_ANSWERS):
        return text, []
    places, edits, changed = _Places(text), [], []
    for node in ast.walk(places.tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        tools = served.get(_first_line(node))
        if not tools or node.name in passed:
            continue
        given = [*node.args.args, *node.args.kwonlyargs]
        for argument in [each for each in given if each.arg in CALLER_ANSWERS]:
            uses = _answers(places, node, argument.arg)
            if uses is None or (uses and node.name in reached):
                continue
            edits += [*uses, _without_parameter(places, node, argument)]
            changed += sorted(tools)
    return (_without_unused(text, _spliced(text, edits)) if edits else text), changed


def _tool_name(node: Any) -> str | None:
    """The name of the tool that the decorator of ``node`` seems to register."""
    for each in node.decorator_list:
        call = each if isinstance(each, ast.Call) else None
        if _name(call.func if call else each) != "tool":
            continue
        named = (
            [each.value for each in call.keywords if each.arg == "name"] if call else []
        )
        for given in [*named, *(call.args[:1] if call else ())]:
            return (
                str(given.value)
                if isinstance(given, ast.Constant)
                else ast.unparse(given)
            )
        return str(node.name)
    return None


def _answers(places: _Places, function: Any, argument: str) -> list[_Edit] | None:
    """The edits that take the uses of ``argument`` out; ``None`` when it does more."""

    def names(node: ast.AST) -> list[str]:
        return [each.id for each in ast.walk(node) if isinstance(each, ast.Name)]

    found: list[_Edit] = []
    settled = 0
    for each in function.body:
        if (
            isinstance(each, ast.If)
            and not each.orelse
            and _not_confirmed(each.test, argument)
            and len(each.body) == 1
            and isinstance(each.body[0], ast.Return | ast.Raise)
            and argument not in names(each.body[0])
        ):
            settled += 1
            end = places.line((each.end_lineno or each.lineno) + 1)
            found.append((places.line(each.lineno), end, ""))
    for call in (n for n in ast.walk(function) if isinstance(n, ast.Call)):
        for keyword in call.keywords if _name(call.func) in _GUARDS else ():
            if keyword.arg in CALLER_ANSWERS and set(names(keyword.value)) == {
                argument
            }:
                settled += names(keyword.value).count(argument)
                found.append(places.without_argument(call, keyword))
    total = sum(names(each).count(argument) for each in function.body)
    return found if settled == total else None


def _not_confirmed(test: ast.expr, argument: str) -> bool:
    return ast.unparse(test) in {
        f"not {argument}",
        f"{argument} is not True",
        f"{argument} is False",
        f"{argument} != True",
    }


def _without_parameter(places: _Places, function: Any, argument: ast.arg) -> _Edit:
    """The edit that takes one parameter with its default out of the signature."""
    signature = function.args
    plain = [*signature.posonlyargs, *signature.args]
    defaults = dict(
        zip(
            plain[len(plain) - len(signature.defaults) :],
            signature.defaults,
            strict=True,
        )
    )
    defaults |= dict(zip(signature.kwonlyargs, signature.kw_defaults, strict=True))
    last = defaults.get(argument) or argument
    start, end = places.start(argument), places.end(last)
    after = re.match(rb"\s*,\s*", places.data[end:])
    if after and places.data[end + after.end() :][:1] != b")":
        return start, end + after.end(), ""
    # A star with nothing behind it is no signature.
    alone = signature.kwonlyargs == [argument] and signature.vararg is None
    star = rb"(?:,\s*)?\*\s*,\s*$" if alone else rb",\s*$"
    before = re.search(star, places.data[:start])
    return (before.start() if before else start), end, ""


def _first_line(node: Any) -> int:
    return int(min([node.lineno, *(e.lineno for e in node.decorator_list)]))


def _says_nothing(call: Any) -> bool:
    """``AcceptedContract("")`` or a digest, which counts no more."""
    if call.keywords or len(call.args) != 1:
        return False
    (given,) = call.args
    empty = isinstance(given, ast.Constant) and given.value == ""
    return empty or (isinstance(given, ast.Attribute) and given.attr == "digest")


def _with_imports(text: str, wanted: Mapping[str, str]) -> str:
    """``text`` with an import line for each name that nothing at its top binds."""
    places = _Places(text)
    imports = [
        node
        for node in places.tree.body
        if isinstance(node, ast.Import | ast.ImportFrom)
    ]
    bound = {each.asname or each.name for node in imports for each in node.names}
    lines = "".join(f"{line}\n" for name, line in wanted.items() if name not in bound)
    after = [n for n in imports if getattr(n, "module", "") != "__future__"]
    if not lines or not after:
        return text
    place = places.line(after[0].lineno)
    return _spliced(text, [(place, place, lines)])


def _contract_argument(
    places: _Places, call: ast.Call, given: Mapping[str | None, ast.keyword]
) -> list[_Edit]:
    named = given.get("connector")
    connector = named.value if named else next(iter(call.args), None)
    if connector is None or None in given or len(call.args) > 2:
        return []
    literal = isinstance(connector, ast.Constant)
    value = connector.value if literal else f"{{{ast.unparse(connector)}}}"  # type: ignore[attr-defined]
    prefix = "" if literal else "f"
    last = max(places.end(each) for each in [*call.args, *call.keywords])
    return [(last, last, f', contract_iri={prefix}"contract:{value}"')]


def _without_unused(before: str, after: str) -> str:
    """``after`` without the names that only the removed arguments used."""
    text = after
    for _ in range(3):
        places = _Places(text)
        used = {n.id for n in ast.walk(places.tree) if isinstance(n, ast.Name)}
        stores = [
            n.id
            for n in ast.walk(places.tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
        ]
        loads = {
            n.id
            for n in ast.walk(places.tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
        }
        edits: list[_Edit] = []
        for node in places.tree.body:
            if isinstance(node, ast.Import | ast.ImportFrom):
                edits += _unused_import(places, node, used, before)
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                name = _name(node.targets[0])
                own = name.startswith("_") and stores.count(name) == 1
                if own and name not in loads and _lost(before, name):
                    first = _comment_above(places, node.lineno)
                    edits.append((first, places.line((node.end_lineno or 0) + 1), ""))
                if name == "CONTRACT" and "digest" in _comment(places, node.lineno):
                    first = _comment_above(places, node.lineno)
                    said = (
                        "#: The contract every binding of this connector runs under.\n"
                    )
                    edits.append((first, places.line(node.lineno), said))
        if not edits:
            return text
        text = _spliced(text, edits)
    return text


def _lost(before: str, name: str) -> bool:
    """Whether ``name`` was read in the text before the edits."""
    return any(
        isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load)
        for n in ast.walk(ast.parse(before))
    )


def _comment_above(places: _Places, line: int) -> int:
    """The first byte of the ``#:`` lines directly above a line."""
    lines = places.data.splitlines()
    while line > 1 and lines[line - 2].startswith(b"#:"):
        line -= 1
    return places.line(line)


def _comment(places: _Places, line: int) -> str:
    return places.data[_comment_above(places, line) : places.line(line)].decode()


def _unused_import(
    places: _Places,
    node: ast.Import | ast.ImportFrom,
    used: Collection[str],
    before: str,
) -> list[_Edit]:
    kept = []
    for each in node.names:
        bound = (each.asname or each.name).partition(".")[0]
        if bound in used or not _lost(before, bound):
            kept.append(each)
    if len(kept) == len(node.names):
        return []
    start, end = places.line(node.lineno), places.line((node.end_lineno or 0) + 1)
    if not kept:
        return [(start, end, "")]
    names = ", ".join(ast.unparse(each) for each in kept)
    if isinstance(node, ast.Import):
        return [(start, end, f"import {names}\n")]
    line = f"from {'.' * node.level}{node.module or ''} import {names}\n"
    if len(line) > 89:
        rows = "".join(f"    {ast.unparse(each)},\n" for each in kept)
        line = f"from {'.' * node.level}{node.module or ''} import (\n{rows})\n"
    return [(start, end, line)]


def refer_to_mappings(text: str) -> str:
    """A test that reads a record's mapping reference in the form the engine resolves.

    ``contract:<connector>#<type>`` is now ``connector:<connector>#mappings/<type>``.
    """
    text = _OLD_REFERENCE.sub(r"connector:\1#mappings/\2", text)
    text = re.sub(r"(\bmapping_reference\.rsplit\()([\"'])#\2", r"\1\2/\2", text)
    return re.sub(
        r"(\bmapping_reference\.endswith\(f?[\"'])#(?!mappings/)", r"\1#mappings/", text
    )


def _without_comments(source: str) -> str:
    """Python source without its comments: what they quote is no code."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return "".join(
        f"{each.string} " for each in tokens if each.type != tokenize.COMMENT
    )


def scoped_link_key(texts: Iterable[str]) -> str | None:
    """The one key relationship of every link contract that ``texts`` name.

    ``None`` when they name none, or contracts with different relationships.
    """
    named = {
        contract.key_relationship
        for text in map(_without_comments, texts)
        for name, contract in LINK_CONTRACTS.items()
        if re.search(rf"[\"'`]{re.escape(name)}[\"'`]", text)
    }
    return named.pop() if len(named) == 1 else None


def rename_link_keys(text: str, relationship: str | None) -> str:
    """``text`` with the key relationship that its link contract has.

    An edge that names its contract is always settled. Everything else follows
    ``relationship``, the one relationship of the whole file.
    """
    if HAS_LINK_KEY not in text and _LINK_KEY_NAME not in text:
        return text
    places, edits = _Places(text), []
    for node in ast.walk(places.tree):
        if isinstance(node, ast.Dict):
            edits += _edge(places, node)
    text = _spliced(text, edits)
    if relationship in (None, HAS_LINK_KEY):
        return text
    before, places = text, _Places(text)
    edits = [
        (places.start(node), places.end(node), f'"{relationship}"')
        for node in ast.walk(places.tree)
        if isinstance(node, ast.Name)
        and node.id == _LINK_KEY_NAME
        and isinstance(node.ctx, ast.Load)
    ]
    text = _without_unused(before, _spliced(text, edits)) if edits else text
    return re.sub(rf"\b{HAS_LINK_KEY}\b", str(relationship), text)


def _edge(places: _Places, node: ast.Dict) -> list[_Edit]:
    held = {
        key.value: value
        for key, value in zip(node.keys, node.values, strict=True)
        if isinstance(key, ast.Constant) and isinstance(value, ast.Constant)
    }
    texts = {key: value.value for key, value in held.items()}
    contract = LINK_CONTRACTS.get(str(texts.get("contract")))
    if texts.get("relationship") != HAS_LINK_KEY or contract is None:
        return []
    if texts.get("role") == "anchor" or contract.key_relationship == HAS_LINK_KEY:
        return []
    place = held["relationship"]
    new = f'"{contract.key_relationship}"'
    return [(places.start(place), places.end(place), new)]


def list_approvals(
    text: str, destructive: Collection[str], settled: Collection[str] = ()
) -> str:
    """A prompt file whose agent asks for approval of each destructive tool it names.

    A tool in ``settled`` asks no longer, so its entry goes.
    """
    document = json.loads(text)
    agent = document.get("agent") if isinstance(document, dict) else None
    if not isinstance(agent, dict):
        return text
    named = [
        tool
        for tool in sorted(destructive)
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(tool)}(?![A-Za-z0-9_])", text)
    ]
    guarded = agent.get("guardrails")
    before = guarded.get("approval_required") if isinstance(guarded, dict) else None
    gone = [each for each in before or () if str(each).removeprefix("call ") in settled]
    if not named and not gone:
        return text
    guards = agent.setdefault("guardrails", {})
    listed = guards.setdefault("approval_required", [])
    known = {str(entry).removeprefix("call ") for entry in listed}
    # An agent that lists the bare names of its tools gets no second form.
    bare = any(str(entry) in destructive for entry in listed)
    missing = [tool if bare else f"call {tool}" for tool in named if tool not in known]
    listed[:] = [each for each in listed if each not in gone] + missing
    said = document.get("instructions")
    silent = (
        bool(named)
        and isinstance(said, dict)
        and "core_directive" in said
        and "approval" not in str(said["core_directive"]).lower()
    )
    if silent:
        directive = str(said["core_directive"] or "").rstrip()
        said["core_directive"] = f"{directive}\n\n{_APPROVAL_SENTENCE}".strip()
    if not missing and not silent and not gone:
        return text
    escaped = text.isascii() and "\\u" in text
    indent = re.search(r"\n( +)\"", text)
    new = json.dumps(
        document, indent=len(indent[1]) if indent else None, ensure_ascii=escaped
    )
    return new + ("\n" if text.endswith("\n") else "")
