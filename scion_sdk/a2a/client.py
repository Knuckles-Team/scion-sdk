"""Bounded JSON-RPC client for one A2A exchange.

CONCEPT:SCION-CONNECTOR-CONTROL-R014.21

``message/send`` without waiting, then ``tasks/get`` polling until the task leaves a pending
state or the deadline passes. Failures come back as an :class:`A2AResult` with
a fixed message; remote error bodies are never echoed. Card and RPC responses
use identity encoding and are read incrementally under a 4 MiB limit.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from pydantic import ValidationError

from scion_sdk.http.egress_validation import (
    EgressDecision,
    validate_base_url,
)

from .models import A2AMessage, A2ATask, AgentCard

CARD_PATH = "/.well-known/agent-card.json"
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class _EgressError(Exception):
    """Raised when the A2A peer URL is not permitted for egress."""


def _check_egress(url: str) -> EgressDecision:
    """Validate that *url* is syntactically safe for egress.

    Uses :func:`~scion_sdk.http.egress_validation.validate_base_url`
    (no DNS resolution) because the transport may be injected for testing.
    The caller who controls the transport is responsible for preventing
    DNS rebinding after this point.
    """
    return validate_base_url(url, allow_loopback=False)


def _validate_rpc_response(data: Any, request_id: int) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0":
        raise ValueError("A2A response envelope is invalid")
    response_id = data.get("id")
    if not isinstance(response_id, int) or isinstance(response_id, bool):
        raise ValueError("A2A response id is invalid")
    if response_id != request_id or (("result" in data) == ("error" in data)):
        raise ValueError("A2A response does not match its request")
    if "error" in data and not isinstance(data["error"], dict):
        raise ValueError("A2A response error is invalid")
    return data


def _matching_task(data: Any, task_id: str) -> A2ATask:
    task = A2ATask.model_validate(data)
    if task.id != task_id:
        raise ValueError("A2A poll returned another task")
    return task


#: What is known about a failed send: the peer certainly did not receive the
#: message, refused it, ended its task without an answer, or none of those.
SendFailure = Literal["not_sent", "refused", "ended", "unknown"]

#: The only answers to a send that prove nothing was started.
_REFUSED_STATUSES = frozenset({400, 401, 403, 404, 405, 413, 415, 429})
_REFUSED_CODES = frozenset({-32700, -32600, -32601, -32602})


class _PeerRejected(Exception):
    """A peer rejected a request without exposing its error body."""

    def __init__(self, text: str, failure: SendFailure = "unknown") -> None:
        super().__init__(text)
        self.failure = failure


class _SendFailed(Exception):
    """``message/send`` itself failed on the way, with what that says."""

    def __init__(self, cause: httpx.HTTPError) -> None:
        super().__init__(type(cause).__name__)
        self.failure: SendFailure = "unknown"
        if isinstance(cause, httpx.ConnectError | httpx.ConnectTimeout):
            self.failure = "not_sent"
        elif (
            isinstance(cause, httpx.HTTPStatusError)
            and cause.response.status_code in _REFUSED_STATUSES
        ):
            self.failure = "refused"


@dataclass(frozen=True)
class A2AResult:
    content: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    #: ``None`` on success. Every failure after the peer accepted the task is
    #: ``unknown``, except a task that ended without an answer.
    failure: SendFailure | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


class A2AClient:
    """Call one remote A2A agent. Supply ``transport`` to reuse a host's egress."""

    def __init__(
        self,
        *,
        timeout: float = 300.0,
        poll_interval: float = 2.0,
        request_timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if timeout <= 0 or poll_interval <= 0 or request_timeout <= 0:
            raise ValueError("A2A client timeouts must be positive")
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.request_timeout = min(request_timeout, timeout)
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.request_timeout,
            transport=self._transport,
            follow_redirects=False,
        )

    def _egress_error(self, url: str, decision: EgressDecision) -> ValueError:
        return ValueError(f"A2A egress blocked for {url}: {decision.reason}")

    async def _ensure_allowed(self, url: str) -> str:
        """Validate *url* egress and return the resolved URL (or raise)."""
        decision = _check_egress(url)
        if not decision.allowed:
            raise self._egress_error(url, decision)
        return url

    @staticmethod
    async def _json(response: httpx.Response) -> Any:
        response.raise_for_status()
        encoding = response.headers.get("content-encoding", "identity").strip().lower()
        if encoding != "identity":
            raise ValueError("A2A response encoding is unsupported")
        if response.is_stream_consumed:
            if len(response.content) > _MAX_RESPONSE_BYTES:
                raise ValueError("A2A response exceeds its bound")
            return json.loads(response.content)
        body = bytearray()
        async for chunk in response.aiter_raw():
            if len(chunk) > _MAX_RESPONSE_BYTES - len(body):
                raise ValueError("A2A response exceeds its bound")
            body.extend(chunk)
        return json.loads(body)

    async def fetch_card(self, base_url: str) -> AgentCard | None:
        """Fetch and validate a peer's agent card; ``None`` when unusable."""
        try:
            base_url = await self._ensure_allowed(base_url)
        except ValueError:
            return None
        try:
            async with (
                asyncio.timeout(self.timeout),
                self._client() as client,
                client.stream(
                    "GET",
                    base_url.rstrip("/") + CARD_PATH,
                    headers={"Accept-Encoding": "identity"},
                ) as response,
            ):
                data = await self._json(response)
            return AgentCard.model_validate(data)
        except (
            httpx.HTTPError,
            httpx.StreamError,
            ValueError,
            ValidationError,
            TimeoutError,
        ):
            return None

    async def _rpc(
        self,
        client: httpx.AsyncClient,
        url: str,
        method: str,
        params: dict[str, Any],
        rid: int,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        payload = {"jsonrpc": "2.0", "method": method, "params": params, "id": rid}
        async with client.stream(
            "POST",
            url,
            json=payload,
            headers={"Accept-Encoding": "identity", **(extra_headers or {})},
        ) as response:
            data = await self._json(response)
        return _validate_rpc_response(data, rid)

    async def _exchange(
        self, client: httpx.AsyncClient, url: str, message: A2AMessage
    ) -> A2ATask:
        # A peer may refuse a send that waits, and a send without a key.
        try:
            sent = await self._rpc(
                client,
                url,
                "message/send",
                {"message": message.wire(), "configuration": {"blocking": False}},
                1,
                {"Idempotency-Key": message.message_id},
            )
        except httpx.HTTPError as exc:
            raise _SendFailed(exc) from exc
        if "error" in sent:
            code = sent["error"].get("code")
            proven = isinstance(code, int) and code in _REFUSED_CODES
            raise _PeerRejected(
                "A2A peer rejected the request", "refused" if proven else "unknown"
            )
        task = A2ATask.model_validate(sent.get("result"))
        task_id = task.id
        while task.pending:
            await asyncio.sleep(self.poll_interval)
            polled = await self._rpc(client, url, "tasks/get", {"id": task_id}, 2)
            if "error" in polled:
                raise _PeerRejected("A2A peer rejected task polling")
            task = _matching_task(polled.get("result"), task_id)
        return task

    async def send(
        self, url: str, text: str, *, message_id: str | None = None
    ) -> A2AResult:
        """Send one user text message and wait for the task's agent reply.

        ``message_id`` names the message and is its idempotency key; give the
        same one when the same message is sent again.
        """
        try:
            url = await self._ensure_allowed(url)
        except ValueError as exc:
            return A2AResult(error=f"A2A egress blocked ({exc})", failure="not_sent")
        message = A2AMessage.user_text(text)
        if message_id is not None:
            message = message.model_copy(update={"message_id": message_id})
        try:
            async with asyncio.timeout(self.timeout), self._client() as client:
                task = await self._exchange(client, url, message)
        except TimeoutError:
            return A2AResult(error="A2A execution deadline exceeded", failure="unknown")
        except _PeerRejected as exc:
            return A2AResult(error=str(exc), failure=exc.failure)
        except _SendFailed as exc:
            return A2AResult(
                error=f"A2A communication failed ({exc})", failure=exc.failure
            )
        except (httpx.HTTPError, httpx.StreamError, ValueError, ValidationError) as exc:
            return A2AResult(
                error=f"A2A communication failed ({type(exc).__name__})",
                failure="unknown",
            )
        content = task.reply_text()
        if task.status.state != "completed" or not content:
            state = task.status.state
            return A2AResult(
                error=f"A2A task ended {state}",
                failure="unknown" if state == "unknown" else "ended",
            )
        reply = task.last_agent_message()
        return A2AResult(
            content=content, metadata=dict(reply.metadata) if reply else {}
        )
