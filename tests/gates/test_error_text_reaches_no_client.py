"""No text of an exception goes into a client answer except through one module."""

from __future__ import annotations

import ast
from collections.abc import Iterable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "scion_sdk"
#: What builds an answer: framework errors, HTTP replies, tool and resource content.
ANSWERS = frozenset(
    {
        "ErrorData", "FastMCPError", "HTMLResponse", "JSONResponse", "MCPError",
        "PlainTextResponse", "PromptError", "PromptResult", "ResourceError",
        "ResourceResult", "Response", "TextContent", "TextResource", "ToolError",
        "ToolResult", "_error_reply",
        # Refusals whose message reaches the client as it is written.
        "PermissionError", "RefusalError", "WrittenForClient",
    }
)  # fmt: skip
#: What serves a function: its return value is an answer.
SERVES = frozenset({"tool", "resource", "prompt", "custom_route"})
#: What makes the text of an exception safe, or reads none of it.
SAFE = frozenset({"client_text", "type", "isinstance", "len", "bool"})
#: Safe only where the answer of a tool is made: the redaction of its words, and
#: the closed faults and refusal codes of its arguments and calls.
SAFE_FOR_TOOLS = {
    "mcp/argument_errors.py": frozenset({"_faults", "_reason"}),
    "mcp/call_context.py": frozenset({"sanitize_tool_response", "_reason_of"}),
    "mcp/middleware.py": frozenset({"sanitize_tool_response"}),
    "mcp/secret_redaction.py": frozenset({"sanitize_tool_response"}),
}
#: The closed words of an error; every other attribute counts as its text.
CLOSED = frozenset({"code", "reason"})
#: What reads the error that is being handled without naming it.
CURRENT = frozenset({"format_exc", "format_exception", "exc_info", "exception"})


def _called(node: ast.Call) -> str:
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _constant(node: ast.expr) -> object:
    return node.value if isinstance(node, ast.Constant) else None


def _holds(node: ast.AST | None, tainted: set[str], safe: frozenset[str]) -> bool:
    """Whether the value of ``node`` can hold the text of a tainted exception."""
    if node is None:
        return False
    if isinstance(node, ast.Name):
        return node.id in tainted
    if isinstance(node, ast.Attribute):
        return node.attr not in CLOSED and _holds(node.value, tainted, safe)
    if isinstance(node, ast.Call):
        name = _called(node)
        if name in safe:
            return False
        if name in CURRENT and ast.unparse(node.func).startswith(
            ("traceback.", "sys.", "format_exc")
        ):
            return True
        if name == "getattr" and {_constant(a) for a in node.args[1:2]} & CLOSED:
            return False
        parts = [*node.args, *(k.value for k in node.keywords)]
        if isinstance(node.func, ast.Attribute):
            parts.append(node.func.value)
        return any(_holds(part, tainted, safe) for part in parts)
    if isinstance(node, ast.Compare):
        return False
    if isinstance(node, ast.IfExp):
        return any(_holds(branch, tainted, safe) for branch in (node.body, node.orelse))
    return any(_holds(child, tainted, safe) for child in ast.iter_child_nodes(node))


def _is_error(annotation: ast.expr | None) -> bool:
    text = "" if annotation is None else ast.unparse(annotation)
    return any(
        part.strip().endswith(("Error", "Exception")) for part in text.split("|")
    )


def answers_of(trees: Iterable[ast.Module]) -> frozenset[str]:
    """``ANSWERS`` and every class of the SDK that derives from one of them."""
    bases = {
        node.name: {ast.unparse(base).rpartition(".")[2] for base in node.bases}
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    }
    known = set(ANSWERS)
    while more := {name for name, of in bases.items() if of & known} - known:
        known |= more
    return frozenset(known)


def findings(
    source: str, path: str = "", answers: frozenset[str] = ANSWERS
) -> list[int]:
    """Lines where the text of an exception becomes part of an answer."""
    found: set[int] = set()
    safe = SAFE | SAFE_FOR_TOOLS.get(path, frozenset())

    def visit(node: ast.AST, tainted: set[str], served: bool) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
            tainted = tainted | {a.arg for a in args if _is_error(a.annotation)}
            served = any(
                isinstance(d, ast.Call) and _called(d) in SERVES
                for d in node.decorator_list
            )
        elif isinstance(node, ast.ExceptHandler) and node.name:
            tainted = tainted | {node.name}
        elif isinstance(node, ast.Assign) and _holds(node.value, tainted, safe):
            names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            tainted |= names
            if any(getattr(t, "attr", "") == "instructions" for t in node.targets):
                found.add(node.lineno)
        elif isinstance(node, ast.Call) and _called(node) in answers:
            parts = [*node.args, *(k.value for k in node.keywords)]
            if any(_holds(part, tainted, safe) for part in parts):
                found.add(node.lineno)
        elif (
            isinstance(node, ast.Return)
            and served
            and _holds(node.value, tainted, safe)
        ):
            found.add(node.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child, tainted, served)

    visit(ast.parse(source), set(), False)
    return sorted(found)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.12")
@pytest.mark.parametrize(
    ("body", "refused"),
    [
        ("raise ToolError(str(exc))", True),
        ("raise ResourceError(f'failed: {exc}') from None", True),
        ("text = repr(exc)\n        return JSONResponse({'error': text})", True),
        ("return exc.args[0]", True),
        ("server.instructions = f'broken: {exc}'", True),
        ("raise MCPError(1, wording(exc))", True),
        ("raise ToolError(client_text(exc))", False),
        ("raise ToolError(exc.code)", False),
        ("raise ToolError('fixed') from exc", False),
        ("return {'error': type(exc).__name__}", False),
        ("raise ToolError(sanitize_tool_response(str(exc)))", True),
        ("raise ToolError(exc.strerror)", True),
        ("raise ToolError(getattr(exc, 'args')[0])", True),
        ("raise ToolError(getattr(exc, name))", True),
        ("raise ToolError(getattr(exc, 'code', ''))", False),
        ("return traceback.format_exc()", True),
        ("raise RefusalError('FAILED', str(exc))", True),
        ("raise WrittenForClient(f'{exc}')", True),
        ("raise PermissionError(str(exc))", True),
        ("log.error('%s', exc)", False),
    ],
)
def test_the_rule_tells_a_leak_from_a_safe_answer(body: str, refused: bool) -> None:
    source = (
        "@mcp.tool()\ndef served():\n    try:\n        work()\n"
        f"    except ValueError as exc:\n        {body}\n"
    )
    assert bool(findings(source)) is refused


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R999.12")
def test_no_exception_text_goes_into_an_answer() -> None:
    files = [*ROOT.rglob("*.py"), *ROOT.rglob("*.py.tmpl")]
    assert len(files) > 900
    sources = {
        path.relative_to(ROOT).as_posix(): path.read_text(encoding="utf-8")
        for path in files
    }
    answers = answers_of(ast.parse(source) for source in sources.values())
    assert "ExchangeInputError" in answers
    leaks = [
        f"{path}:{line}"
        for path, source in sources.items()
        for line in findings(source, path, answers)
    ]
    assert leaks == []
