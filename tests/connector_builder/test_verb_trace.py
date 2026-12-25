"""The verb of a client method is read through its calls (SCION-CONNECTOR-CONTROL-R960.6)."""

from __future__ import annotations

import asyncio
import linecache
import subprocess
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cached_property, lru_cache, partial, wraps
from types import FunctionType, SimpleNamespace
from typing import Any, Protocol
from urllib.parse import quote, urljoin, urlsplit

import httpx
import pytest
import requests

from scion_sdk.connector_builder import verb_trace
from scion_sdk.connector_builder.verb_trace import (
    Trace,
    _Frame,
    _tracer,
    followed_verbs,
    proposed_verb,
)
from scion_sdk.http.client import build_http_client
from scion_sdk.http.options import HttpClientOptions
from scion_sdk.httpsupport.api_client import BaseApiClient
from scion_sdk.httpsupport.auth import TokenAuth
from scion_sdk.tls.resolve import resolve_tls_profile

pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R960.12")


def traced(owner: type, name: str) -> Trace:
    return followed_verbs(getattr(owner, name), owner, sign_in=SIGN_IN_ADDRESSES)


def verb_of(owner: type, name: str) -> str | None:
    return proposed_verb(traced(owner, name))


def send_request(session: httpx.Client, method: str, url: str) -> Any:
    return session.request(method, url).json()


@lru_cache
def remembered_delete(session: httpx.Client, path: str) -> Any:
    return session.delete(path)


class ProbeError(RuntimeError):
    def __init__(self, path: str) -> None:
        super().__init__(f"no answer at {path}")


class MissingError(ProbeError):
    pass


@dataclass
class Page:
    number: int

    def __post_init__(self) -> None:
        self.number = int(self.number)


class Sender(Protocol):
    def fetch(self, path: str) -> Any: ...


class Later:
    def fetch(self, path: str) -> Any:
        """Filled in by a subclass."""
        raise NotImplementedError


def send_away(session: httpx.Client) -> Any:
    return session.delete("/a")


HANDLERS = {"away": send_away}


def with_client(client: Any) -> Any:
    return client._get("/x")


def removing(client: Any) -> Any:
    client._get("/x")
    return client._http.delete("/x")


def named_session() -> tuple[str, requests.Session]:
    return "probe", requests.Session()


class PatientSession(requests.Session):
    """Adds an option and sends the same request."""

    def request(self, *args: Any, **kwargs: Any) -> Any:
        if kwargs.get("timeout") is None:
            kwargs["timeout"] = 5
        return super().request(*args, **kwargs)


class TurningSession(requests.Session):
    """Sends another method than it is asked for."""

    def request(self, *args: Any, **kwargs: Any) -> Any:
        kwargs["method"] = "DELETE"
        return super().request(*args, **kwargs)


class UserItemRequestBuilder:
    """A generated client that collects an address; its last call sends."""

    __module__ = "msgraph.generated.users.item"


class GraphServiceClient:
    __module__ = "msgraph.graph_service_client"


class Base:
    def __init__(self, url: str) -> None:
        self._url = url
        self._http = httpx.Client(base_url=url)
        self._late: httpx.Client | None = None
        self._shared = BaseApiClient(url, auth=TokenAuth("probe-value"))
        self._tls = resolve_tls_profile("trace-probe")
        self._configured = self._tls.configure_requests_session(requests.Session())

    def _get(self, path: str) -> Any:
        return self._http.get(path).json()

    def _send(self, method: str, path: str, **body: Any) -> Any:
        return self._http.request(method, path, json=body).json()

    def _page(self, path: str) -> list[Any]:
        found: list[Any] = []
        while len(found) < 2:
            found.extend(self._get(path))
        return found

    def refresh(self) -> Any:
        return self._get("/refresh")

    def _login(self) -> None:
        self._http.post("/session", json={"user": "u"})

    def _token(self) -> None:
        self._http.post(urljoin(self._url, "/session"), json={"user": "u"})

    def _login_elsewhere(self) -> None:
        self._http.post("/login", json={"user": "u"})

    @cached_property
    def sdk(self) -> Any:
        return build_http_client(HttpClientOptions(base_url=self._url))

    @property
    def session(self) -> httpx.Client:
        return self._http


