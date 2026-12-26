"""A tool that runs without a question shows no field of a secret (R960.26)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastmcp import FastMCP
from pydantic import BaseModel

from scion_sdk.mcp.secret_redaction import Redacted
from scion_sdk.privacy import sanitize_tool_response
from scion_sdk.testing.secret_answers import (
    KEY_HOLDER_OPEN,
    SECRET_IN_READ,
    answer_fields,
    open_answers,
    published_answers,
    secret_answers,
    stated_requests,
    unknown_answers,
)

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.26")
READ = {"readOnlyHint": True, "destructiveHint": False}
ASKS = {"readOnlyHint": False, "destructiveHint": True}


class Trial(BaseModel):
    product: str
    key_value: str


class Page(BaseModel):
    trials: list[Trial]
    has_password: bool
    token_count: int
    next_token: str | None


class Named(BaseModel):
    product: str
    password: bool
    secret: Redacted[str]


def _trials() -> Page:
    """List the trials."""
    raise NotImplementedError


def _named() -> Named:
    """List the names."""
    raise NotImplementedError


def _raw() -> dict[str, Any]:
    """List the records."""
    raise NotImplementedError


async def _served(**tools: tuple[Any, dict[str, bool]]) -> list[Any]:
    mcp: FastMCP[Any] = FastMCP("demo")
    for name, (function, hints) in tools.items():
        effect = "read" if hints["readOnlyHint"] else "destructive"
        mcp.tool(name=name, annotations=hints, meta={"effect": effect})(function)
    return list(await mcp.list_tools())


async def test_a_harmless_name_does_not_hide_the_secret_in_the_answer() -> None:
    tools = await _served(list_trials=(_trials, READ), list_names=(_named, READ))
    assert secret_answers(tools) == [f"{SECRET_IN_READ} list_trials: key_value"]


async def test_an_open_record_that_holds_keys_does_not_pass() -> None:
    names = ("demo_get_preference", "demo_get_job_template", "demo_webhooks_getentry")
    tools = await _served(**{name: (_raw, READ) for name in (*names, "demo_get_job")})
    assert secret_answers(tools) == [
        f"{KEY_HOLDER_OPEN} demo_get_job_template: job_template",
        f"{KEY_HOLDER_OPEN} demo_get_preference: preference",
        f"{KEY_HOLDER_OPEN} demo_webhooks_getentry: webhooks",
    ]
    asking = await _served(**{name: (_raw, ASKS) for name in names})
    assert secret_answers(asking) == []
    closed = await _served(demo_get_preference=(_named, READ))
    assert secret_answers(closed) == []


def _create(name: str, host_config_key: str) -> dict[str, Any]:
    """Create a job."""
    raise NotImplementedError


async def test_an_open_answer_of_a_system_with_keys_is_counted() -> None:
    tools = await _served(
        create_job=(_create, ASKS), get_job=(_raw, READ), get_host=(_raw, READ)
    )
    requests = {
        "create_job": [("POST", "/v2/jobs/")],
        "get_job": [("GET", "/v2/jobs/{id}")],
        "get_host": [("GET", "/v2/hosts")],
    }
    assert open_answers(tools, requests) == {
        "get_job": "v2/jobs: host_config_key",
        "get_host": "system",
    }
    assert open_answers(tools[1:], requests) == {}


async def test_a_tool_that_asks_may_show_it_and_a_raw_answer_is_counted() -> None:
    tools = await _served(list_trials=(_trials, ASKS), list_raw=(_raw, READ))
    assert secret_answers(tools) == []
    assert unknown_answers(tools) == ["list_raw"]


def _description(root: Path, name: str, text: str) -> None:
    root.mkdir(exist_ok=True)
    (root / name).write_text(text, encoding="utf-8")


API = {
    "openapi": "3.1.0",
    "paths": {
        "/v1/trials/{id}": {
            "parameters": [],
            "get": {
                "responses": {
                    "200": {"$ref": "#/components/responses/Trial"},
                    "400": {
                        "content": {
                            "application/json": {
                                "schema": {"properties": {"password": {}}}
                            }
                        }
                    },
                }
            },
        },
        "/trials/{id}": {"get": {"responses": {"200": {"description": "none"}}}},
    },
    "components": {
        "responses": {
            "Trial": {
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/Trial"}
                    }
                }
            }
        },
        "schemas": {
            "Trial": {
                "properties": {
                    "client_secret": {"$ref": "#/components/schemas/Text"},
                    "credentials": {"$ref": "#/components/schemas/Trial"},
                    "parent": {"$ref": "#/components/schemas/Trial"},
                },
                "type": "object",
            },
            "Text": {"type": ["string", "null"]},
        },
    },
}


@pytest.mark.parametrize("form", ["json", "yaml"])
async def test_the_shipped_description_tells_what_a_raw_answer_holds(
    tmp_path: Path, form: str
) -> None:
    import yaml

    text = json.dumps(API) if form == "json" else yaml.safe_dump(API, sort_keys=False)
    _description(tmp_path / "specs", f"api.{form}", text)
    _description(tmp_path / "specs", "broken.json", '{"paths": ')
    _description(tmp_path / "specs", "other.yml", "a: 1\npaths: [1]\n")
    published = published_answers(tmp_path)
    tools = await _served(get_trial=(_raw, READ), get_other=(_raw, READ))
    requests = {
        "get_trial": [("GET", "{self.base_url}/v1/trials/{trial_id}?full={full}")],
        "get_other": [("GET", "/other")],
    }
    assert secret_answers(tools, requests, published) == [
        "SECRET_IN_READ get_trial: client_secret"
    ]
    assert unknown_answers(tools, requests, published) == ["get_other"]


@pytest.mark.parametrize(
    ("field", "holds"),
    [
        ({"type": "string"}, True),
        ({}, True),
        ({"type": "array", "items": {"type": "string"}}, True),
        ({"anyOf": [{"type": "string"}, {"type": "null"}]}, True),
        ({"$ref": "#/$defs/Lost"}, True),
        ({"type": "boolean"}, False),
        ({"anyOf": [{"type": "integer"}, {"type": "null"}]}, False),
        ({"type": "string", "x-redacted": True}, False),
        ({"type": "object"}, False),
    ],
)
def test_only_a_field_that_can_hold_a_text_counts(field: Any, holds: bool) -> None:
    assert answer_fields({"properties": {"password": field}}) == {"password": holds}


def test_the_server_masks_what_the_check_names() -> None:
    answer = {"trials": [{"product": "a", "key_value": "demo-value"}]}
    assert "demo-value" not in str(sanitize_tool_response(answer))
    kept = {"key_value": {"left": 1}, "value_key": "left"}
    assert sanitize_tool_response(kept) == kept


async def test_the_description_is_found_by_the_name_of_the_operation(
    tmp_path: Path,
) -> None:
    api = json.loads(json.dumps(API))
    api["paths"]["/v1/trials/{id}"]["get"]["operationId"] = "getTrialById"
    _description(tmp_path / "specs", "api.json", json.dumps(api))
    published = published_answers(tmp_path)
    tools = await _served(
        demo_get_trial_by_id=(_raw, READ), demo_get_trial_names=(_named, READ)
    )
    requests = {
        "demo_get_trial_by_id": [("GET", "")],
        "demo_get_trial_names": [("GET", "/v1/trials/{id}")],
    }
    # The second tool gives named fields only, whatever its system sends.
    assert secret_answers(tools, requests, published) == [
        "SECRET_IN_READ demo_get_trial_by_id: client_secret"
    ]
    assert unknown_answers(tools, requests, published) == []


async def test_the_text_of_a_tool_states_its_request() -> None:
    def read_one() -> dict[str, Any]:
        """Read one. ``GET /v1/trials/{id}``: it sends nothing else."""
        raise NotImplementedError

    tools = await _served(read_one=(read_one, READ), other=(_raw, READ))
    assert stated_requests(tools) == {
        "read_one": [("GET", "/v1/trials/{id}")],
        "other": [],
    }
