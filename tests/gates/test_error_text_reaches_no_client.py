"""No text of an exception goes into a client answer except through one module."""

from __future__ import annotations

import ast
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
    }
)  # fmt: skip
#: What serves a function: its return value is an answer.
SERVES = frozenset({"tool", "resource", "prompt", "custom_route"})
#: What makes the text of an exception safe, or reads none of it: the shared
#: function, the redaction of tool answers and the closed faults of arguments.
SAFE = frozenset(
    {"client_text", "sanitize_tool_response", "_faults"}
    | {"type", "isinstance", "len", "bool"}
)
TEXT = frozenset({"args", "message", "detail", "__cause__", "__context__", "error"})


def _called(node: ast.Call) -> str:
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _holds(node: ast.AST | None, tainted: set[str]) -> bool:
    """Whether the value of ``node`` can hold the text of a tainted exception."""
    if node is None:
        return False
    if isinstance(node, ast.Name):
        return node.id in tainted
    if isinstance(node, ast.Attribute):
        return node.attr in TEXT and _holds(node.value, tainted)
    if isinstance(node, ast.Call):
        if _called(node) in SAFE | {"getattr"}:
            return False
        parts = [*node.args, *(k.value for k in node.keywords)]
        if isinstance(node.func, ast.Attribute):
            parts.append(node.func.value)
        return any(_holds(part, tainted) for part in parts)
    if isinstance(node, ast.Compare):
        return False
    if isinstance(node, ast.IfExp):
        return _holds(node.body, tainted) or _holds(node.orelse, tainted)
    return any(_holds(child, tainted) for child in ast.iter_child_nodes(node))


def _is_error(annotation: ast.expr | None) -> bool:
    text = "" if annotation is None else ast.unparse(annotation)
    return any(
        part.strip().endswith(("Error", "Exception")) for part in text.split("|")
    )


def findings(source: str) -> list[int]:
    """Lines where the text of an exception becomes part of an answer."""
    found: set[int] = set()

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
        elif isinstance(node, ast.Assign) and _holds(node.value, tainted):
            names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            tainted |= names
            if any(getattr(t, "attr", "") == "instructions" for t in node.targets):
                found.add(node.lineno)
        elif isinstance(node, ast.Call) and _called(node) in ANSWERS:
            parts = [*node.args, *(k.value for k in node.keywords)]
            if any(_holds(part, tainted) for part in parts):
                found.add(node.lineno)
        elif isinstance(node, ast.Return) and served and _holds(node.value, tainted):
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
    leaks = [
        f"{path.relative_to(ROOT)}:{line}"
        for path in files
        for line in findings(path.read_text(encoding="utf-8"))
    ]
    assert leaks == []