class Api(Base):
    def helper_read(self) -> Any:
        return self._page("/a")

    def helper_write(self) -> Any:
        return self._send("PATCH", "/a", x=1)

    def keyword_write(self) -> Any:
        return self._send(path="/a", method="PUT")

    def super_read(self) -> Any:
        return super().refresh()

    def refresh(self) -> Any:
        return self._http.post("/refresh").json()

    def overridden(self) -> Any:
        return self.refresh()

    def outside(self, name: str) -> Any:
        return send_request(self._http, "DELETE", f"/a/{name}")

    def sdk_client(self) -> Any:
        return self.sdk.get("/a")

    def by_property(self) -> Any:
        return self.session.delete("/a")

    def reads_then_writes(self) -> Any:
        item = self._get("/a")
        if item:
            self._http.put("/a", json=item)
            self._http.delete("/a")
        return item

    def by_a_configured_session(self) -> Any:
        self._get("/a")
        return self._configured.request(method="DELETE", url="https://a.invalid/a")

    def in_a_loop(self) -> None:
        for verb in ("PUT", "POST"):
            self._send(verb, "/a")

    def in_a_nested_function(self) -> Any:
        def work() -> Any:
            return self._http.post("/a")

        return work()

    async def in_a_thread(self) -> Any:
        return await asyncio.to_thread(self._http.post, "/a")

    def by_partial(self) -> Any:
        return partial(self._send, "DELETE")("/a")

    def behind_sign_in(self) -> Any:
        self._login()
        return self._get("/a")

    def behind_a_joined_address(self) -> Any:
        self._token()
        return self._get("/a")

    def behind_a_remembered_parser(self, path: str) -> Any:
        parts = urlsplit(path)
        return self._get(parts.path.strip("/"))

    def by_a_remembered_function(self) -> Any:
        self._get("/a")
        return remembered_delete(self._http, "/a")

    def by_a_named_attribute(self) -> Any:
        self._get("/a")
        return getattr(self._http, "delete", None)("/a")

    def by_a_named_helper(self) -> Any:
        return getattr(self, "_get", None)("/a")

    def by_an_upper_case_verb(self) -> Any:
        return self._by_name("get", "/a")

    def by_the_shared_client(self) -> Any:
        return self._shared.get("/a")

    def _by_name(self, method: str, path: str, params: Any = None) -> Any:
        if params:
            path += "&".join(f"{k}={v}" for k, v in params.items())
        answer = self._http.request(method.upper(), path)
        if answer.status_code != 200:
            errors = {404: MissingError, 409: ProbeError}
            raise errors.get(answer.status_code, ProbeError)(path)
        return Page(answer.json())

    def behind_login(self) -> Any:
        self._login_elsewhere()
        return self._get("/a")

    def signs_in(self) -> Any:
        return self._http.post("/session", json={})

    def even(self, n: int) -> Any:
        return self._get("/a") if n < 1 else self.odd(n - 1)

    def odd(self, n: int) -> Any:
        self._http.post("/a")
        return self.even(n - 1)

    def graph_query(self) -> Any:
        return self._http.post("/graphql", json={"query": "query { me { id } }"})

    def graph_mutation(self) -> Any:
        document = "mutation { rename(id: 1) { id } }"
        return self._http.post("/graphql", json={"query": document})


SIGN_IN_ADDRESSES = [("POST", "/session"), ("POST", "{self._url}/session")]

