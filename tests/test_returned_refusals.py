"""An answer that says it was refused has the error mark (SCION-CONNECTOR-CONTROL-R967.1)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastmcp import Client, FastMCP
from pydantic import BaseModel

from scion_sdk.adapters.paper_models import ProviderReport
from scion_sdk.adapters.platform_models import PlatformResult
from scion_sdk.adapters.workspace_models import WorkspaceOutcome
from scion_sdk.mcp.call_context import ToolContextMiddleware
from scion_sdk.mcp.returned_refusals import marked
from scion_sdk.testing import returned_errors as module
from scion_sdk.testing.returned_errors import returned_errors
from scion_sdk.vendor_extractors.enterprise_contract import EnterpriseResult

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R967.1")

READ = {"read_only_hint": True}


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"refused": True, "code": "SCOPE_NOT_ALLOWED"}, "SCOPE_NOT_ALLOWED"),
        (
            {"refused": True, "code": "SCM_EVENT_UNKNOWN", "reason": "x y"},
            "SCM_EVENT_UNKNOWN",
        ),
        ({"outcome": "refused", "reason": "policy_denied"}, "policy_denied"),
        (
            {"result": {"outcome": "refused", "reason": "policy_denied"}},
            "policy_denied",
        ),
        ({"failed": True, "code": "UPSTREAM_ERROR"}, "UPSTREAM_ERROR"),
        ({"outcome": "failed", "reason": "backend_failed"}, "backend_failed"),
        # A sentence is no code, and a promise of the gate is not for a tool to give.
        ({"refused": True, "code": "key abc-123 is wrong"}, "refused"),
        ({"refused": True, "code": "approval_required"}, "refused"),
        ({"refused": True}, "refused"),
        # A code beside ``refused`` is a refusal, whatever else it says.
        ({"refused": True, "code": "TOO_LATE", "id": 7}, "TOO_LATE"),
        (
            {"refused": True, "code": "BAD_FIELD", "field": "a", "stage": "x"},
            "BAD_FIELD",
        ),
        (
            {"failed": True, "code": "UPSTREAM_ERROR", "effect": "unknown"},
            "UPSTREAM_ERROR",
        ),
        ({"outcome": "refused", "reason": "denied", "status": 403}, "denied"),
        # Data that only has such a field.
        ({"refused": True, "code": 7, "id": 7}, None),
        ({"outcome": "refused", "id": 7}, None),
        ({"refused": False}, None),
        ({"failed": True, "id": 7}, None),
        ({"id": 7, "refused": True, "reason": "too late"}, None),
        ({"outcome": "failed", "reason": "no_stock", "order": 7}, None),
        ({"items": [{"refused": True}]}, None),
    ],
)
async def test_a_returned_refusal_has_the_error_mark_on_the_wire(
    answer: dict[str, Any], reason: str | None
) -> None:
    server: FastMCP[Any] = FastMCP("refusals")
    server.add_middleware(ToolContextMiddleware(connector_id="refusals"))

    @server.tool(annotations=READ)
    def ask() -> dict[str, Any]:
        return answer

    async with Client(server) as client:
        got = await client.call_tool("ask", {}, raise_on_error=False)
    assert got.is_error is (reason is not None)
    assert got.structured_content == answer
    assert (got.meta or {}).get("reason") == reason


async def test_a_refusal_as_json_text_has_the_error_mark() -> None:
    server: FastMCP[Any] = FastMCP("refusals")
    server.add_middleware(ToolContextMiddleware(connector_id="refusals"))

    @server.tool(annotations=READ)
    def ask() -> str:
        return '{"refused": true, "code": "SCOPE_NOT_ALLOWED"}'

    @server.tool(annotations=READ, output_schema=None)
    def record() -> str:
        return '{"refused": true, "invoice": 7}'

    async with Client(server) as client:
        got = await client.call_tool("ask", {}, raise_on_error=False)
        data = await client.call_tool("record", {}, raise_on_error=False)
    assert got.is_error is True
    assert (got.meta or {}).get("reason") == "SCOPE_NOT_ALLOWED"
    assert data.is_error is False


_DIGEST = "sha256:" + "a" * 64
_ENTERPRISE = {
    "request_id": "r",
    "tenant": "t",
    "company_id": "c",
    "connector": "erp",
    "contract_revision": "v1",
    "operation": "create_invoice",
}


@pytest.mark.parametrize(
    ("kind", "said", "reason"),
    [
        (EnterpriseResult, {**_ENTERPRISE, "outcome": "refused"}, "unauthorized"),
        (
            EnterpriseResult,
            {**_ENTERPRISE, "outcome": "failed", "operation_digest": _DIGEST},
            "effect_unknown",
        ),
        (PlatformResult, {"request_id": "r", "outcome": "refused"}, "unauthorized"),
        (ProviderReport, {"provider_id": "p", "outcome": "failed"}, "provider_error"),
        (WorkspaceOutcome, {"outcome": "failed", "elapsed_seconds": 0}, "changed"),
    ],
)
def test_each_result_type_of_this_package_keeps_the_mark(
    kind: type[BaseModel], said: dict[str, Any], reason: str
) -> None:
    whole = kind.model_construct(**said, reason=reason).model_dump(mode="json")
    answer = SimpleNamespace(
        structured_content={**{name: None for name in kind.model_fields}, **whole},
        is_error=False,
        meta=None,
        model_copy=lambda update: SimpleNamespace(**update),
    )
    got = marked(answer, ())
    assert got.is_error is True and got.meta["reason"] == reason
    fine = SimpleNamespace(
        structured_content={**answer.structured_content, "outcome": "ok"},
        is_error=False,
    )
    assert marked(fine, ()) is fine


def test_an_answer_without_an_object_or_with_the_mark_stays_as_it_is() -> None:
    for result in (
        SimpleNamespace(structured_content=None, is_error=False),
        SimpleNamespace(structured_content={"refused": True}, is_error=True),
    ):
        assert marked(result, ()) is result


def test_the_check_names_each_tool_that_returns_only_an_error(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = """
def helper(x):
    return {"error": x}

def unused(x):
    return {"error": x}

@mcp.tool()
async def one():
    def inner():
        return {"error": "inside"}
    return {"error": "no"}

@mcp.tool
def two():
    return helper(1)

@mcp.tool
def three():
    return {"error": None, "items": []}
"""
    path = tmp_path / "tools.py"
    path.write_text(source, encoding="utf-8")
    loaded = SimpleNamespace(__name__="demo.tools", __file__=str(path))
    monkeypatch.setattr(module, "_import_package", lambda package: ([loaded], []))
    lines = [
        number
        for number, line in enumerate(source.split("\n"), 1)
        if line in ('    return {"error": x}', '    return {"error": "no"}')
    ]
    found = returned_errors(SimpleNamespace(package="demo"))  # type: ignore[arg-type]
    assert found == [f"demo.tools:{lines[0]}", f"demo.tools:{lines[2]}"]
