"""Pagination iterators for fleet HTTP clients.

CONCEPT:MERISTEM-ECO.ui.fleet-http-client-library — Fleet HTTP Client Library

Five pagination dialects cover the fleet's upstream APIs:

* ``cursor`` — a cursor token sent as a query param, with the next cursor at
  a dotted path in the response body;
* ``page`` — page-number / page-size params, stopping on a short page;
* ``offset`` — offset / limit params, advancing by the items received;
* ``link`` — RFC 5988 ``Link: <...>; rel="next"`` headers (Okta, GitHub),
  confined to the first request's origin;
* ``since_id`` — keyset pagination resuming from the last record's id;
* ``next_url`` — an absolute or relative next-page URL at a dotted path in
  the response body (``next`` by default), resolved against the request URL.
  Every followed URL must keep the first request's scheme, host and port, or
  :class:`PaginationOriginError` is raised. A repeated URL ends the sweep.

Relationship to the KG-2.59 ``mcp_tool`` source connector: that connector
also paginates (``cursor``/``page`` modes), but its machinery is interwoven
with MCP tool-argument rendering (dotted *param* paths, ``params_style``
JSON encoding), SQL keyset bootstrapping, and record→document conversion —
none of which exist at the HTTP layer — while this module needs HTTP-only
affordances (``Link`` response headers, absolute next-URLs) that MCP tool
results never carry. Extracting a shared core would reduce both sides to a
trivial advance-loop wrapped in adapter layers, so this is a documented
parallel implementation; the cursor semantics (param + dotted response
path, stop-on-falsy) deliberately match ``mcp_tool`` so configurations
translate 1:1.

The iterators are transport-agnostic: they drive a ``fetch_page`` callable
``(endpoint, params) -> (data, headers)`` supplied by
:meth:`scion_sdk.httpsupport.BaseApiClient.paginate` (sync) or
:meth:`scion_sdk.httpsupport.AsyncBaseApiClient.paginate` (async), and are
trivially fed by a fake in tests.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from threading import Lock
from typing import Any

from scion_sdk.httpsupport.pagination_iteration import (
    _iterate,
    _iterate_async,
)
from scion_sdk.httpsupport.pagination_walk import (
    PAGINATION_MODES,
    PaginationOriginError,
    _PageWalk,
)

from .pagination_page import PaginationPageError

__all__ = [
    "AsyncPaginationIterator",
    "PaginationIterator",
    "PaginationOriginError",
    "PaginationPageError",
]

#: A page fetch: ``(endpoint_or_url, params) -> (parsed_data, headers)``.
FetchPage = Callable[[str, dict[str, Any] | None], tuple[Any, Mapping[str, str]]]
AsyncFetchPage = Callable[
    [str, dict[str, Any] | None], Awaitable[tuple[Any, Mapping[str, str]]]
]


class _PaginationConfig:
    """Shared configuration / bookkeeping for both iterator variants."""

    def __init__(
        self,
        endpoint: str,
        *,
        mode: str = "cursor",
        params: dict[str, Any] | None = None,
        items_path: str = "",
        max_items: int = 1000,
        max_pages: int = 100,
        cursor_param: str = "cursor",
        cursor_path: str = "next_cursor",
        page_param: str = "page",
        page_size_param: str = "page_size",
        page_size: int | None = None,
        start_page: int = 1,
        offset_param: str = "offset",
        limit_param: str = "limit",
        since_param: str = "since_id",
        id_field: str = "id",
        next_path: str = "next",
        base_url: str | None = None,
    ) -> None:
        if mode not in PAGINATION_MODES:
            raise ValueError(f"mode must be one of {PAGINATION_MODES}, got {mode!r}")
        self._iteration_lock = Lock()
        self._mode = mode
        self._params = params
        self._cursor_param = cursor_param
        self._cursor_path = cursor_path
        self._page_param = page_param
        self._page_size_param = page_size_param
        self._page_size = page_size
        self._start_page = start_page
        self._offset_param = offset_param
        self._limit_param = limit_param
        self._since_param = since_param
        self._id_field = id_field
        self._next_path = next_path
        self._base_url = base_url
        self.endpoint = endpoint
        self.items_path = items_path
        self.max_items = max(0, int(max_items))
        self.max_pages = max(1, int(max_pages))
        #: Set during iteration; inspect after the loop completes.
        self.truncated = False
        self.pages_fetched = 0
        self.items_yielded = 0
        self.next_cursor: str | None = None

    def _new_walk(self) -> _PageWalk:
        return _PageWalk(
            self.endpoint,
            mode=self._mode,
            params=self._params,
            cursor_param=self._cursor_param,
            cursor_path=self._cursor_path,
            page_param=self._page_param,
            page_size_param=self._page_size_param,
            page_size=self._page_size,
            start_page=self._start_page,
            offset_param=self._offset_param,
            limit_param=self._limit_param,
            since_param=self._since_param,
            id_field=self._id_field,
            next_path=self._next_path,
            base_url=self._base_url,
        )

    def _begin(self, walk: _PageWalk) -> None:
        self.truncated = False
        self.pages_fetched = 0
        self.items_yielded = 0
        self.next_cursor = None
        self._budget = self.max_items
        self._walk = walk

    def _consume_page(
        self, items: list[Any], data: Any, headers: Mapping[str, str]
    ) -> tuple[list[Any], tuple[str, dict[str, Any]] | None]:
        """Apply budgets; a sliced page has no safe next-page cursor."""
        self.pages_fetched += 1
        next_request = self._walk.advance(items, data, headers)
        to_yield = items
        if len(items) > self._budget:
            to_yield = items[: self._budget]
            self._walk.next_cursor = None
            self.truncated = True
            next_request = None
        self._budget -= len(to_yield)
        self.items_yielded += len(to_yield)
        if next_request is not None and self._budget <= 0:
            self.truncated = True
            next_request = None
        if next_request is not None and self.pages_fetched >= self.max_pages:
            self.truncated = True
            next_request = None
        if self._walk.loop_detected:
            self.truncated = True
        self.next_cursor = self._walk.next_cursor
        return to_yield, next_request


class PaginationIterator(_PaginationConfig):
    """Iterate records across pages of a paginated HTTP collection.

    Built by :meth:`scion_sdk.httpsupport.BaseApiClient.paginate`; iterating
    yields individual records lazily. After iteration, ``truncated``,
    ``pages_fetched``, ``items_yielded`` and ``next_cursor`` describe the
    sweep (Okta-style resume semantics).

    Args:
        fetch_page: ``(endpoint, params) -> (data, headers)`` page fetcher.
        endpoint: Collection endpoint (relative to the client's base URL).
        mode: One of ``cursor`` / ``page`` / ``offset`` / ``link`` /
            ``since_id`` (see module docstring).
        params: Base query parameters sent with every page.
        items_path: Dotted path to the record list inside the response body;
            empty when the body *is* the list; other shapes raise PaginationPageError.
        max_items: Overall record budget (yields stop and ``truncated`` is
            set when reached).
        max_pages: Page-fetch budget.
        cursor_param / cursor_path: Cursor request param and dotted response
            path (``cursor`` mode).
        page_param / page_size_param / page_size / start_page: ``page`` mode.
        offset_param / limit_param: ``offset`` mode (shares ``page_size``).
        since_param / id_field: ``since_id`` keyset mode.
        next_path: Dotted body path of the next URL (``next_url`` mode).
        base_url: Makes a relative endpoint absolute for ``next_url`` or
            ``link`` mode. The first request fixes the allowed origin.

    Raises:
        PaginationOriginError: a URL has credentials, is malformed, or leaves
            the first request's origin in ``next_url`` or ``link`` mode.
    """

    def __init__(self, fetch_page: FetchPage, endpoint: str, **options: Any) -> None:
        super().__init__(endpoint, **options)
        self._fetch_page = fetch_page

    def __iter__(self) -> Any:
        return _iterate(self)

    def collect(self) -> dict[str, Any]:
        """Drain the iterator into an Okta-style collection envelope."""
        items = list(self)
        return {
            "data": items,
            "count": len(items),
            "truncated": self.truncated,
            "next_cursor": self.next_cursor,
        }


class AsyncPaginationIterator(_PaginationConfig):
    """Async twin of :class:`PaginationIterator` (``async for`` records)."""

    def __init__(
        self, fetch_page: AsyncFetchPage, endpoint: str, **options: Any
    ) -> None:
        super().__init__(endpoint, **options)
        self._fetch_page = fetch_page

    def __aiter__(self) -> Any:
        return _iterate_async(self)

    async def collect(self) -> dict[str, Any]:
        """Drain the iterator into an Okta-style collection envelope."""
        items = [item async for item in self]
        return {
            "data": items,
            "count": len(items),
            "truncated": self.truncated,
            "next_cursor": self.next_cursor,
        }
