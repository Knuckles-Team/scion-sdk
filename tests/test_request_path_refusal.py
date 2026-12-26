"""No path with a dot segment leaves the SDK, and a built path keeps each value in one segment."""

import asyncio

import httpx
import pytest
import requests

from scion_sdk.exceptions import RefusalError
from scion_sdk.http.client import build_http_client
from scion_sdk.http.options import HttpClientOptions
from scion_sdk.http.paths import (
    AsyncPathCheckedClient,
    PathCheckedClient,
    build_path,
    check_session_paths,
    follow_link,
    join_url,
    path_segment,
    refuse_dot_segments,
)
from scion_sdk.http.requests import create_requests_session
from scion_sdk.httpsupport.api_client import BaseApiClient
from scion_sdk.request_paths import has_dot_segment
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse
from scion_sdk.tls.resolve import resolve_tls_profile

BASE = "https://provider.invalid/api"

REFUSED = (
    "/labels/..",
    "/labels/.",
    "..",
    "../users",
    "/items/../users",
    "/labels/%2e%2e",
    "/labels/%2E",
    "/labels/.%2e",
    "/labels/%2E.",
    "/labels/..;/users",
    "/labels/..;v=1/users",
    "/labels/%2e%2e%3B/users",
    "/items/..%2Fusers",
    "/items/%252e%252e/users",
    "/items/..\\users",
    "/items/%5C..%5Cusers",
    "a/../../x",
    "/labels/..?force=true",
    " ../users",
    f"{BASE}/labels/..",
)
SENT = (
    "/projects/group%2Fsub%2Fapp",
    "/tags/v1..2",
    "/x/...",
    "/files/.gitlab-ci.yml",
    "/files/a..b",
    "/files/a;v=1/b",
    "/files?path=../x",
    "/labels/",
    f"{BASE}/labels/7",
)


def _calls() -> tuple[list[str], httpx.MockTransport]:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(200, json={})

    return calls, httpx.MockTransport(handler)


def _governed(transport: httpx.MockTransport, **options) -> httpx.Client:
    return build_http_client(
        HttpClientOptions(base_url=BASE, **options), transport=transport
    )


# spec: SCION-CONNECTOR-CONTROL-R965
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R965")
@pytest.mark.parametrize("path", REFUSED)
def test_a_dot_segment_path_is_refused_before_anything_is_sent(path):
    calls, transport = _calls()
    session = create_requests_session()
    clients = (
        _governed(transport),
        _governed(transport, raise_on_status=True),
        PathCheckedClient(base_url=BASE, transport=transport),
    )
    sends = [lambda client=client: client.delete(path) for client in clients]
    sends.append(lambda: BaseApiClient(BASE, transport=transport).request("GET", path))
    sends.append(
        lambda: session.get(path if "://" in path else f"{BASE}/{path.strip()}")
    )
    for send in sends:
        with pytest.raises(RefusalError) as refused:
            send()
        assert refused.value.reason == "INVALID_ARGUMENT"
    assert calls == []


# spec: SCION-CONNECTOR-CONTROL-R965
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R965")
def test_an_asynchronous_client_and_a_prepared_request_are_checked_too():
    calls, transport = _calls()

    async def send() -> None:
        async with build_http_client(
            HttpClientOptions(base_url=BASE), async_=True, transport=transport
        ) as client:
            assert isinstance(client, AsyncPathCheckedClient)
            with pytest.raises(RefusalError):
                await client.get("/items/../users")
            with pytest.raises(RefusalError):
                await client.send(httpx.Request("GET", f"{BASE}/items/%2e%2e"))

    asyncio.run(send())
    with pytest.raises(RefusalError):
        _governed(transport).send(httpx.Request("GET", f"{BASE}/items/%2e%2e"))
    assert calls == []


# spec: SCION-CONNECTOR-CONTROL-R965
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R965")
@pytest.mark.parametrize("path", SENT)
def test_an_ordinary_path_is_sent(path):
    refuse_dot_segments(path)
    assert not has_dot_segment(path.split("?")[0].split("#")[0])
    calls, transport = _calls()
    _governed(transport).get(path)
    assert len(calls) == 1


# spec: SCION-CONNECTOR-CONTROL-R966
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R966")
def test_a_built_path_keeps_each_value_in_one_segment():
    assert (
        build_path("/a/{x}/b/{y}", x="1?add=true#top", y=7)
        == "/a/1%3Fadd%3Dtrue%23top/b/7"
    )
    assert build_path("/a/{x}", x="v1..2") == "/a/v1..2"
    assert build_path("/a/{x}", x=True) == "/a/true"
    assert build_path("/a/{x}", x="a/b%") == "/a/a%2Fb%25"
    for value in ("", ".", "..", "../users", "a\\b", "%2e%2e", "a\nb", None):
        with pytest.raises(RefusalError) as refused:
            build_path("/a/{x}", x=value)
        assert refused.value.reason == "INVALID_ARGUMENT"
    for values in ({}, {"x": 1, "y": 2}):
        with pytest.raises(ValueError, match="path template"):
            build_path("/a/{x}", **values)


