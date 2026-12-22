"""Generic paginated REST/JSON document-source connector.

CONCEPT:MERISTEM-ECO.connector.document-source-framework — reference ``Load`` + ``Poll`` connector.
CONCEPT:MERISTEM-ECO.connector.incremental-poll-watermark — cursor-based incremental poll.

Fetches a JSON list endpoint and maps each record to a :class:`SourceDocument`
via a declarative field map (``id_field`` / ``title_field`` / ``text_field`` /
``updated_field``). Pagination follows either a ``next_url`` field or a cursor
field echoed back as a query parameter. ``httpx`` is imported lazily; tests inject
a transport (``httpx.MockTransport``) or a ``fetch_fn`` so no network is required.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from urllib.parse import urljoin

from scion_sdk.access_notice import configured_access

from ..base import (
    CheckpointedBatch,
    ConnectorCheckpoint,
    LoadConnector,
    PollConnector,
    SourceDocument,
    default_external_access,
)
from ..http_safety import (
    normalize_allowed_hosts,
    require_safe_source_url,
)
from ..registry import register_source
from ._rest_support import JsonFetchFn, _cursor_value, _dig, _make_httpx_fetch


@register_source("rest")
class RestJsonConnector(LoadConnector, PollConnector):
    """Map a paginated JSON list endpoint to documents.

    CONCEPT:MERISTEM-ECO.connector.document-source-framework.

    Config:
        url: List endpoint (required).
        records_field: Dotted path to the array of records (default: the body is
            itself the array).
        id_field / title_field / text_field / updated_field: dotted field maps.
        cursor_field: Record/response field carrying the next-page cursor.
        cursor_param: Query parameter name to send the cursor back as.
        next_url_field: Response field carrying an absolute next-page URL.
        params: Static query params sent on every request.
        max_pages: Page cap (default 50).
        fetch_fn / transport / headers: offline/test injection + auth headers.
    """

    provider = "REST/JSON"

    def configure(
        self,
        *,
        url: str = "",
        records_field: str = "",
        id_field: str = "id",
        title_field: str = "title",
        text_field: str = "text",
        updated_field: str = "",
        cursor_field: str = "",
        cursor_param: str = "cursor",
        next_url_field: str = "",
        params: dict[str, Any] | None = None,
        max_pages: int = 50,
        fetch_fn: JsonFetchFn | None = None,
        transport: Any = None,
        headers: dict[str, str] | None = None,
        allowed_private_hosts: list[str] | None = None,
        allowed_redirect_hosts: list[str] | None = None,
        allowed_pagination_hosts: list[str] | None = None,
        max_response_bytes: int = 10 * 1024 * 1024,
        access: dict[str, Any] | None = None,
        **_: object,
    ) -> None:
        if not url:
            raise ValueError("RestJsonConnector requires a 'url'")
        self._allowed_private_hosts = list(allowed_private_hosts or [])
        self._base_host = require_safe_source_url(
            url,
            allowed_private_hosts=self._allowed_private_hosts,
            resolve_dns=False,
        )
        self._pagination_hosts = {
            self._base_host,
            *normalize_allowed_hosts(allowed_pagination_hosts),
        }
        self.url = url
        self.records_field = records_field
        self.id_field = id_field
        self.title_field = title_field
        self.text_field = text_field
        self.updated_field = updated_field
        self.cursor_field = cursor_field
        self.cursor_param = cursor_param
        self.next_url_field = next_url_field
        self.params = dict(params or {})
        if len(self.params) > 100:
            raise ValueError("RestJsonConnector accepts at most 100 static parameters")
        self.max_pages = min(10_000, max(1, int(max_pages)))
        self.external_access = (
            configured_access(access, source="rest", applied=False)
            or default_external_access()
        )
        self._fetch = fetch_fn or _make_httpx_fetch(
            transport,
            headers,
            allowed_private_hosts=self._allowed_private_hosts,
            allowed_redirect_hosts=list(allowed_redirect_hosts or []),
            max_response_bytes=max_response_bytes,
        )

    def health_check(self) -> bool:
        return bool(self.url)

    def _records(self, body: Any) -> list[dict[str, Any]]:
        data = _dig(body, self.records_field) if self.records_field else body
        if not isinstance(data, list):
            raise ValueError("REST source records path must resolve to a list")
        if any(not isinstance(record, dict) for record in data):
            raise ValueError("REST source page contains a non-object record")
        return data

    def _to_document(self, record: dict[str, Any]) -> SourceDocument:
        rid = _dig(record, self.id_field)
        text = _dig(record, self.text_field)
        if (
            not isinstance(rid, (str, int))
            or isinstance(rid, bool)
            or not str(rid).strip()
        ):
            raise ValueError("REST source record has an invalid identity")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("REST source record has invalid text")
        title = _dig(record, self.title_field)
        updated = _dig(record, self.updated_field) if self.updated_field else None
        return SourceDocument(
            id=str(rid),
            source_uri=self.url,
            title=str(title) if title else str(rid),
            text=text,
            doc_type="record",
            metadata={"source_system": "rest"},
            external_access=self.external_access.model_copy(deep=True),
            updated_at=str(updated) if updated is not None else None,
        )

    def _next_cursor(self, body: Any, records: list[dict[str, Any]]) -> str | None:
        """Resolve the next-page cursor from the response or the last record."""
        if not self.cursor_field:
            return None
        top = _cursor_value(_dig(body, self.cursor_field))
        if top is not None:
            return top
        if records:
            return _cursor_value(_dig(records[-1], self.cursor_field))
        return None

    def _page(
        self, url: str, cursor: str | None
    ) -> tuple[list[SourceDocument], str | None, str | None]:
        """Fetch one page → ``(documents, next_url, next_cursor)``."""
        page_host = require_safe_source_url(
            url,
            allowed_private_hosts=self._allowed_private_hosts,
            resolve_dns=False,
        )
        if page_host not in self._pagination_hosts:
            raise ValueError("Cross-host REST pagination is not permitted")
        params = dict(self.params)
        if cursor and self.cursor_param:
            params[self.cursor_param] = cursor
        body = self._fetch(url, params)
        records = self._records(body)
        docs = [self._to_document(record) for record in records]
        next_url = _dig(body, self.next_url_field) if self.next_url_field else None
        if next_url:
            next_url = urljoin(url, str(next_url))
            next_host = require_safe_source_url(
                next_url,
                allowed_private_hosts=self._allowed_private_hosts,
                resolve_dns=False,
            )
            if next_host not in self._pagination_hosts:
                raise ValueError("Cross-host REST pagination is not permitted")
        next_cursor = self._next_cursor(body, records)
        return docs, (str(next_url) if next_url else None), next_cursor

    # -- LoadConnector -----------------------------------------------------

    def load(self) -> Iterator[SourceDocument]:
        url: str | None = self.url
        cursor: str | None = None
        pages = 0
        while url and pages < self.max_pages:
            docs, next_url, next_cursor = self._page(url, cursor)
            yield from docs
            pages += 1
            if next_url:
                url, cursor = next_url, None
            elif next_cursor:
                url, cursor = self.url, next_cursor
            else:
                break

    # -- PollConnector -----------------------------------------------------

    def poll(self, checkpoint: ConnectorCheckpoint | None = None) -> CheckpointedBatch:
        """Fetch the next page only, carrying the cursor across calls.

        CONCEPT:MERISTEM-ECO.connector.incremental-poll-watermark — each ``poll`` advances one page; ``has_more`` and the
        ``cursor`` in the returned checkpoint drive the drain loop.
        """
        cursor = checkpoint.cursor if checkpoint else None
        url = (checkpoint.state.get("url") if checkpoint else None) or self.url
        docs, next_url, next_cursor = self._page(url, cursor)
        if next_url:
            cp = ConnectorCheckpoint(
                has_more=True, cursor=None, state={"url": next_url}
            )
        elif next_cursor:
            cp = ConnectorCheckpoint(
                has_more=True, cursor=next_cursor, state={"url": self.url}
            )
        else:
            cp = ConnectorCheckpoint(has_more=False)
        return CheckpointedBatch(documents=docs, checkpoint=cp)
