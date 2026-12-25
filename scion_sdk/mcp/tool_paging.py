"""Serve each list of a server in bounded pages.

SCION-CONNECTOR-CONTROL-R915. A connector with one tool per upstream operation
lists thousands of tools; one response of that size exceeds the event limit a
hosting client reads. This helper pages ``tools/list``, ``prompts/list``,
``resources/list`` and ``resources/templates/list`` after visibility filtering.
A page holds at most :data:`MAX_PAGE_BYTES` of encoded descriptors; one oversized
descriptor is a page of its own. The library's own ``list_page_size`` counts entries
and its cursor is a bare offset, so a changed list would skip or repeat entries. Here
the cursor is opaque and bound to the content of the list; another list answers
invalid params, so the client restarts the listing.

No list is kept between two pages. What a caller sees depends on the session, the
sign-in and the protocol version, and a kept list could reach another caller. What is
kept is the wire form of each single tool, with its size and digest
(:mod:`scion_sdk.mcp.listing_memo`).
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

import mcp_types
from fastmcp.server.dependencies import bind_request_context
from fastmcp.utilities.versions import dedupe_with_versions
from mcp.server.context import ServerRequestContext
from mcp.shared.exceptions import MCPError

from scion_sdk.mcp.listing_memo import ListingMemo

__all__ = [
    "MAX_PAGE_BYTES",
    "decode_cursor",
    "encode_cursor",
    "install_list_paging",
    "page_entries",
]

#: Half of the 8 MiB that a hosting client reads in one event.
MAX_PAGE_BYTES = 4 << 20
INVALID_PARAMS = -32602

_Handler = Callable[
    [ServerRequestContext, mcp_types.PaginatedRequestParams | None], Awaitable[Any]
]


def _stale() -> MCPError:
    return MCPError(INVALID_PARAMS, "invalid or stale list cursor")


def encode_cursor(revision: str, index: int) -> str:
    raw = json.dumps({"r": revision, "i": index}, separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode()


def decode_cursor(cursor: str, revision: str) -> int:
    """The start index of ``cursor``; invalid or stale cursors raise invalid params."""
    try:
        body = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        if body["r"] != revision or type(body["i"]) is not int or body["i"] < 0:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise _stale() from None
    return int(body["i"])


class _Form(NamedTuple):
    """One entry on the wire, its encoded size and the digest of its bytes."""

    entry: Any
    size: int
    digest: bytes


def _form(entry: Any) -> _Form:
    body = entry.model_dump_json(by_alias=True, exclude_none=True).encode()
    return _Form(entry, len(body), hashlib.sha256(body).digest())


def _tool_form(tool: Any) -> _Form:
    return _form(tool.to_mcp_tool(name=tool.name))


def _newest(tools: list[Any]) -> list[Any]:
    """Each tool once, in its newest version; most lists have one version of each."""
    single = len({tool.name for tool in tools}) == len(tools)
    if single and all(tool.version is None for tool in tools):
        return tools
    return dedupe_with_versions(tools, lambda tool: tool.name)


def _page(forms: list[_Form], cursor: str | None) -> tuple[list[Any], str | None]:
    revision = hashlib.sha256(b"".join(f.digest for f in forms)).hexdigest()[:16]
    start = decode_cursor(cursor, revision) if cursor else 0
    if start > len(forms):
        raise _stale()
    end, used = start, 0
    while end < len(forms):
        if end > start and used + forms[end].size > MAX_PAGE_BYTES:
            break
        used += forms[end].size
        end += 1
    next_cursor = encode_cursor(revision, end) if end < len(forms) else None
    return [form.entry for form in forms[start:end]], next_cursor


def page_entries(
    entries: list[Any], cursor: str | None
) -> tuple[list[Any], str | None]:
    """One page of ``entries`` from ``cursor`` and the next cursor, or ``None``."""
    return _page([_form(entry) for entry in entries], cursor)


def _paged(whole: _Handler, member: str) -> _Handler:
    """The handler that gives one page of the list which ``whole`` answers."""

    async def handler(
        ctx: ServerRequestContext, params: mcp_types.PaginatedRequestParams | None
    ) -> Any:
        listed = await whole(ctx, None)
        page, next_cursor = page_entries(
            getattr(listed, member), params.cursor if params else None
        )
        return listed.model_copy(update={member: page, "next_cursor": next_cursor})

    return handler


def install_list_paging(mcp: Any) -> None:
    """Replace the four list handlers of ``mcp`` with bounded pagers."""

    tool_form = ListingMemo(_tool_form)

    async def tools(
        ctx: ServerRequestContext, params: mcp_types.PaginatedRequestParams | None
    ) -> mcp_types.ListToolsResult:
        with bind_request_context(ctx):
            found = _newest(list(await mcp.list_tools()))
            page, next_cursor = _page(
                [tool_form(tool) for tool in found], params.cursor if params else None
            )
            return mcp_types.ListToolsResult(tools=page, next_cursor=next_cursor)

    mcp._mcp_server.add_request_handler(
        "tools/list", mcp_types.PaginatedRequestParams, tools
    )
    lists: tuple[tuple[str, _Handler, str], ...] = (
        ("prompts/list", mcp._on_list_prompts, "prompts"),
        ("resources/list", mcp._on_list_resources, "resources"),
        (
            "resources/templates/list",
            mcp._on_list_resource_templates,
            "resource_templates",
        ),
    )
    for method, whole, member in lists:
        mcp._mcp_server.add_request_handler(
            method, mcp_types.PaginatedRequestParams, _paged(whole, member)
        )