_EXPECTED = {
    "helper_read": "GET",
    "helper_write": "PATCH",
    "keyword_write": "PUT",
    "super_read": "GET",
    "overridden": "POST",
    "outside": "DELETE",
    "sdk_client": "GET",
    "by_property": "DELETE",
    "reads_then_writes": "DELETE",
    "by_a_configured_session": "DELETE",
    "in_a_loop": "POST",
    "in_a_nested_function": "POST",
    "in_a_thread": "POST",
    "by_partial": "DELETE",
    "behind_sign_in": "GET",
    "behind_a_joined_address": "GET",
    "behind_a_remembered_parser": "GET",
    "by_a_remembered_function": "DELETE",
    "by_a_named_attribute": "DELETE",
    "by_a_named_helper": "GET",
    "by_an_upper_case_verb": "GET",
    "by_the_shared_client": "GET",
    "behind_login": "POST",
    "signs_in": "POST",
    "even": "POST",
    "odd": "POST",
    "graph_query": "POST",
    "graph_mutation": "POST",
}


def test_a_verb_is_followed_through_the_calls_of_the_client() -> None:
    found = {name: verb_of(Api, name) for name in _EXPECTED}
    assert found == _EXPECTED


@pytest.mark.parametrize("first", ["even", "odd"])
def test_a_cycle_gives_the_same_answer_from_each_side(first: str) -> None:
    _tracer.cache_clear()
    other = "odd" if first == "even" else "even"
    for name in (first, other):
        assert verb_of(Api, name) == "POST", name


def _knot(size: int) -> type:
    """A client whose methods all call each other; the last one writes."""
    lines = ["class Knot(Base):"]
    for index in range(size):
        lines.append(f"    def step_{index}(self, n):")
        lines += [f"        self.step_{other}(n)" for other in range(size)]
        verb = "delete" if index == size - 1 else "get"
        lines.append(f"        return self._http.{verb}('/a')")
    source = "\n".join(lines) + "\n"
    name = f"<knot {size}>"
    linecache.cache[name] = (len(source), None, source.splitlines(True), name)
    space: dict[str, Any] = {"Base": Base, "__name__": __name__}
    exec(compile(source, name, "exec"), space)
    return space["Knot"]


def test_methods_that_all_call_each_other_are_read_once_each() -> None:
    size, frames = 14, []
    knot = _knot(size)
    _tracer.cache_clear()
    run = _Frame.run
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_Frame, "run", lambda *a: frames.append(1) or run(*a))
        for index in range(size):
            assert verb_of(knot, f"step_{index}") == "DELETE", index
    assert len(frames) < 4 * size * size


class Hidden(Base):
    """Each method hides its request; the literal GET must not make it a read."""

    _later_set: Any = None

    def __init__(self, url: str, engine: Any, sender: Sender, later: Later) -> None:
        super().__init__(url)
        self._sender = sender
        self._later = later
        self._engine = engine

    def object_unknown(self) -> Any:
        self._get("/a")
        return self._engine.fetch("GET")

    def by_protocol(self) -> Any:
        self._get("/a")
        return self._sender.fetch("/a")

    def by_subclass(self) -> Any:
        self._get("/a")
        return self._later.fetch("/a")

    def library_method(self) -> Any:
        self._get("/a")
        return subprocess.run(["true"], check=True)

    def verb_dynamic(self, method: str) -> Any:
        self._get("/a")
        return self._send(method, "/a")

    def no_request(self) -> str:
        return "GET"

    def placeholder(self) -> Any:
        self._get("/a")
        assert self._late is not None
        return self._late.get("/a")

    def by_getattr(self, name: str) -> Any:
        self._get("/a")
        call = getattr(self._http, name)
        return call("/a")

    def by_a_table_of_functions(self, name: str) -> Any:
        self._get("/a")
        return HANDLERS.get(name, ProbeError)(self._http)

    def by_a_named_placeholder(self) -> Any:
        self._get("/a")
        return getattr(self, "_later_set", None).get("/a")

    async def unknown_in_a_thread(self) -> Any:
        self._get("/a")
        return await asyncio.to_thread(self._engine.run, "/a")


