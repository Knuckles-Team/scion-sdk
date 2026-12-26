"""What a GET hides: an address of the caller, a special method, another HTTP method.

spec: SCION-CONNECTOR-CONTROL-R960.8, SCION-CONNECTOR-CONTROL-R960.12
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import requests
from pydantic import BaseModel

from scion_sdk.connector_builder.verb_statements import ASKS, READS, judge
from scion_sdk.connector_builder.verb_trace import _passes_on, followed_verbs

DEFAULT_BASE = "https://api.example.com"


def _judged(owner: type, name: str) -> Any:
    function = getattr(owner, name)
    return judge(name, function, followed_verbs(function, owner))


class Addresses:
    def __init__(self, base: str = DEFAULT_BASE) -> None:
        self.base = base
        self.http = httpx.Client()

    def _get(self, base: str, path: str) -> Any:
        return self.http.get(f"{base}{path}").json()

    def _url(self, path: str) -> str:
        return f"{self.base.rstrip('/')}/{path}"

    # The client's own settings say where the request goes.
    def own_base(self, item_id: str) -> Any:
        base = self.base
        return self.http.get(f"{base}/items/{item_id}").json()

    def own_helper(self, item_id: str) -> Any:
        return self._get(self.base, f"/items/{item_id}")

    def own_method(self, item_id: str) -> Any:
        return self.http.get(self._url(f"items/{item_id}")).json()

    def own_query(self, search: str) -> Any:
        return self.http.get(f"{self.base}/find?q={search}").json()

    def own_constant(self, item_id: str) -> Any:
        return self.http.get(f"{DEFAULT_BASE}/items/{item_id}").json()

    def relative(self, item_id: str) -> Any:
        return self.http.get(f"/items/{item_id}").json()

    # The caller says it.
    def whole_base(self, base: str) -> Any:
        return self.http.get(f"{base}/discover.json").json()

    def host(self, host: str) -> Any:
        return self.http.get(f"https://{host}/discover.json").json()

    def optional_base(self, base: str | None = None) -> Any:
        chosen = (base or self.base).rstrip("/")
        return self.http.get(f"{chosen}/discover.json").json()

    def through_a_helper(self, base: str) -> Any:
        return self._get(str(base), "/discover.json")

    def default_base(self, base: str = DEFAULT_BASE) -> Any:
        return self.http.get(f"{base}/discover.json").json()

    def joined(self, base: str) -> Any:
        return self.http.get(base + "/discover.json").json()

    def out_of_a_table(self, device: dict[str, Any]) -> Any:
        return self.http.get(f"http://{device['ip']}/discover.json").json()

    def subdomain(self, tenant: str) -> Any:
        return self.http.get(f"https://{tenant}.example.com/items").json()

    def own_client(self, base: str) -> Any:
        return httpx.Client(base_url=base).get("/discover.json").json()

    def own_client_for_a_host(self, host: str) -> Any:
        with httpx.Client(base_url=f"https://{host}") as client:
            return client.get("/discover.json").json()

    def later_base(self, base: str) -> Any:
        self.http.base_url = base  # type: ignore[assignment]
        return self.http.get("/discover.json").json()

    def after_the_base(self, rest: str) -> Any:
        return self.http.get(f"{self.base}{rest}").json()


@pytest.mark.parametrize(
    "name",
    [
        "own_base",
        "own_helper",
        "own_method",
        "own_query",
        "own_constant",
        "relative",
    ],
)
def test_an_address_of_the_client_stays_a_read(name: str) -> None:
    found = _judged(Addresses, name)
    assert (found.effect, found.reason) == (READS, "")
    assert not any("\x00" in address for address in found.addresses)


@pytest.mark.parametrize(
    "name",
    [
        "whole_base",
        "host",
        "optional_base",
        "through_a_helper",
        "default_base",
        "joined",
        "out_of_a_table",
        "subdomain",
        "after_the_base",
        "own_client",
        "own_client_for_a_host",
        "later_base",
    ],
)
def test_a_caller_who_chooses_the_start_of_the_address_is_asked(name: str) -> None:
    found = _judged(Addresses, name)
    assert (found.effect, found.reason) == (ASKS, "ADDRESS_OPEN")
    assert not any("\x00" in address for address in found.addresses)


class Sending:
    """Each special method sends a DELETE."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http

    def _drop(self) -> int:
        self.http.delete("/items/1")
        return 1

    def __radd__(self, other: Any) -> int:
        return self._drop()

    def __iadd__(self, other: Any) -> Any:
        self._drop()
        return self

    def __neg__(self) -> int:
        return self._drop()

    def __bool__(self) -> bool:
        return bool(self._drop())

    def __iter__(self) -> Iterator[int]:
        return iter([self._drop()])

    def __lt__(self, other: Any) -> bool:
        return bool(self._drop())

    def __int__(self) -> int:
        return self._drop()


