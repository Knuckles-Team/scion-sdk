"""The one dot-segment rule of a request path (SCION-CONNECTOR-CONTROL-R965).

The clients and ``build_path`` of :mod:`scion_sdk.http.paths` and the
``requests`` sessions a TLS profile configures use this rule. It sits below the
transport layer so that :mod:`scion_sdk.tls` can use it.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, unquote, urljoin, urlsplit

from scion_sdk.exceptions import RefusalError

__all__ = [
    "check_session_paths",
    "follow_link",
    "has_dot_segment",
    "join_url",
    "path_segment",
    "refuse_dot_segments",
]

_ORIGIN = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*")


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _decoded(text: str) -> str:
    """``text`` with every layer of percent-encoding read away."""
    decoded = unquote(text)
    while decoded != text:
        text, decoded = decoded, unquote(decoded)
    return text


def has_dot_segment(path: str) -> bool:
    """The one rule: a ``.`` or ``..`` segment once every encoding is read away."""
    parts = _decoded(path).replace("\\", "/").split("/")
    # Some servers cut the parameters of a segment off first: ``..;v=1`` is ``..``.
    return any(part.partition(";")[0] in {".", ".."} for part in parts)


def refuse_dot_segments(url: str) -> None:
    """Refuse ``url`` with ``INVALID_ARGUMENT`` for a dot segment or a fragment.

    ``url`` is the URL or path as the connector gave it, before an HTTP library
    normalizes it. A ``#`` cuts off the rest of the address when it is sent and
    an API request never needs one. The query is not read.
    """
    if "#" in url:
        raise RefusalError("INVALID_ARGUMENT", "the request address has a fragment")
    path = _ORIGIN.sub("", re.split(r"[?#]", url.strip(), maxsplit=1)[0])
    if has_dot_segment(path):
        raise RefusalError("INVALID_ARGUMENT", "the request path has a dot segment")


def path_segment(value: str | int) -> str:
    """``value``, as it is and not yet encoded, as exactly one path segment.

    A slash is encoded (``group/project`` gives ``group%2Fproject``), and so is
    every other character that has a meaning in a URL. An empty value, a value
    with a dot segment, a backslash or a control character is refused with
    ``INVALID_ARGUMENT``.
    """
    text = str(value)
    if not text or "\\" in text or _CONTROL.search(text) or has_dot_segment(text):
        raise RefusalError("INVALID_ARGUMENT", "the value is not one path segment")
    return quote(text, safe="")


def join_url(base: str, path: str) -> str:
    """``path`` below ``base``; use it where a client would call ``urljoin``.

    The result has the scheme, host and port of ``base`` and its path starts
    with the path of ``base``, with or without a trailing slash on it. ``path``
    is always relative to ``base``, a leading slash included. A ``path`` with a
    dot segment in any encoding, a ``?`` or ``#`` (a query goes through
    ``params``), a backslash, a control character, or that is an
    absolute URL or ``//host`` is refused with ``INVALID_ARGUMENT``; an encoded
    slash inside one segment is kept. A ``base`` that is not an absolute URL
    without query and fragment raises ``ValueError``.
    """
    origin = urlsplit(base)
    if not origin.scheme or not origin.netloc or origin.query or origin.fragment:
        raise ValueError("the base URL must be absolute, without query or fragment")
    decoded = _decoded(path)
    if (
        "?" in path
        or "#" in path
        or _CONTROL.search(path)
        or _CONTROL.search(decoded)
        or "\\" in decoded
        or "\\" in path
        or path.startswith("//")
        or _ORIGIN.match(path)
        or has_dot_segment(path)
    ):
        raise RefusalError(
            "INVALID_ARGUMENT", "the path does not stay below the base URL"
        )
    if not path:
        return base
    return f"{base.rstrip('/')}/{path.removeprefix('/')}"


def check_session_paths(session: Any) -> None:
    """Make ``session`` refuse a dot segment before it prepares a request.

    ``requests`` resolves dot segments while it prepares, so this is the last
    place that sees the caller's address. A redirect does not prepare through
    here. Calling it again changes nothing.
    """
    prepare = getattr(session, "prepare_request", None)
    if prepare is None or getattr(prepare, "checks_paths", False):
        return

    def prepare_request(request: Any) -> Any:
        url = request.url
        if isinstance(url, bytes):
            url = url.decode("utf-8", "replace")
        refuse_dot_segments(str(url))
        return prepare(request)

    prepare_request.__dict__["checks_paths"] = True
    session.prepare_request = prepare_request


def follow_link(base: str, link: str) -> str:
    """The URL of a next-page ``link`` a server gave, on the host of ``base`` only.

    ``link`` is a full URL or a path from the host's root, and keeps its query.
    :func:`join_url` refuses both, so following a link is always this explicit
    call. A link to another scheme, host or port, or with a dot segment, a
    fragment, a backslash or a control character, raises ``RefusalError``
    ``INVALID_ARGUMENT``.
    """
    origin = urlsplit(base)
    url = urljoin(f"{origin.scheme}://{origin.netloc}/", link)
    target = urlsplit(url)
    if (
        (target.scheme, target.netloc) != (origin.scheme, origin.netloc)
        or "\\" in link
        or _CONTROL.search(link)
    ):
        raise RefusalError("INVALID_ARGUMENT", "the link leaves the server")
    refuse_dot_segments(link)
    return url