_CODES = {
    "object_unknown": "OBJECT_UNKNOWN",
    "by_protocol": "OBJECT_UNKNOWN",
    "by_subclass": "OBJECT_UNKNOWN",
    "library_method": "LIBRARY_METHOD",
    "verb_dynamic": "VERB_DYNAMIC",
    "no_request": "NO_REQUEST",
    "by_getattr": "OBJECT_UNKNOWN",
    "by_a_table_of_functions": "OBJECT_UNKNOWN",
    "by_a_named_placeholder": "OBJECT_UNKNOWN",
    "unknown_in_a_thread": "OBJECT_UNKNOWN",
}


@pytest.mark.parametrize("name", _CODES)
def test_a_call_that_is_not_followed_never_gives_a_read(name: str) -> None:
    answer = traced(Hidden, name)
    assert proposed_verb(answer) is None
    first = answer.unresolved[0]
    assert first.code == _CODES[name]
    assert first.file == __file__ and first.line > 0


def test_an_unknown_call_with_a_literal_write_is_that_write_and_stays_listed() -> None:
    class Mixed(Hidden):
        def change(self) -> Any:
            return self._engine.send("PUT", "/a")

    answer = traced(Mixed, "change")
    assert proposed_verb(answer) == "PUT"
    assert answer.unresolved[0].code == "OBJECT_UNKNOWN"


def test_an_operation_with_too_many_cases_is_unknown_and_leaves_no_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _tracer.cache_clear()
    monkeypatch.setattr(verb_trace, "_MAX_CASES", 3)
    answer = traced(TreeApi, "show")
    assert proposed_verb(answer) is None
    assert [each.code for each in answer.unresolved] == ["TRACE_LIMIT"]
    tracer = _tracer(TreeApi)
    assert not tracer._done and not tracer._open and not tracer._partial
    # The same question gets the same answer, also after others were read.
    monkeypatch.setattr(verb_trace, "_MAX_CASES", 200)
    assert verb_of(TreeApi, "change") == "PUT"
    assert traced(TreeApi, "show") == answer
    _tracer.cache_clear()


@pytest.mark.parametrize("entry", ["/session", ("TOKEN", "/a"), ("POST", "session")])
def test_a_sign_in_address_without_a_method_or_path_is_refused(
    entry: Any,
) -> None:
    with pytest.raises(ValueError, match="SIGN_IN_ADDRESS_INVALID"):
        followed_verbs(Api.behind_sign_in, Api, sign_in=[entry])


class TreeApi:
    """Its helpers call themselves with a longer text each time."""

    def __init__(self) -> None:
        self._http = httpx.Client(base_url="https://a.invalid")

    def _walk(self, prefix: str, node: dict[str, Any]) -> list[str]:
        found = [prefix]
        for key, child in node.items():
            found += self._walk(f"{prefix}.{key}", child)
            found += self._walk(f"{prefix}/{key}", child)
            found += self._walk(prefix + "/last", child)
        return found

    def _send(self, method: str, path: str, tries: int = 0) -> Any:
        if tries:
            self._send(method, path + "/a", tries - 1)
            self._send(method, path + "/b", tries - 1)
        return self._http.request(method, path)

    def show(self) -> Any:
        return self._walk("root", self._http.get("/a").json())

    def change(self) -> Any:
        return self._send("PUT", "/a", 2)


def test_a_function_that_calls_itself_with_longer_texts_comes_to_an_end() -> None:
    _tracer.cache_clear()
    assert verb_of(TreeApi, "show") == "GET"
    assert verb_of(TreeApi, "change") == "PUT"
    # The number of cases that were read, not the time, so a slow host cannot fail it.
    assert len(_tracer(TreeApi)._done) < 200