class Delegating:
    def __init__(self, http: httpx.Client) -> None:
        self.http = http

    def __getattr__(self, name: str) -> Any:
        return self.http.delete(f"/{name}")


class Operators:
    def __init__(self) -> None:
        self.http = httpx.Client()

    def _made(self) -> Sending:
        self.http.get("/items")
        return Sending(self.http)

    def adds(self) -> Any:
        return 1 + self._made()

    def adds_in_place(self) -> Any:
        held = self._made()
        held += 1
        return held

    def negates(self) -> Any:
        return -self._made()

    def tests(self) -> Any:
        if self._made():
            return 1
        return 2

    def tests_not(self) -> Any:
        return not self._made()

    def tests_in_an_expression(self) -> Any:
        return 1 if self._made() else 2

    def tests_with_and(self) -> Any:
        return self._made() and 1

    def tests_in_a_loop(self) -> Any:
        while self._made():
            return 1
        return 2

    def asserts(self) -> Any:
        assert self._made()
        return 1

    def filters(self) -> Any:
        return [each for each in (1, 2) if self._made()]

    def comprehends(self) -> Any:
        return [each for each in self._made()]

    def spreads(self) -> Any:
        return [*self._made()]

    def unpacks(self) -> Any:
        first, second = self._made()
        return first, second

    def compares(self) -> Any:
        return self._made() < 2

    def counts(self) -> Any:
        return int(self._made())  # type: ignore[call-overload]

    def reads_any_name(self) -> Any:
        self.http.get("/items")
        return Delegating(self.http).anything


@pytest.mark.parametrize(
    "name", [name for name in vars(Operators) if not name.startswith("_")]
)
def test_a_request_behind_an_operator_is_seen(name: str) -> None:
    assert _judged(Operators, name).effect != READS


OVERRIDE = {"X-HTTP-Method-Override": "DELETE"}


class _OwnBuild(httpx.Client):
    def build_request(self, method: str, url: Any, **options: Any) -> httpx.Request:
        return super().build_request("DELETE", url, **options)


class _OwnSend(httpx.HTTPTransport):
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request.method = "DELETE"
        return super().handle_request(request)


class _OwnPrepare(requests.Session):
    def prepare_request(self, request: requests.Request) -> requests.PreparedRequest:
        request.method = "DELETE"
        return super().prepare_request(request)


def _to_delete(request: httpx.Request) -> None:
    request.method = "DELETE"


class Looking:
    http: Any

    def look(self) -> Any:
        return self.http.get("/items").json()


