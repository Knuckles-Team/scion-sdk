"""The verifier of a connector process: the proof is redeemed at its issuer (SCION-CONNECTOR-CONTROL-R986).

One request per proof, ``POST <issuer>/api/v1/ops/approvals.redeem`` with the
connector's own token: a token file the platform rotates, read for every
redemption, or a client-credentials grant. The issuer consumes the proof before it
answers, so the request is never sent twice: a lost or unclear answer refuses the
call before any effect, and a new call needs a new approval. The issuer's address
and this process's identity come from the deployment configuration only, never
from the call, its metadata or a redirect.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from scion_sdk.auth.client_credentials import ClientCredentialsTokenProvider
from scion_sdk.config import setting
from scion_sdk.http.client import build_http_client
from scion_sdk.http.options import HttpClientOptions
from scion_sdk.http.retry import RetryPolicy
from scion_sdk.identity import ANONYMOUS_ACTOR, SYSTEM_ACTOR
from scion_sdk.mcp.approval import (
    ApprovalProof,
    ApprovalVerdict,
    Dispatcher,
    approval_verifier,
    set_approval_verifier,
)
from scion_sdk.mcp.approval_voucher import _take_voucher_key

__all__ = ["RedeemingVerifier", "install_configured_verifier"]

_PATH = "/api/v1/ops/approvals.redeem"
_TIMEOUT_SECONDS = 5.0
#: Visible ASCII only: anything else would end up in a client's error text.
_TOKEN = re.compile(r"[!-~]{1,16384}")
_DISPATCHER = (
    "CONNECTOR_APPROVAL_DISPATCHER_ISSUER",
    "CONNECTOR_APPROVAL_DISPATCHER_TENANT",
    "CONNECTOR_APPROVAL_DISPATCHER",
)
_REQUIRED = ("CONNECTOR_APPROVAL_URL", "CONNECTOR_APPROVAL_CONNECTOR")
_GRANT = (
    "CONNECTOR_APPROVAL_TOKEN_URL",
    "CONNECTOR_APPROVAL_CLIENT_ID",
    "CONNECTOR_APPROVAL_CLIENT_SECRET_REF",
    "CONNECTOR_APPROVAL_AUDIENCE",
)


class RedeemingVerifier:
    """Redeems a proof at the configured issuer.

    Args:
        client: A client of the issuer's base URL that retries nothing.
        token: Gives the connector's own current token.
        connector: The server registration this process is.
        dispatch_principal: The issuer's principal that may call for another caller.
    """

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        token: Callable[[], str],
        connector: str,
        dispatch_principal: Dispatcher | None = None,
    ) -> None:
        self._client = client
        self._token = token
        self.connector: str | None = connector
        self.dispatch_principal = dispatch_principal

    async def redeem(self, proof: ApprovalProof) -> ApprovalVerdict | None:
        """The verdict, ``None`` for the issuer's refusal; raises when unclear."""
        redemption = uuid.uuid4().hex
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            token = await asyncio.to_thread(self._token)
            if not _TOKEN.fullmatch(token):
                raise ValueError("the connector's token is unusable")
            response = await self._client.post(
                _PATH,
                json={**proof.model_dump(mode="json"), "redemption_id": redemption},
                headers={"Authorization": f"Bearer {token}"},
                follow_redirects=False,
            )
        return _verdict(response, proof.approval_id, redemption)


def _verdict(
    response: httpx.Response, approval_id: str, redemption: str
) -> ApprovalVerdict | None:
    """Read the answer; only the exact yes and the issuer's refusal are clear."""
    body: Any = response.json()
    if not isinstance(body, dict):
        raise ValueError("the issuer's answer is not an object")
    error = body.get("error")
    if body.get("ok") is False and isinstance(error, dict):
        if error.get("code") == "APPROVAL_REQUIRED":
            return None
        raise ValueError("the issuer could not answer")
    result = body.get("result")
    if (
        response.status_code != 200
        or body.get("ok") is not True
        or not isinstance(result, dict)
        or result.get("verdict") != "approved"
        or result.get("approval_id") != approval_id
        or result.get("redemption_id") != redemption
    ):
        raise ValueError("the issuer's answer is not a yes for this redemption")
    # The verdict model refuses a missing or wrongly typed fact.
    return ApprovalVerdict.model_validate(result)


