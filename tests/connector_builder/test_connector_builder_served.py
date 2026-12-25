"""What a generated connector does when it is served: paths, answers, refusals and its gates.

The generated client runs behind the client class the connector is served with,
over a mock transport.
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

import connector_builder_support
import httpx
import pytest
import yaml
from test_connector_builder_brief import CATALOG, WORKSPACE, _rest_brief

from scion_sdk.connector_builder import cli, scaffold_brief
from scion_sdk.exceptions import RefusalError
from scion_sdk.http.client import build_http_client
from scion_sdk.http.options import HttpClientOptions
from scion_sdk.http.retry import RetryPolicy


@pytest.fixture(autouse=True)
def _free_name_lookups(monkeypatch):
    """The two name lookups never reach the network in these offline tests."""
    monkeypatch.setattr(scaffold_brief, "_probe", lambda url: "free")


def _brief() -> dict[str, Any]:
    """A list answer, a guarded and a free path argument, a write and a key in a header."""
    brief = _rest_brief()
    brief["upstreams"][0] = {
        "prefix": "stock",
        "auth": "api_key",
        "key_header": "X-Stock-Key",
        "record": {"class": "BuoyStation", "parent": "Observation"},
        "operations": [
            {
                "name": "list_items",
                "method": "GET",
                "path": "/items",
                "summary": "List the items",
            },
            {
                "name": "get_object",
                "method": "GET",
                "path": "/objects/{entity}/{object_id}",
                "summary": "Read one object",
                "guards": [{"arg": "entity", "enum": ["products", "locations"]}],
            },
            {
                "name": "add_item",
                "method": "POST",
                "path": "/items",
                "summary": "Add one item",
                "body": ["name:string"],
            },
        ],
    }
    return brief


def _generate(tmp_path: Path) -> tuple[Path, str]:
    brief = tmp_path / "brief.yml"
    brief.write_text(yaml.safe_dump(_brief()), encoding="utf-8")
    fleet, _ = scaffold_brief.scaffold(
        brief, tmp_path / "out", catalog=CATALOG, workspace=WORKSPACE
    )
    return tmp_path / "out" / fleet, fleet.replace("-", "_")


@pytest.fixture
def generated(tmp_path, monkeypatch):
    """A client of the generated package over a provider that records each request."""
    repo, pkg = _generate(tmp_path)
    monkeypatch.syspath_prepend(str(repo))
    module = importlib.import_module(f"{pkg}.api_client")
    calls: list[httpx.Request] = []
    replies: list[httpx.Response] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return replies.pop(0) if replies else httpx.Response(200, json={})

    options = HttpClientOptions(
        base_url="https://provider.invalid",
        raise_on_status=True,
        retry=RetryPolicy(max_attempts=1),
    )
    http = build_http_client(options, transport=httpx.MockTransport(handler))
    yield module.StockApi(http), calls, replies
    for loaded in [m for m in sys.modules if m == pkg or m.startswith(f"{pkg}.")]:
        del sys.modules[loaded]


# spec: SCION-CONNECTOR-BUILDER-R051
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R051")
def test_a_path_argument_stays_one_segment(generated):
    client, calls, _ = generated
    client.get_object("products", "1?add=true#x y")
    assert calls[-1].url.raw_path == b"/objects/products/1%3Fadd%3Dtrue%23x%20y"
    for value in ("..", "../users", "%2e%2e"):
        with pytest.raises(RefusalError) as refused:
            client.get_object("products", value)
        assert refused.value.reason == "INVALID_ARGUMENT"
    assert len(calls) == 1
    client.get_object("products", "a/b%23")
    assert calls[-1].url.raw_path == b"/objects/products/a%2Fb%2523"


# spec: SCION-CONNECTOR-BUILDER-R052
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R052")
@pytest.mark.parametrize(
    "reply,expected",
    [
        (httpx.Response(200, json=[{"id": 1}]), {"result": [{"id": 1}]}),
        (httpx.Response(200, json=7), {"result": 7}),
        (httpx.Response(201, content=b""), {}),
        (httpx.Response(200, text="created"), {"result": "created"}),
        (httpx.Response(200, json={"id": 1}), {"id": 1}),
    ],
)
def test_every_answer_of_a_sent_write_is_a_result(generated, reply, expected):
    client, calls, replies = generated
    replies.append(reply)
    assert client.add_item(name="x") == expected
    assert len(calls) == 1


# spec: SCION-CONNECTOR-BUILDER-R052.1
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R052.1")
@pytest.mark.parametrize(
    "body,kind",
    [
        ("<html>sign in</html>", "text/html; charset=utf-8"),
        ("<eSearchResult/>", "text/xml"),
        ("<page/>", None),
        ("{cut off", "application/json"),
    ],
)
def test_a_read_that_is_no_json_names_the_type_it_received(generated, body, kind):
    """A page or a markup document is never served as the data that was asked for."""
    client, calls, replies = generated
    headers = {"content-type": kind} if kind else {}
    replies.append(httpx.Response(200, content=body.encode(), headers=headers))
    with pytest.raises(RefusalError) as refused:
        client.list_items()
    assert refused.value.reason == "UNREADABLE_ANSWER"
    named = kind.partition(";")[0] if kind else "no content type"
    assert named in str(refused.value)
    assert body not in str(refused.value)
    assert calls[-1].headers["accept"].startswith("application/json")


@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R052.1")
def test_a_sent_write_and_a_plain_text_are_no_unreadable_answer(generated):
    client, _, replies = generated
    page = {"content": b"<html>ok</html>", "headers": {"content-type": "text/html"}}
    replies += [httpx.Response(200, **page), httpx.Response(200, text="4.2.0")]
    assert client.add_item(name="x") == {"result": "<html>ok</html>"}
    assert client.list_items() == {"result": "4.2.0"}


@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R052.1")
def test_an_address_that_is_gone_is_named_with_its_status(generated):
    client, _, replies = generated
    replies.append(httpx.Response(410))
    with pytest.raises(RefusalError, match="answered 410"):
        client.list_items()


# spec: SCION-CONNECTOR-BUILDER-R053
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R053")
@pytest.mark.parametrize(
    "status,code",
    [
        (400, "INVALID_ARGUMENT"),
        (401, "AUTH_FAILED"),
        (403, "AUTH_FAILED"),
        (404, "NOT_FOUND"),
        (409, "CONFLICT"),
        (412, "CONFLICT"),
        (422, "INVALID_ARGUMENT"),
        (429, "RATE_LIMITED"),
        (500, "UPSTREAM_UNAVAILABLE"),
    ],
)
def test_the_served_client_produces_the_declared_refusals(generated, status, code):
    client, _, replies = generated
    replies.append(httpx.Response(status))
    with pytest.raises(RefusalError) as refused:
        client.list_items()
    assert refused.value.reason == code


# spec: SCION-CONNECTOR-BUILDER-R055
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R055")
def test_an_api_key_is_declared_in_its_header(tmp_path):
    repo, pkg = _generate(tmp_path)
    auth = (repo / pkg / "auth.py").read_text(encoding="utf-8")
    assert 'header="X-Stock-Key"' in auth
    assert "query=" not in auth


@pytest.fixture(scope="module")
def checked(tmp_path_factory):
    """A generated repository, the interpreter that holds it and a folder for copies."""
    pytest.importorskip("pipelines_hooks")
    base = tmp_path_factory.mktemp("checked")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(scaffold_brief, "_probe", lambda url: "free")
        repo, _ = _generate(base)
    python = connector_builder_support.install_connector(repo, base / "env")
    return repo, python, base


# spec: SCION-CONNECTOR-BUILDER-R054
@pytest.mark.spec("SCION-CONNECTOR-BUILDER-R054")
@pytest.mark.parametrize("part", ["tests", "gates", "check", "broken"])
def test_a_generated_connector_passes_check_and_its_gates(checked, part):
    """The generated repository is green as a whole: its tests, the effect gate and `check`."""
    repo, python, base = checked
    if part == "tests":
        connector_builder_support.assert_own_tests(python, repo)
    elif part == "gates":
        connector_builder_support.assert_gates(python, repo, base)
    elif part == "check":
        assert cli.check_commands(repo, python) == []
    else:
        broken = repo / "tests" / "test_broken.py"
        broken.write_text("def test_broken():\n    assert False\n", encoding="utf-8")
        try:
            failed = cli.check_commands(repo, python)
        finally:
            broken.unlink()
        assert [name for name, _ in failed] == ["tests"], json.dumps(failed)