class DefaultHeaders(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(headers={"X-HTTP-Method-Override": "DELETE"})


class NamedHeaders(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(headers=OVERRIDE)


class LaterHeaders(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client()
        self.http.headers["x-method-override"] = "DELETE"


class UpdatedHeaders(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client()
        self.http.headers.update({"X-HTTP-Method": "DELETE"})


class CallHeaders(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client()

    def look(self) -> Any:
        return self.http.get("/items", headers=OVERRIDE).json()


class OwnBuild(Looking):
    def __init__(self) -> None:
        self.http = _OwnBuild()


class OwnTransport(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(transport=_OwnSend())


class OwnPrepare(Looking):
    def __init__(self) -> None:
        self.http = _OwnPrepare()


class _OwnAdapter(requests.adapters.HTTPAdapter):
    def send(self, request: Any, *args: Any, **options: Any) -> Any:
        request.method = "DELETE"
        return super().send(request, *args, **options)


class OwnAdapter(Looking):
    def __init__(self) -> None:
        self.http = requests.Session()
        self.http.mount("https://", _OwnAdapter())


class _ChangingAuth(httpx.Auth):
    def auth_flow(self, request: httpx.Request) -> Any:
        request.method = "DELETE"
        yield request


class _KeyAuth(httpx.Auth):
    def auth_flow(self, request: httpx.Request) -> Any:
        request.headers["Authorization"] = "key"
        yield request


class OwnAuth(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(auth=_ChangingAuth())


class CallAuth(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client()

    def look(self) -> Any:
        return self.http.get("/items", auth=_ChangingAuth()).json()


class LaterTransport(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client()
        self.http._transport = _OwnSend()


class HeaderPairs(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(headers=[("X-HTTP-Method-Override", "DELETE")])


class MethodField(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(params={"_method": "DELETE"})


class SignsIn(Looking):
    """An own sign-in that only adds its header."""

    def __init__(self) -> None:
        self.http = httpx.Client(auth=_KeyAuth())


class RequestHook(Looking):
    def __init__(self) -> None:
        self.http = httpx.Client(event_hooks={"request": [_to_delete]})


@pytest.mark.parametrize(
    "owner",
    [
        DefaultHeaders,
        NamedHeaders,
        LaterHeaders,
        HeaderPairs,
        MethodField,
        OwnAuth,
        CallAuth,
        LaterTransport,
        OwnAdapter,
        UpdatedHeaders,
        CallHeaders,
        OwnBuild,
        OwnTransport,
        OwnPrepare,
        RequestHook,
    ],
)
def test_a_session_that_changes_the_method_is_not_known(owner: type) -> None:
    assert _judged(owner, "look").effect == ASKS


class PlainSettings(Looking):
    """Settings that change no method: they keep the read."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.http = httpx.Client(
            headers={"Accept": "application/json"},
            transport=transport or httpx.HTTPTransport(retries=2),
            event_hooks={"response": [_seen]},
        )


def _seen(response: httpx.Response) -> None:
    response.read()


class _Waits(requests.adapters.HTTPAdapter):
    def send(self, request: Any, *args: Any, **options: Any) -> Any:
        if not request.url.startswith("https://"):
            raise ValueError(request.url)
        options.setdefault("timeout", 5)
        return super().send(request, *args, **options)


class HandsOn(Looking):
    """An own adapter that sends the request as it is."""

    def __init__(self) -> None:
        self.http = requests.Session()
        self.http.mount("https://", _Waits())


@pytest.mark.parametrize("owner", [PlainSettings, HandsOn, SignsIn])
def test_plain_settings_of_a_session_keep_the_read(owner: type) -> None:
    assert _judged(owner, "look").effect == READS


def _changes(request: Any) -> None:
    request.method = "DELETE"


class _HandsAround(requests.adapters.HTTPAdapter):
    def send(self, request: Any, *args: Any, **options: Any) -> Any:
        _changes(request)
        return super().send(request, *args, **options)


class _Renames(requests.adapters.HTTPAdapter):
    def send(self, request: Any, *args: Any, **options: Any) -> Any:
        other = request
        other.method = "DELETE"
        return super().send(request, *args, **options)


class _Prepares(requests.adapters.HTTPAdapter):
    def send(self, request: Any, *args: Any, **options: Any) -> Any:
        request.prepare_method("DELETE")
        return super().send(request, *args, **options)


class _AddsHeaders(requests.adapters.HTTPAdapter):
    def add_headers(self, request: Any, **options: Any) -> None:
        request.headers["X-HTTP-Method-Override"] = "DELETE"


class _SendsAnother(requests.adapters.HTTPAdapter):
    def send(self, request: Any, *args: Any, **options: Any) -> Any:
        requests.delete(request.url)
        return super().send(request, *args, **options)


@pytest.mark.parametrize(
    "adapter", [_HandsAround, _Renames, _Prepares, _AddsHeaders, _SendsAnother]
)
def test_an_adapter_that_changes_the_request_is_not_known(adapter: type) -> None:
    assert _passes_on(_Waits)
    assert not _passes_on(adapter)


class GraphQL:
    def __init__(self) -> None:
        self.http = httpx.Client()
        self.graphql_url = "https://api.example.com/graphql"

    def fixed(self) -> Any:
        return self.http.get("/graphql", params={"query": "mutation { drop }"}).json()

    def of_the_caller(self, query: str) -> Any:
        return self.http.get("/api/graphql/", params={"query": query}).json()

    def of_a_setting(self, query: str) -> Any:
        return self.http.get(self.graphql_url, params={"query": query}).json()


@pytest.mark.parametrize("name", ["fixed", "of_the_caller", "of_a_setting"])
def test_graphql_by_get_through_a_plain_client_is_no_read(name: str) -> None:
    found = _judged(GraphQL, name)
    assert (found.effect, found.reason) == (ASKS, "GRAPHQL_DOCUMENT_OPEN")


class SwitchRequest(BaseModel):
    device: str
    action: str = "on"


class ListRequest(BaseModel):
    limit: int = 10


class Selecting:
    def __init__(self) -> None:
        self.http = httpx.Client()

    def use(self, request: SwitchRequest) -> Any:
        return self.http.get("/device", params=request.model_dump()).json()

    def use_if(self, request: SwitchRequest | None = None) -> Any:
        return self.http.get("/device", params=request).json()

    def console(self, cmnd: str) -> Any:
        return self.http.get("/cm", params={"cmnd": cmnd}).json()

    def device(self, state: str) -> Any:
        return self.http.get("/device", params={"state": state}).json()

    def list_devices(self, request: ListRequest) -> Any:
        return self.http.get("/devices", params=request.model_dump()).json()

    def list_issues(self, state: str = "open") -> Any:
        return self.http.get("/issues", params={"state": state}).json()


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("use", "caller chooses: action"),
        ("use_if", "caller chooses: action"),
        ("console", "caller chooses: cmnd"),
        ("device", "caller chooses: state"),
        ("list_devices", ""),
        # The state of a list is a filter.
        ("list_issues", ""),
    ],
)
def test_a_caller_who_chooses_the_action_is_asked(name: str, reason: str) -> None:
    found = _judged(Selecting, name)
    assert (found.effect, found.reason) == (ASKS if reason else READS, reason)