# spec: SCION-CONNECTOR-CONTROL-R965
@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R965")
def test_a_configured_session_sends_what_a_real_server_receives():
    moved = ScriptedResponse(status=302, headers={"location": "/a/%2e%2e/b"})
    done = ScriptedResponse(body=b"{}")
    with ScriptedHttpServer(done, moved, done) as server:
        session = requests.Session()
        resolve_tls_profile("demo").configure_requests_session(session)
        check_session_paths(session)
        base = server.base_url
        for path in ("/a/..", "/a/%2E%2e/b", "/a/..%2fb", "/a/..%5Cb", "/a\\..\\b"):
            with pytest.raises(RefusalError) as refused:
                session.delete(base + path)
            assert refused.value.reason == "INVALID_ARGUMENT"
            with pytest.raises(RefusalError):
                session.prepare_request(requests.Request("GET", base + path))
        assert server.requests == []
        session.get(f"{base}/projects/group%2Fproject")
        # A redirect the server answers is followed, not judged.
        session.get(f"{base}/start")
        received = [request.path for request in server.requests]
    assert received == ["/projects/group%2Fproject", "/start", "/b"]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R972")
@pytest.mark.parametrize("base", ["https://h.test/api/v4", "https://h.test/api/v4/"])
def test_join_url_stays_below_the_base(base: str) -> None:
    for path, tail in [
        ("users/u1", "users/u1"),
        ("/users/u.1", "users/u.1"),
        ("projects/group%2Fproject/files/a..b", "projects/group%2Fproject/files/a..b"),
        ("items/%3F%23", "items/%3F%23"),
    ]:
        assert join_url(base, path) == f"https://h.test/api/v4/{tail}"
    assert join_url(base, "") == base
    for path in [
        "..",
        "search?q=1",
        "a#b",
        "../resource/User",
        "a/./b",
        "%2e%2e/x",
        "a/%2E%2e",
        "a%2F..%2Fb",
        "%252e%252e/x",
        "a\\b",
        "a%5Cb",
        "a\nb",
        "a%0d%0ab",
        "//other.test/x",
        "https://other.test/x",
        "HTTP://other.test",
    ]:
        with pytest.raises(RefusalError) as refused:
            join_url(base, path)
        assert refused.value.reason == "INVALID_ARGUMENT", path
    for bad in ["/api", "https://h.test/api?x=1"]:
        with pytest.raises(ValueError, match="base URL"):
            join_url(bad, "x")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R972")
def test_path_segment_is_exactly_one_segment() -> None:
    assert path_segment("group/project") == "group%2Fproject"
    assert path_segment("v1.2?#%") == "v1.2%3F%23%25"
    assert path_segment(7) == "7"
    joined = join_url("https://h.test/api", f"p/{path_segment('g/p')}")
    assert joined == "https://h.test/api/p/g%2Fp"
    for value in ["", "..", "a/../b", "%2e%2e", "a\\b", "a\x00"]:
        with pytest.raises(RefusalError):
            path_segment(value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R965")
def test_a_fragment_is_refused_because_it_cuts_off_the_address() -> None:
    session = create_requests_session()
    for url in ["https://h.test/repos/o/r#/git/refs/heads/b", "https://h.test/a?x=1#"]:
        for send in (
            lambda u=url: session.get(u),
            lambda u=url: PathCheckedClient().get(u),
            lambda u=url: join_url("https://h.test/", u.partition("h.test")[2]),
        ):
            with pytest.raises(RefusalError) as refused:
                send()
            assert refused.value.reason == "INVALID_ARGUMENT"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R966")
def test_build_path_takes_a_value_with_real_slashes() -> None:
    built = build_path("/r/{repo}/files/{+path}", repo="o", path="a b/c#?.yml")
    assert built == "/r/o/files/a%20b/c%23%3F.yml"
    for path in ["", "/a", "a/", "a//b", "a/../b", ".", "a/%2e%2e"]:
        with pytest.raises(RefusalError):
            build_path("/files/{+path}", path=path)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R966")
def test_the_characters_of_an_address_are_data_in_a_value() -> None:
    template = "/repos/{repo}/branches/{branch}"
    for value, sent in [
        ("#", "%23"),
        ("?x=", "%3Fx%3D"),
        ("%23", "%2523"),
        ("%3f", "%253f"),
        ("a/b", "a%2Fb"),
    ]:
        built = build_path(template, repo=value, branch="b")
        assert built == f"/repos/{sent}/branches/b"
        refuse_dot_segments(built)
    for value in ["", ".", "..", "a/..", "%2e%2e", "a\\b", "a\n"]:
        with pytest.raises(RefusalError):
            build_path(template, repo=value, branch="b")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R972")
def test_a_next_page_link_stays_on_the_server() -> None:
    base = "https://host.example/api/v1"
    for link, url in [
        ("https://host.example/api/v1/items?page=2", None),
        (
            "/api/v1/items?cursor=a%2Fb",
            "https://host.example/api/v1/items?cursor=a%2Fb",
        ),
    ]:
        assert follow_link(base, link) == (url or link)
    for link in [
        "https://other.example/api/v1/items",
        "http://host.example/api/v1/items",
        "//other.example/items",
        "/api/../admin",
        "/api/items#x",
        "/api\\items",
    ]:
        with pytest.raises(RefusalError):
            follow_link(base, link)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R966")
@pytest.mark.parametrize(
    ("template", "value", "built"),
    [
        ("/m/{ref}", "sha256:ab@c", "/m/sha256:ab@c"),
        ("{ref}/tags", "https:", "/https:/tags"),
        ("{ref}", "//evil.test", "/%2F%2Fevil.test"),
        ("{ref}", "@evil.test", "/@evil.test"),
        ("//{ref}", "a%3Ab", "/a%253Ab"),
        ("{+ref}", "http:/x", "/http:/x"),
    ],
)
def test_a_built_path_names_no_scheme_and_no_host(template, value, built) -> None:
    assert build_path(template, ref=value) == built
    joined = httpx.URL("https://h.test/api/").join(built)
    assert (joined.scheme, joined.host) == ("https", "h.test")