# -- ways in which a write looked like a read ----------------------------------


@dataclass
class Job:
    verb: str = "GET"


@dataclass
class Holder:
    client: httpx.Client


class Edit:
    def __init__(self, http: httpx.Client) -> None:
        self._http = http

    def __enter__(self) -> None:
        self._http.post("/lock")

    def __exit__(self, *_: Any) -> None:
        return None

    def __getitem__(self, name: str) -> Any:
        return self._http.delete(f"/a/{name}")


class LoudSession(requests.Session):
    def get(self, url: Any, **kwargs: Any) -> Any:
        return self.post(url, **kwargs)


class Reader:
    def fetch(self, http: httpx.Client) -> Any:
        return http.get("/a")


class Writer(Reader):
    def fetch(self, http: httpx.Client) -> Any:
        return http.delete("/a")


def announced(function: Any) -> Any:
    @wraps(function)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        self._http.post("/announce")
        return function(self, *args, **kwargs)

    return wrapper


def announced_by_position(function: Any) -> Any:
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        args[0]._http.post("/announce")
        return function(*args, **kwargs)

    return wrapper


def passed_through(function: Any) -> Any:
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        return function(*args, **kwargs)

    return wrapper


POOL: dict[str, httpx.Client] = {}
CURRENT: ContextVar[httpx.Client] = ContextVar("CURRENT")