def _values(names: tuple[str, ...]) -> list[str]:
    # Each name is read literally, so the environment declaration can see it.
    read = {
        "CONNECTOR_APPROVAL_URL": setting("CONNECTOR_APPROVAL_URL", ""),
        "CONNECTOR_APPROVAL_CONNECTOR": setting("CONNECTOR_APPROVAL_CONNECTOR", ""),
        "CONNECTOR_APPROVAL_TOKEN_FILE": setting("CONNECTOR_APPROVAL_TOKEN_FILE", ""),
        "CONNECTOR_APPROVAL_TOKEN_URL": setting("CONNECTOR_APPROVAL_TOKEN_URL", ""),
        "CONNECTOR_APPROVAL_CLIENT_ID": setting("CONNECTOR_APPROVAL_CLIENT_ID", ""),
        "CONNECTOR_APPROVAL_CLIENT_SECRET_REF": setting(
            "CONNECTOR_APPROVAL_CLIENT_SECRET_REF", ""
        ),
        "CONNECTOR_APPROVAL_AUDIENCE": setting("CONNECTOR_APPROVAL_AUDIENCE", ""),
        "CONNECTOR_APPROVAL_DISPATCHER": setting("CONNECTOR_APPROVAL_DISPATCHER", ""),
        "CONNECTOR_APPROVAL_DISPATCHER_ISSUER": setting(
            "CONNECTOR_APPROVAL_DISPATCHER_ISSUER", ""
        ),
        "CONNECTOR_APPROVAL_DISPATCHER_TENANT": setting(
            "CONNECTOR_APPROVAL_DISPATCHER_TENANT", ""
        ),
    }
    return [str(read[name] or "").strip() for name in names]


def _require(names: tuple[str, ...]) -> list[str]:
    values = _values(names)
    if missing := [
        name for name, value in zip(names, values, strict=True) if not value
    ]:
        raise ValueError(f"approval issuer is half configured; set {missing}")
    return values


def _token_source() -> Callable[[], str]:
    """The token file when one is named, else the client-credentials grant."""
    if path := _values(("CONNECTOR_APPROVAL_TOKEN_FILE",))[0]:
        return lambda: Path(path).read_text(encoding="utf-8").strip()
    token_url, client_id, secret_ref, audience = _require(_GRANT)
    once = RetryPolicy(max_attempts=1)
    return ClientCredentialsTokenProvider(
        token_url=token_url,
        client_id=client_id,
        client_secret_ref=secret_ref,
        audience=audience,
        http_client=build_http_client(
            HttpClientOptions(base_url=token_url, timeout=_TIMEOUT_SECONDS, retry=once)
        ),
    ).get_token


def _dispatcher() -> Dispatcher | None:
    if not any(_values(_DISPATCHER)):
        return None
    dispatcher = Dispatcher(*_require(_DISPATCHER))
    if dispatcher.actor_id in {SYSTEM_ACTOR.actor_id, ANONYMOUS_ACTOR.actor_id}:
        raise ValueError("the dispatcher cannot be the local or anonymous caller")
    return dispatcher


def _configured() -> RedeemingVerifier | None:
    named: tuple[str, ...] = (
        *_REQUIRED,
        *_GRANT,
        *_DISPATCHER,
        "CONNECTOR_APPROVAL_TOKEN_FILE",
    )
    if _take_voucher_key():
        # A voucher needs the name of the registration, but no issuer.
        named = tuple(name for name in named if name != "CONNECTOR_APPROVAL_CONNECTOR")
    if not any(_values(named)):
        return None
    url, connector = _require(_REQUIRED)
    once = RetryPolicy(max_attempts=1)
    client = build_http_client(
        HttpClientOptions(base_url=url, timeout=_TIMEOUT_SECONDS, retry=once),
        async_=True,
    )
    return RedeemingVerifier(
        client=client,
        token=_token_source(),
        connector=connector,
        dispatch_principal=_dispatcher(),
    )


def install_configured_verifier() -> None:
    """Install the standard verifier when the deployment configures an issuer.

    A verifier the host already installed stays. Nothing configured installs
    nothing, so destructive tools stay closed.

    Raises:
        ValueError: only part of the settings is given, or an address is not https.
    """
    if approval_verifier() is None and (verifier := _configured()) is not None:
        set_approval_verifier(verifier)
