"""The registered GraphQL transport answers one bounded read-only query."""

from __future__ import annotations

import importlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, ClassVar

import pytest

from scion_sdk.tls.profile import ResolvedTLSProfile
from scion_sdk.tls.resolve import resolve_tls_profile
from scion_sdk.transports.graphql import GraphQLAuth, GraphQLExecutionError
from scion_sdk.transports.registry import registered_transport

_QUERY = (
    "query($after: String) { items(after: $after) "
    "{ nodes { id } pageInfo { hasNextPage endCursor } } }"
)
_SECRET = (
    "bearer-secret-value"  # sanitizer:ignore - synthetic bearer used to prove redaction
)


class _Stub(BaseHTTPRequestHandler):
    seen: ClassVar[list[dict[str, Any]]] = []
    mode = "ok"
    posts = 0

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        type(self).posts += 1
        type(self).seen.append(
            {
                "auth": self.headers.get("Authorization"),
                "variables": body.get("variables"),
            }
        )
        if self.mode == "down" or (self.mode == "flaky" and self.posts == 1):
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b"upstream trace with query text and header values")
            return
        after = (body.get("variables") or {}).get("after")
        page = (
            {
                "nodes": [{"id": "3"}],
                "pageInfo": {"hasNextPage": False, "endCursor": None},
            }
            if after == "c1"
            else {
                "nodes": [{"id": "1"}, {"id": "2"}],
                "pageInfo": {"hasNextPage": True, "endCursor": "c1"},
            }
        )
        payload = json.dumps({"data": {"items": page}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_a: Any) -> None:
        pass


@pytest.fixture
def stub() -> Any:
    _Stub.seen, _Stub.mode, _Stub.posts = [], "ok", 0
    server = HTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/graphql"
    server.shutdown()
    server.server_close()


def _client(endpoint: str, **kwargs: Any) -> Any:
    registration = registered_transport("graphql_query")
    assert registration is not None
    module = importlib.import_module(registration.module)
    return module.GraphQLClient(
        endpoint,
        auth=GraphQLAuth.bearer(_SECRET),
        tls_profile=resolve_tls_profile("graphql"),
        read_only=True,
        sleep=lambda _s: None,
        **kwargs,
    )


@pytest.mark.spec("SCION-SOURCE-INGEST-R911")
@pytest.mark.spec("SCION-SOURCE-INGEST-R911.2")
def test_registered_graphql_transport_runs_one_bounded_read_only_query(
    stub: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    configured: list[Any] = []
    original = ResolvedTLSProfile.configure_requests_session

    def record(self: Any, session: Any) -> Any:
        configured.append(session.verify)
        return original(self, session)

    monkeypatch.setattr(ResolvedTLSProfile, "configure_requests_session", record)
    client = _client(stub)
    # Cursor paging, bounded by the page count.
    rows = list(client.paginate(_QUERY, ("items",), max_pages=2))
    assert [row["id"] for row in rows] == ["1", "2", "3"]
    assert len(list(client.paginate(_QUERY, ("items",), max_pages=1))) == 2
    assert {call["auth"] for call in _Stub.seen} == {f"Bearer {_SECRET}"}
    assert _Stub.seen[1]["variables"] == {"after": "c1"}
    # The TLS profile configures the transport session.
    assert configured
    assert set(configured) == {client.tls_profile.requests_kwargs()["verify"]}

    # One bounded retry after a 503, then success.
    _Stub.mode, _Stub.posts, _Stub.seen = "flaky", 0, []
    assert _client(stub).execute(_QUERY)["items"]["nodes"][0]["id"] == "1"
    assert _Stub.posts == 2

    # A persistent failure stops at the bound and leaks no header or query text.
    _Stub.mode, _Stub.posts = "down", 0
    failing = _client(stub, max_retries=1)
    with pytest.raises(GraphQLExecutionError) as error:
        failing.execute(_QUERY)
    assert _Stub.posts == 2
    text = str(error.value) + json.dumps(error.value.payload())
    assert _SECRET not in text and "items(after" not in text
    assert "upstream trace" not in text