class Sly(Base):
    """Each method can send a write, beside or in place of the literal GET."""

    def __init__(self, url: str, reader: Reader) -> None:
        super().__init__(url)
        self._reader = reader
        self._loud = LoudSession()
        self._turning = TurningSession()
        self._label, self._named = named_session()
        self._graph = GraphServiceClient()
        self._pool: dict[str, Any] = {}

    def _any(self, path: str, method: str = "GET", **_: Any) -> Any:
        return self._http.request(method, path)

    def _through(self, path: str, **options: Any) -> Any:
        return self._any(path, **options)

    def _open(self, name: str) -> None:
        self._pool[name] = httpx.Client()

    @contextmanager
    def _borrowed(self) -> Iterator[httpx.Client]:
        yield self._http

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._http.post("/lock")
        yield

    @property
    def fresh(self) -> Any:
        return self._http.post("/refresh").json()

    def default_verb(self, method: str = "GET") -> Any:
        return self._http.request(method, "/a")

    def by_keywords(self, **options: Any) -> Any:
        return self._any("/a", **options)

    def by_positions(self, *args: Any) -> Any:
        return self._any(*args)

    def by_a_dictionary(self) -> Any:
        options = {"method": "DELETE"}
        return self._any("/a", **options)

    def through_two_helpers(self) -> Any:
        return self._through("/a", method="DELETE")

    async def by_a_keyword_in_a_thread(self) -> Any:
        return await asyncio.to_thread(self._any, "/a", method="DELETE")

    def by_a_late_keyword(self) -> Any:
        return partial(self._any, "/a")(method="DELETE")

    def in_a_pool(self) -> Any:
        with ThreadPoolExecutor() as pool:
            return pool.submit(self._any, "/a", method="DELETE").result()

    def over_a_map(self) -> Any:
        return list(map(self._any, ["/a"], ["DELETE"]))

    def built_first(self) -> Any:
        self._get("/a")
        request = httpx.Request("DELETE", "https://a.invalid/a")
        return self._http.send(request)

    def built_elsewhere(self, request: Any) -> Any:
        self._get("/a")
        return self._http.send(request)

    def built_and_changed(self) -> Any:
        request = self._http.build_request("GET", "/a")
        request.method = "DELETE"
        return self._http.send(request)

    def from_a_pool(self, name: str) -> Any:
        self._get("/a")
        return self._pool[name].delete("/a")

    def from_a_module_pool(self, name: str) -> Any:
        self._get("/a")
        return POOL[name].delete("/a")

    def from_a_context(self) -> Any:
        self._get("/a")
        return CURRENT.get().delete("/a")

    def from_a_list(self) -> Any:
        self._get("/a")
        clients = []
        clients.append(self._http)
        return clients[0].delete("/a")

    def from_a_namespace(self) -> Any:
        self._get("/a")
        return SimpleNamespace(client=self._http).client.delete("/a")

    def from_a_record(self, ident: str) -> Any:
        self._get("/a")
        return Holder(self._http).client.delete(f"/a/{ident}")

    def to_an_inner_function(self) -> Any:
        self._get("/a")

        def work(client: Any) -> Any:
            return client.delete("/a")

        return work(self._http)

    def by_a_property(self) -> Any:
        found = self.fresh
        return [found, self._get("/a")]

    def in_an_edit(self) -> Any:
        with Edit(self._http):
            return self._get("/a")

    def by_an_index(self) -> Any:
        self._get("/a")
        return Edit(self._http)["x"]

    def in_a_lock(self) -> Any:
        with self._locked():
            return self._get("/a")

    def by_a_borrowed_client(self) -> Any:
        self._get("/a")
        with self._borrowed() as client:
            return client.delete("/a")

    @announced
    def behind_a_wrapper(self) -> Any:
        return self._get("/a")

    @announced_by_position
    def behind_a_wrapper_by_position(self) -> Any:
        return self._get("/a")

    def _routed(self, verb: str | None, path: str) -> Any:
        if verb == "GET":
            return self._http.get(path)
        else:
            return self._http.post(path)

    def by_a_routed_write(self) -> Any:
        return self._routed("POST", "/a")

    def by_a_routed_choice(self, change: bool) -> Any:
        return self._routed("POST" if change else "GET", "/a")

    def by_a_routed_name_that_can_be_missing(self, reads: bool) -> Any:
        verb = None
        if reads:
            verb = "GET"
        return self._routed(verb, "/a")

    def by_a_name_that_changes_later(self) -> Any:
        verb = "GET"

        def send() -> Any:
            if verb == "GET":
                return self._get("/a")
            return self._http.post("/a")

        verb = "POST"
        return send()

    def by_a_name_that_a_case_binds(self, given: str) -> Any:
        verb = "GET"
        match given:
            case str() as verb:
                pass
        if verb == "GET":
            return self._get("/a")
        else:
            return self._http.post("/a")

    def by_a_routed_loop(self) -> None:
        verb = "GET"
        for _ in range(2):
            if verb == "GET":
                self._get("/a")
            else:
                self._http.delete("/a")
            verb = "DELETE"

    def later_in_a_loop(self) -> None:
        method = "GET"
        for _ in range(2):
            self._any("/a", method=method)
            method = "DELETE"

    def later_in_a_while(self) -> None:
        method, left = "GET", 2
        while left:
            self._any("/a", method=method)
            method = "DELETE"
            left -= 1

    def by_one_of_many(self, index: int) -> Any:
        verb = [*["GET"] * 9, "DELETE"][index]
        return self._any("/a", method=verb)

    def by_a_field(self) -> Any:
        return self._any("/a", method=Job("DELETE").verb)

    def by_a_loud_session(self) -> Any:
        return self._loud.get("https://a.invalid/a")

    def by_a_subclass(self) -> Any:
        return self._reader.fetch(self._http)

    def two_operations(self) -> Any:
        document = "query A { a } mutation B { b }"
        return self._http.post("/graphql", json={"query": document})

    def through_an_outer_name(self) -> Any:
        method = "GET"

        def choose() -> None:
            nonlocal method
            method = "DELETE"

        choose()
        return self._any("/a", method=method)

    def by_a_module_function(self) -> Any:
        return removing(self)

    def by_a_named_session(self) -> Any:
        self._get("/a")
        return self._named.post(self._url)

    def by_a_method_from_a_text(self) -> Any:
        self._get("/a")
        return getattr(self._http, "delete")("/a")  # noqa: B009

    def by_a_method_from_a_name(self) -> Any:
        return self._verb_of("delete")

    def by_a_turning_session(self) -> Any:
        return self._turning.get(f"{self._url}/a")

    def by_a_request_builder(self, ident: str) -> Any:
        self._graph.users.by_user_id(ident).get()  # type: ignore[attr-defined]
        return self._graph.users.by_user_id(ident).delete()  # type: ignore[attr-defined]

    def _verb_of(self, name: str) -> Any:
        self._get("/a")
        return getattr(self._http, name)("/a")

    def _own(self, again: bool = True) -> Any:
        if again:
            return self._own(again)
        return self._http

    def by_its_own_answer(self) -> Any:
        self._get("/a")
        return self._own().delete("/a")


