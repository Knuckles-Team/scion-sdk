"""A loopback HTTP server answering fixed responses by path."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scion_sdk.testing._http_script import ScriptedResponse, _send_scripted


@dataclass(frozen=True)
class RoutedRequest:
    """One request a :class:`RoutedHttpServer` answered, with its arrival time."""

    path: str
    at: float
    user_agent: str


class _RoutedHandler(BaseHTTPRequestHandler):
    server: _RoutedServer

    def do_GET(self) -> None:
        owner = self.server.owner
        path = self.path.split("?", 1)[0]
        owner.requests.append(
            RoutedRequest(
                path=path,
                at=self.server.accepted.pop(self.request, owner.clock()),
                user_agent=self.headers.get("user-agent", ""),
            )
        )
        response = owner.routes.get(
            path, ScriptedResponse(status=404, body=b"not found")
        )
        _send_scripted(self, response)

    def log_message(self, *_args: object) -> None:
        return


class _RoutedServer(ThreadingHTTPServer):
    owner: RoutedHttpServer

    def __init__(self, *args: object, **kwargs: object) -> None:
        # connection -> the moment the accept loop took it
        self.accepted: dict[object, float] = {}
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]

    def get_request(self) -> tuple[socket.socket, object]:
        """Stamp the connection when the accept loop takes it.

        The handler thread starts later on a loaded host, so stamping there would bunch
        requests that a client spaced apart.
        """
        connection, address = super().get_request()
        self.accepted[connection] = self.owner.clock()
        return connection, address


class RoutedHttpServer:
    """A loopback HTTP server answering fixed responses by path.

    Every request is recorded in :attr:`requests` with its arrival time, so a
    test can check what a client fetched and how far apart.
    """

    def __init__(
        self,
        routes: Mapping[str, ScriptedResponse],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """``clock`` stamps each arrival; pass the virtual clock a connector's rate
        limiter runs on so a spacing check never depends on host load."""
        self.clock = clock
        self.routes = dict(routes)
        self.requests: list[RoutedRequest] = []
        self._server = _RoutedServer(("127.0.0.1", 0), _RoutedHandler)
        self._server.owner = self
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def __enter__(self) -> RoutedHttpServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def served(self, path: str) -> list[RoutedRequest]:
        return [request for request in self.requests if request.path == path]
