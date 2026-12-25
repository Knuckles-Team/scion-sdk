"""The answer of an upstream as the object that a tool returns."""

from __future__ import annotations

import json
from typing import Any

import httpx

from scion_sdk.exceptions import RefusalError

__all__ = ["ACCEPT_JSON", "answer_object"]

#: Asks for JSON first and leaves a system that offers something else free to answer.
ACCEPT_JSON = "application/json, */*;q=0.1"


def _kind(response: httpx.Response) -> str:
    """The media type the answer states, without its parameters."""
    stated = str(response.headers.get("content-type", ""))
    return stated.partition(";")[0].strip().lower()[:100]


def _is_text(kind: str, body: bytes) -> bool:
    """Whether a body that is no JSON is plain text, not a page, a markup document or bytes."""
    if kind.endswith(("html", "xml", "json")) or body.lstrip()[:1] == b"<":
        return False
    return not kind or kind.startswith("text/")


def answer_object(response: httpx.Response, *, read: bool) -> dict[str, Any]:
    """The decoded body: a list, a scalar or plain text is `result`, none is empty.

    A read that is answered with a page or a markup document refuses with
    ``UNREADABLE_ANSWER`` and names the type received. A sent write never fails
    on the shape of its answer, because its caller would send it again.
    """
    if not response.content:
        return {}
    try:
        body = response.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        kind = _kind(response)
        if read and not _is_text(kind, response.content):
            raise RefusalError(
                "UNREADABLE_ANSWER",
                f"the upstream answered {kind or 'no content type'}, not JSON; "
                "if the operation takes a format, ask for JSON",
            ) from None
        return {"result": response.text}
    return body if isinstance(body, dict) else {"result": body}