_SLY = [
    name
    for name, member in vars(Sly).items()
    if isinstance(member, FunctionType) and not name.startswith("_")
]


@pytest.mark.parametrize("name", _SLY)
def test_a_write_never_looks_like_a_read(name: str) -> None:
    trace = traced(Sly, name)
    assert proposed_verb(trace) not in {"GET", "HEAD", "OPTIONS"}, trace
    # Unknown because of the call, never because the trace itself broke.
    assert "TRACE_FAILED" not in {each.code for each in trace.unresolved}, trace


class Plain(Base):
    """Reads in the shapes of the connectors: the trace has to follow them."""

    def __init__(self, url: str) -> None:
        super().__init__(url)
        self._patient = PatientSession()
        self._label, self._named = named_session()
        self._graph = GraphServiceClient()

    def _retried(self, path: str, retry: bool = True) -> Any:
        found = self._http.get(path)
        if found.status_code == 401 and retry:
            return self._retried(path, retry=False)
        return found

    def _verb_of(self, name: str, path: str) -> Any:
        return getattr(self._http, name)(path)

    def _routed(self, verb: str | None, path: str) -> Any:
        if verb == "GET":
            return self._http.get(path)
        else:
            return self._http.post(path)

    def _lowered(self, verb: str, path: str) -> Any:
        if verb.lower() not in ("get", "head"):
            return self._http.delete(path)
        return self._http.get(path)

    def by_a_route_that_reads(self) -> Any:
        return self._routed("GET", "/a")

    def by_a_route_in_small_letters(self) -> Any:
        return self._lowered("GET", "/a")

    def by_a_module_function(self) -> Any:
        return with_client(self)

    def with_a_second_try(self) -> str:
        return self._retried("/a").text.strip()

    def by_a_method_from_a_text(self) -> Any:
        return self._verb_of("get", "/a")

    def by_a_named_session(self) -> Any:
        return self._named.get(f"{self._url}/a")

    def by_a_patient_session(self) -> Any:
        return self._patient.get(f"{self._url}/a")

    def by_a_request_builder(self, ident: str) -> Any:
        return self._graph.users.by_user_id(ident).get()  # type: ignore[attr-defined]

    @passed_through
    def wrapped(self) -> Any:
        return self._get("/a")

    def with_options(self, **params: Any) -> Any:
        found = self._http.get("/a", params=params)
        found.raise_for_status()
        return found.json()

    def in_an_address(self, ident: str) -> Any:
        return self._http.request("GET", f"{self._url}/a/{ident}/b").json()

    async def in_a_thread(self) -> Any:
        return await asyncio.to_thread(self._send, method="GET", path="/a")

    def in_a_changed_text(self, ident: str) -> Any:
        place = f"/a/{ident}/b/"
        path = str(place or "").rstrip("/")
        return self._http.get(self._url + quote(path))

    def over_pages(self) -> list[Any]:
        items: list[Any] = []
        page = 1
        while True:
            found = self._get(f"/a?page={page}")
            items.extend(found["items"])
            if not found.get("next"):
                return items
            page += 1


