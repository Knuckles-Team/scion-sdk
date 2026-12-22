"""The request path a connector gives: no dot segment leaves the SDK.

HTTP libraries resolve ``.`` and ``..`` while they build a URL, so an argument
placed in a path can address another operation: ``/labels/..`` is sent as
``/``. Two things hold:

* every client the SDK builds, and every ``requests`` session it configures,
  refuses, before it sends, a path with a dot segment, also percent-encoded,
  double-encoded or written with a backslash (SCION-CONNECTOR-CONTROL-R965);
  an encoded slash that forms no dot segment, as in ``group%2Fproject``, is
  sent, and a redirect the server answers is not checked;
* :func:`build_path` puts values into a path template as one segment each
  (SCION-CONNECTOR-CONTROL-R966);
* :func:`join_url` puts a path below a base URL and refuses one that would
  leave it, and :func:`path_segment` encodes one value, a slash included
  (SCION-CONNECTOR-CONTROL-R972). ``urllib.parse.urljoin`` resolves dot
  segments before any client sees the address, so a path joined with it is not
  checked.

The check reads the finished path. It refuses any ``#``, but it cannot tell a
``?`` that came from a value from one the connector wrote, so a connector that
puts values into a path builds it with :func:`build_path`; a checked client or
:func:`join_url` alone does not protect it. An ``httpx`` client that a connector
builds itself is not checked, and neither is a request a connector prepares
without its session.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from scion_sdk.exceptions import RefusalError
from scion_sdk.request_paths import (
    check_session_paths,
    follow_link,
    join_url,
    path_segment,
    refuse_dot_segments,
)

__all__ = [
    "AsyncPathCheckedClient",
    "PathCheckedClient",
    "build_path",
    "check_session_paths",
    "follow_link",
    "join_url",
    "path_segment",
    "refuse_dot_segments",
]

_PLACEHOLDER = re.compile(r"\{(\+?)([^{}]*)\}")


def _segment(name: str, value: Any) -> str:
    """``value`` as one percent-encoded path segment, by :func:`path_segment`."""
    if isinstance(value, bool):
        value = str(value).lower()
    if isinstance(value, str | int | float):
        try:
            # ``:`` and ``@`` are data inside a segment, and an API reads them as
            # written, as in a ``sha256:`` digest. The path starts with a slash,
            # so neither can name a scheme or a host. A literal ``%`` of the
            # value is ``%25``, so only an encoded ``:`` or ``@`` is restored.
            return path_segment(str(value)).replace("%3A", ":").replace("%40", "@")
        except RefusalError:
            pass
    raise RefusalError(
        "INVALID_ARGUMENT", f"the argument {name!r} is not one path segment"
    )


def _segments(name: str, value: Any) -> str:
    """``value`` whose slashes are real: each part is one encoded segment."""
    if not isinstance(value, str):
        return _segment(name, value)
    return "/".join(_segment(name, part) for part in value.split("/"))


def build_path(template: str, /, **values: Any) -> str:
    """``template`` with each ``{name}`` replaced by ``values[name]`` as one segment.

    The result starts with exactly one slash, also for a template that does not.

    ``{+name}`` takes a value whose slashes are real, such as a file path or a
    branch name: each part between them is one segment under the same rule, so
    an empty, ``.`` or ``..`` part is refused.

    ``template`` is a literal. In a value, ``/``, ``?``, ``#`` and ``%`` are
    data: everything outside the unreserved characters, ``:`` and ``@`` is
    percent-encoded. A
    value that is empty, has a ``.`` or ``..`` segment, or holds a backslash or
    a control character is refused with ``INVALID_ARGUMENT``. A placeholder
    without a value, or a value without a placeholder, raises ``ValueError``.
    A query goes through ``params``, not through the template.
    """
    if {name for _, name in _PLACEHOLDER.findall(template)} != set(values):
        raise ValueError("the values do not match the path template")
    path = _PLACEHOLDER.sub(
        lambda m: (_segments if m[1] else _segment)(m[2], values[m[2]]), template
    )
    return f"/{path.lstrip('/')}"


class PathCheckedClient(httpx.Client):
    """An ``httpx.Client`` that refuses a dot segment before it sends."""

    def build_request(self, method: str, url: Any, **kwargs: Any) -> httpx.Request:
        refuse_dot_segments(str(url))
        return super().build_request(method, url, **kwargs)

    def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        refuse_dot_segments(request.url.raw_path.decode("ascii"))
        return super().send(request, **kwargs)


class AsyncPathCheckedClient(httpx.AsyncClient):
    """The asynchronous form of :class:`PathCheckedClient`."""

    def build_request(self, method: str, url: Any, **kwargs: Any) -> httpx.Request:
        refuse_dot_segments(str(url))
        return super().build_request(method, url, **kwargs)

    async def send(self, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        refuse_dot_segments(request.url.raw_path.decode("ascii"))
        return await super().send(request, **kwargs)
