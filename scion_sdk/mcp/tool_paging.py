"""Serve each list of a server in bounded pages.

SCION-CONNECTOR-CONTROL-R915. A connector with one tool per upstream operation
lists thousands of tools; one response of that size exceeds the event limit a
hosting client reads. This helper pages ``tools/list``, ``prompts/list``,
``resources/list`` and ``resources/templates/list`` after visibility filtering.
A page holds at most :data:`MAX_PAGE_ENTRIES` entries and :data:`MAX_PAGE_BYTES`
of encoded descriptors, whichever comes first; one oversized descriptor is a page
of its own. The library's own ``list_page_size`` counts entries only and its
cursor is a bare offset, so a changed list would skip or repeat entries. Here the
cursor is opaque and bound to the content of the list; another list answers
invalid params, so the client restarts the listing.

No list is kept between two pages. What a caller sees depends on the session, the
sign-in and the protocol version, and a kept list could reach another caller.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Any

import mcp_types
from fastmcp.server.dependencies import bind_request_context
from fastmcp.utilities.versions import dedupe_with_versions
from mcp.server.context import ServerRequestContext
from mcp.shared.exceptions import MCPError

__all__ = [
    "MAX_PAGE_BYTES",
    "MAX_PAGE_ENTRIES",
    "decode_cursor",
    "encode_cursor",
    "install_list_paging",
    "page_entries",
]

MAX_PAGE_ENTRIES = 1_000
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


def page_entries(
    entries: list[Any], cursor: str | None
) -> tuple[list[Any], str | None]:
    """One page of ``entries`` from ``cursor`` and the next cursor, or ``None``."""
    digest, sizes = hashlib.sha256(), []
    for entry in entries:
        body = entry.model_dump_json(by_alias=True, exclude_none=True).encode()
        digest.update(b"%d:" % len(body) + body)
        sizes.append(len(body))
    revision = digest.hexdigest()[:16]
    start = decode_cursor(cursor, revision) if cursor else 0
    if start > len(entries):
        raise _stale()
    end, used = start, 0
    while end < len(entries) and end - start < MAX_PAGE_ENTRIES:
        if end > start and used + sizes[end] > MAX_PAGE_BYTES:
            break
        used += sizes[end]
        end += 1
    next_cursor = encode_cursor(revision, end) if end < len(entries) else None
    return entries[start:end], next_cursor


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

    async def tools(
        ctx: ServerRequestContext, _params: mcp_types.PaginatedRequestParams | None
    ) -> mcp_types.ListToolsResult:
        with bind_request_context(ctx):
            found = dedupe_with_versions(list(await mcp.list_tools()), lambda t: t.name)
            return mcp_types.ListToolsResult(
                tools=[tool.to_mcp_tool(name=tool.name) for tool in found]
            )

    lists: tuple[tuple[str, _Handler, str], ...] = (
        ("tools/list", tools, "tools"),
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