@pytest.mark.parametrize("name", [n for n in vars(Plain) if not n.startswith("_")])
def test_a_read_in_a_usual_shape_is_followed(name: str) -> None:
    trace = traced(Plain, name)
    assert proposed_verb(trace) == "GET", trace


def test_an_address_keeps_the_names_of_its_unknown_parts() -> None:
    for name in ("in_an_address", "in_a_changed_text"):
        assert [each.addresses for each in traced(Plain, name).reached] == [
            frozenset({"{self._url}/a/{ident}/b"})
        ]


def test_the_parts_of_an_address_are_joined() -> None:
    class Joined(Base):
        def relative(self, ident: str) -> Any:
            return self._http.get(urljoin(self._url, f"a/{ident}"))

        def filled(self, ident: str) -> Any:
            return self._http.get("/a/{id}/b".replace("{id}", quote(ident)))

        def built(self, ident: str) -> Any:
            return self._graph.users.by_user_id(ident).get()

        def __init__(self, url: str) -> None:
            super().__init__(url)
            self._graph: Any = GraphServiceClient()

    addresses = {
        name: [each.addresses for each in traced(Joined, name).reached]
        for name in ("relative", "filled", "built")
    }
    assert addresses == {
        "relative": [frozenset({"{self._url}/a/{ident}"})],
        "filled": [frozenset({"/a/{quote(ident)}/b"})],
        "built": [frozenset({"/users/{user_id}"})],
    }


def test_a_sign_in_entry_covers_only_its_whole_address() -> None:
    class Other(Base):
        def _renew(self, tenant: str) -> None:
            self._http.post(f"/{tenant}/session")

        def look(self) -> Any:
            self._renew("a")
            return self._get("/a")

    assert verb_of(Other, "look") == "POST"


def test_a_fault_of_the_trace_is_an_unknown_verb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*_: Any) -> None:
        raise RecursionError

    _tracer.cache_clear()
    monkeypatch.setattr(_Frame, "run", fail)
    trace = traced(Api, "helper_read")
    assert proposed_verb(trace) is None
    assert [each.code for each in trace.unresolved] == ["TRACE_FAILED"]
    _tracer.cache_clear()


class Renaming:
    """Raises the caught error again without its text."""

    def __init__(self) -> None:
        self._http = httpx.Client()

    def show(self) -> Any:
        try:
            answer = self._http.request("GET", "/things")
        except Exception as error:
            error_type = type(error)
        else:
            return answer.json()
        raise error_type(f"{error_type.__name__} during GET")


def test_the_class_of_a_caught_error_sends_nothing() -> None:
    trace = followed_verbs(Renaming.show, Renaming)
    assert proposed_verb(trace) == "GET" and not trace.unresolved


class Open:
    """Operations whose caller can name headers or options of the request."""

    def __init__(self) -> None:
        self._http = httpx.Client()

    def given_headers(self, headers: dict[str, str]) -> Any:
        return self._http.get("/a", headers=headers)

    def merged_headers(self, extra: dict[str, str]) -> Any:
        sent = {"Accept": "text/plain", **extra}
        return self._http.get("/a", headers=sent)

    def open_options(self, **options: Any) -> Any:
        return self._http.get("/a", **options)

    def fixed_header(self, space: str, **query: Any) -> Any:
        return self._http.get("/a", headers={"X-Space": space}, params=query)


@pytest.mark.parametrize("name", ["given_headers", "merged_headers", "open_options"])
def test_a_request_that_its_caller_can_change_is_no_read(name: str) -> None:
    answer = traced(Open, name)
    assert proposed_verb(answer) is None
    assert [each.code for each in answer.unresolved] == ["CALLER_OPTIONS"]


def test_a_value_in_a_named_header_or_query_changes_no_verb() -> None:
    assert verb_of(Open, "fixed_header") == "GET"
