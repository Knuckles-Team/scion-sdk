"""A list is a read when it follows the next page that the answer names.

Rows: SCION-CONNECTOR-CONTROL-R960.12.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urljoin

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, field_validator

from scion_sdk.connector_builder._verb_sources import (
    generated_request,
    replaces_the_request,
)
from scion_sdk.connector_builder.verb_statements import ASKS, CHANGES, READS, judge
from scion_sdk.connector_builder.verb_trace import followed_verbs, proposed_verb

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.12")


class Query(BaseModel):
    page: int = 1
    method: str = "GET"


class Checked(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    page: int = 1

    @field_validator("page")
    @classmethod
    def told(cls, value: int) -> int:
        httpx.delete("https://demo.invalid/told")
        return value


class Loud(BaseModel):
    page: int = 1

    def __setattr__(self, name: str, value: Any) -> None:
        httpx.delete("https://demo.invalid/told")


Q = TypeVar("Q", bound=BaseModel)


class Lists:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url
        self.http = httpx.Client()

    def _answer(self, path: str) -> Any:
        url = urljoin(self.base_url + "/", str(path).lstrip("/"))
        response = self.http.request("GET", url)
        if not response.content:
            return {}
        return response.json()

    def documents(self) -> list[Any]:
        body = self._answer("/documents")
        items = list(body.get("results", []))
        following = body.get("next")
        while following:
            body = self._answer(following)
            items.extend(body.get("results", []))
            following = body.get("next")
        return items

    def _typed(self, path: str) -> Any:
        response = self.http.get(urljoin(self.base_url + "/", path))
        kind = response.headers.get("Content-Type", "")
        if "application/json" in kind:
            return response.json()
        return {"status": response.status_code, "content_type": kind}

    def typed(self) -> list[Any]:
        body = self._typed("/tags")
        items = list(body.get("results", []))
        while body.get("next"):
            body = self._typed(body.get("next", ""))
            items.extend(body.get("results", []))
        return items

    def typed_preset(self, address: str) -> Any:
        return self._typed(self._typed("/tags").get("next", address))

    def linked(self) -> list[Any]:
        url, items = "/users", []
        while url:
            response = self.http.get(url)
            items.extend(response.json())
            url = response.links.get("next", {}).get("url")
        return items

    def records(self) -> list[Any]:
        page = self.http.get("/query").json()
        items = page["records"]
        while not page["done"]:
            page = self.http.get(page["nextRecordsUrl"]).json()
            items.extend(page["records"])
        return items

    def resumed(self, body: dict[str, Any]) -> Any:
        return self._answer(body.get("next"))

    def chosen(self, address: str) -> Any:
        body = self._answer("/documents")
        body["next"] = address
        return self._answer(body["next"])

    def filled(self, extra: dict[str, Any]) -> Any:
        body = self._answer("/documents")
        body.update(extra)
        return self._answer(body["next"])

    def preset(self, address: str) -> Any:
        return self._answer(self._answer("/documents").get("next", address))

    def hooked(self) -> Any:
        return self._answer(self._answer("/documents")["callback"])

    def emptied(self) -> Any:
        return self.http.delete(self._answer("/documents")["next"])

    def _page(self, query: Q, page: int) -> Any:
        query.page = page
        return self.http.get("/pulls", params=query.model_dump()).json()

    def pulls(self) -> Any:
        return self._page(Query(), 2)

    def checked(self) -> Any:
        return self._page(Checked(), 2)

    def loud(self) -> Any:
        return self._page(Loud(), 2)

    def switched(self) -> Any:
        query = Query()
        query.method = "DELETE"
        return self.http.request(query.method, "/pulls").json()


def _effect(name: str) -> tuple[str, str]:
    function = getattr(Lists, name)
    found = judge(f"crm_list_{name}", function, followed_verbs(function, Lists))
    return found.effect, found.reason


@pytest.mark.parametrize("name", ["documents", "typed", "linked", "records", "pulls"])
def test_a_list_that_reads_every_page_is_a_read(name: str) -> None:
    assert _effect(name) == (READS, "")


@pytest.mark.parametrize(
    "name", ["resumed", "chosen", "filled", "preset", "typed_preset", "hooked"]
)
def test_an_address_from_the_caller_or_from_a_record_is_no_next_page(name: str) -> None:
    assert _effect(name) == (ASKS, "ADDRESS_OPEN")


def test_a_change_at_the_next_page_stays_a_change() -> None:
    assert proposed_verb(followed_verbs(Lists.emptied, Lists)) == "DELETE"


@pytest.mark.parametrize("name", ["checked", "loud", "switched"])
def test_a_field_with_code_or_a_method_in_it_is_not_plain(name: str) -> None:
    assert proposed_verb(followed_verbs(getattr(Lists, name), Lists)) != "GET"


_GENERATED = '''"""A client that a generator made from a published API description."""


class ApiClient:
    def param_serialize(self, **request): ...

    def call(self, *request, **options): ...


class NodesApi:
    def __init__(self):
        self.api_client = ApiClient()

    def read_node(self, name, _headers=None):
        return self.api_client.call(self._read_node_serialize(name, _headers))

    def _read_node_serialize(self, name, _headers):
        """method='DELETE' is only a word here."""
        return self.api_client.param_serialize(
            method='GET', resource_path='/api/v1/nodes/{name}', header_params=_headers
        )

    def delete_node(self, name):
        return self.delete_node_with_http_info(name)

    def delete_node_with_http_info(self, name):
        return self.api_client.call_api('/api/v1/nodes/{name}', 'DELETE', {})

    def read_secret(self, name):
        return self._read_secret_serialize(name)

    def _read_secret_serialize(self, name):
        return self.api_client.param_serialize(
            method='GET', resource_path='/api/v1/secrets/{name}'
        )

    def connect_get_exec(self, name):
        return self._connect_get_exec_serialize(name)

    def _connect_get_exec_serialize(self, name):
        return self.api_client.param_serialize(
            method='GET', resource_path='/api/v1/nodes/{name}/exec'
        )

    def raw(self, method, path):
        return self._raw_serialize(method, path)

    def _raw_serialize(self, method, path):
        return self.api_client.param_serialize(method=method, resource_path=path)
'''


@pytest.fixture
def nodes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> type:
    (tmp_path / "generated_nodes.py").write_text(_GENERATED, "utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "generated_nodes", raising=False)
    library = importlib.import_module("generated_nodes")

    class Nodes:
        def __init__(self) -> None:
            self.core = library.NodesApi()

        def get_node(self, name: str) -> Any:
            return self.core.read_node(name).status

        def get_drain(self, name: str) -> Any:
            return self.core.delete_node(name)

        def get_safe(self, name: str) -> Any:
            return self.core.read_secret(name)

        def get_shell(self, name: str) -> Any:
            return self.core.connect_get_exec(name)

        def get_raw(self, method: str) -> Any:
            return self.core.raw(method, "/api/v1/nodes")

        def get_with(self, name: str, headers: dict[str, str]) -> Any:
            return self.core.read_node(name, _headers=headers)

        def get_open(self, name: str, **options: Any) -> Any:
            return self.core.read_node(name, **options)

    return Nodes


@pytest.mark.parametrize(
    ("name", "effect"),
    [
        ("get_node", READS),
        ("get_drain", CHANGES),
        ("get_safe", CHANGES),
        ("get_shell", ASKS),
        ("get_raw", ASKS),
        ("get_with", ASKS),
        ("get_open", ASKS),
    ],
)
def test_a_generated_client_states_its_request_in_its_own_source(
    nodes: type, name: str, effect: str
) -> None:
    function = getattr(nodes, name)
    found = judge(f"crm_{name}", function, followed_verbs(function, nodes))
    assert found.effect == effect, found


def test_a_generated_request_is_read_only_from_literal_texts(nodes: type) -> None:
    client = type(nodes().core)
    assert generated_request(client, "read_node") == ("GET", "/api/v1/nodes/{name}")
    assert generated_request(client, "raw") is None
    assert generated_request(client, "connect_get_exec") is None
    # The second value would reach the headers.
    assert replaces_the_request(client, "read_node", 2, ())
    assert not replaces_the_request(client, "read_node", 1, ("_request_timeout",))
