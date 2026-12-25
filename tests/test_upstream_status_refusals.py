"""A connector client never returns a failed reply as data (SCION-CONNECTOR-CONTROL-R940)."""

from __future__ import annotations

import httpx
import pytest

from scion_sdk.auth.declare import NoAuth, client_factory
from scion_sdk.http.client import build_http_client
from scion_sdk.http.errors import (
    REASON_CONFLICT,
    REASON_INVALID_ARGUMENT,
    REASON_RATE_LIMITED,
    REASON_TIMEOUT,
    REASON_UNAUTHORIZED,
    REASON_UPSTREAM_UNAVAILABLE,
    HttpConflictError,
    HttpInvalidArgumentError,
    HttpProblemError,
    HttpRateLimitedError,
    HttpStatusError,
    HttpUnauthorizedError,
    UpstreamTimeoutError,
)
from scion_sdk.http.options import HttpClientOptions
from scion_sdk.http.retry import RetryPolicy
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse

_JSON = {"content-type": "application/json"}
_OK = ScriptedResponse(body=b'{"ok": true}', headers=_JSON)


def _factory(monkeypatch: pytest.MonkeyPatch, server: ScriptedHttpServer):
    monkeypatch.setenv("DEMO_URL", server.base_url)
    monkeypatch.setenv("DEMO_PLAIN", "true")
    return client_factory(
        url_env="DEMO_URL", auth=NoAuth(), tls="demo", allow_plaintext_env="DEMO_PLAIN"
    )


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
@pytest.mark.parametrize(
    ("status", "headers", "error", "reason"),
    [
        (429, {"retry-after": "0"}, HttpRateLimitedError, REASON_RATE_LIMITED),
        (400, {}, HttpInvalidArgumentError, REASON_INVALID_ARGUMENT),
        (422, {}, HttpInvalidArgumentError, REASON_INVALID_ARGUMENT),
        (401, {}, HttpUnauthorizedError, REASON_UNAUTHORIZED),
        (404, {}, HttpStatusError, REASON_UPSTREAM_UNAVAILABLE),
        (409, {}, HttpConflictError, REASON_CONFLICT),
        (412, {}, HttpConflictError, REASON_CONFLICT),
    ],
)
def test_the_factory_client_raises_a_stable_refusal_instead_of_a_reply(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    headers: dict[str, str],
    error: type[HttpProblemError],
    reason: str,
) -> None:
    body = b'{"error": "upstream said no"}'
    with ScriptedHttpServer(
        *[ScriptedResponse(status=status, body=body, headers=_JSON | headers)] * 3
    ) as server:
        client = _factory(monkeypatch, server)()
        with pytest.raises(error) as refused:
            client.get("/thing").json()
        assert refused.value.reason == reason
        assert refused.value.code == -32000
        assert refused.value.problem.status == status
        assert "upstream said no" not in str(refused.value)
        if error is HttpStatusError:
            assert f"HTTP {status}" in str(refused.value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
def test_a_server_error_raises_after_the_retries_and_a_success_is_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    down = ScriptedResponse(status=503, body=b"", headers={"retry-after": "0"})
    with ScriptedHttpServer(down, down, down, _OK) as server:
        client = _factory(monkeypatch, server)()
        with pytest.raises(HttpStatusError) as refused:
            client.get("/thing")
        assert "HTTP 503" in str(refused.value)
        assert refused.value.reason == REASON_UPSTREAM_UNAVAILABLE
        assert len(server.requests) == 3  # the retry policy ran first
        assert client.get("/thing").json() == {"ok": True}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
def test_a_retried_status_that_recovers_is_not_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    flaky = ScriptedResponse(status=503, body=b"", headers={"retry-after": "0"})
    with ScriptedHttpServer(flaky, _OK) as server:
        assert _factory(monkeypatch, server)().get("/x").json() == {"ok": True}


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
def test_a_timeout_is_the_timeout_refusal() -> None:
    slow = ScriptedResponse(body=b"{}", headers=_JSON, delay=1.0)
    with ScriptedHttpServer(slow) as server:
        client = build_http_client(
            HttpClientOptions(
                base_url=server.base_url,
                timeout=0.2,
                retry=RetryPolicy(max_attempts=1),
                raise_on_status=True,
            )
        )
        with pytest.raises(UpstreamTimeoutError) as refused:
            client.get("/slow")
        assert refused.value.reason == REASON_TIMEOUT
        client.close()


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
async def test_the_async_client_raises_the_same_refusals() -> None:
    with ScriptedHttpServer(
        ScriptedResponse(status=422, body=b"{}", headers=_JSON)
    ) as server:
        async with build_http_client(
            HttpClientOptions(base_url=server.base_url, raise_on_status=True),
            async_=True,
        ) as client:
            with pytest.raises(HttpInvalidArgumentError):
                await client.get("/x")


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
def test_a_client_built_without_the_option_still_returns_the_response() -> None:
    reply404 = ScriptedResponse(status=404, body=b"{}", headers=_JSON)
    with (
        ScriptedHttpServer(reply404) as server,
        build_http_client(HttpClientOptions(base_url=server.base_url)) as client,
    ):
        reply = client.get("/x")
        assert isinstance(reply, httpx.Response) and reply.status_code == 404


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R940")
async def test_an_upstream_refusal_is_served_with_its_stable_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastmcp import Client, FastMCP
    from mcp.shared.exceptions import MCPError
    from mcp.types import ToolAnnotations

    from scion_sdk.mcp.middleware import build_middleware

    with ScriptedHttpServer(
        *[
            ScriptedResponse(
                status=429, body=b"{}", headers=_JSON | {"retry-after": "0"}
            )
        ]
        * 3
    ) as server:
        get_client = _factory(monkeypatch, server)
        mcp: FastMCP = FastMCP("upstream")

        @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
        def read_thing() -> dict:
            return get_client().get("/thing").json()

        for middleware in build_middleware():
            mcp.add_middleware(middleware)
        async with Client(mcp) as client:
            with pytest.raises(MCPError) as caught:
                await client.call_tool("read_thing", {})
    assert caught.value.data == {"reason": "RATE_LIMITED"}
    assert caught.value.message.startswith("RATE_LIMITED:")
