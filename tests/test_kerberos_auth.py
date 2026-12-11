"""Kerberos SPNEGO Negotiate auth: handshake, refusals, keytab lifecycle, declaration.

Every test drives a stub Negotiate server and a fake GSSAPI layer; no test
contacts a live KDC (SCION-CONNECTOR-CONTROL-R028.4.1).
"""

from __future__ import annotations

import os
import sys
from base64 import b64encode
from pathlib import Path
from typing import Any

import httpx
import pytest

from scion_sdk.auth import kerberos as kerberos_module
from scion_sdk.auth.declare import Kerberos, open_client
from scion_sdk.auth.kerberos import (
    KERBEROS_CONFIG_INCOMPLETE,
    KERBEROS_TICKET_FAILED,
    KERBEROS_UNAVAILABLE,
    KerberosAuth,
    KerberosConfigurationError,
    KerberosContext,
    KerberosGSS,
    KerberosTicketError,
    KerberosUnavailableError,
    kerberos_auth,
)
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse

_CLIENT_TOKEN = b"client-token"
_SERVER_TOKEN = b"server-token"
_CHALLENGE = {"WWW-Authenticate": "Negotiate"}
_SUCCESS_HEADERS = {
    "WWW-Authenticate": f"Negotiate {b64encode(_SERVER_TOKEN).decode('ascii')}"
}


class _ScriptedContext:
    """A GSSAPI context that walks a scripted list of output tokens."""

    def __init__(self, outputs: list[bytes | None]) -> None:
        self._outputs = list(outputs)
        self.steps: list[bytes | None] = []
        self.complete = False

    def step(self, token: bytes | None) -> bytes | None:
        self.steps.append(token)
        out = self._outputs.pop(0)
        if not self._outputs:
            self.complete = True
        return out


class _EndlessContext:
    """A context that never completes, so the bounded loop must stop it."""

    def __init__(self) -> None:
        self.steps: list[bytes | None] = []
        self.complete = False

    def step(self, token: bytes | None) -> bytes | None:
        self.steps.append(token)
        return b"endless-token"


class _ScriptedLayer:
    """A GSS layer that records its calls and hands back one scripted context."""

    def __init__(self, context: KerberosContext) -> None:
        self._context = context
        self.calls: list[dict[str, Any]] = []

    def negotiate_context(
        self,
        *,
        principal: str,
        keytab: str,
        cache: str,
        service: str,
        host: str,
        mutual: bool,
    ) -> KerberosContext:
        self.calls.append(
            {
                "principal": principal,
                "keytab": keytab,
                "cache": cache,
                "service": service,
                "host": host,
                "mutual": mutual,
            }
        )
        return self._context


class _RefusingLayer:
    """A GSS layer whose credential acquisition refuses with a named error."""

    def negotiate_context(
        self,
        *,
        principal: str,
        keytab: str,
        cache: str,
        service: str,
        host: str,
        mutual: bool,
    ) -> KerberosContext:
        raise KerberosTicketError(
            "the keytab or cache could not produce a ticket for this negotiation"
        )


class _RecordingLayer:
    """A GSS layer that records the keytab file it was handed."""

    def __init__(self) -> None:
        self.seen: dict[str, Any] = {}

    def negotiate_context(
        self,
        *,
        principal: str,
        keytab: str,
        cache: str,
        service: str,
        host: str,
        mutual: bool,
    ) -> KerberosContext:
        self.seen = {
            "keytab": keytab,
            "exists_during_acquire": bool(keytab) and os.path.isfile(keytab),
            "content": Path(keytab).read_bytes() if keytab else b"",
            "mode": os.stat(keytab).st_mode & 0o777 if keytab else 0,
        }
        return _ScriptedContext([_CLIENT_TOKEN, None])


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "TLS_PROFILE"):
        monkeypatch.delenv(name, raising=False)


def _serve(
    challenge: ScriptedResponse, success: ScriptedResponse
) -> ScriptedHttpServer:
    return ScriptedHttpServer(challenge, success)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R028.4.1")
def test_negotiate_handshake_sends_step_tokens_and_verifies_the_server() -> None:
    context = _ScriptedContext([_CLIENT_TOKEN, None])
    layer = _ScriptedLayer(context)
    gss: KerberosGSS = layer
    auth = kerberos_auth(
        principal="svc@Test", cache="FILE:test-cc", service="HTTP", gss=gss
    )
    assert isinstance(auth, KerberosAuth)
    with (
        _serve(
            ScriptedResponse(status=401, headers=_CHALLENGE),
            ScriptedResponse(status=200, body=b"ok", headers=_SUCCESS_HEADERS),
        ) as server,
        httpx.Client(base_url=server.base_url, auth=auth) as client,
    ):
        response = client.get("/protected")
    assert response.status_code == 200
    first, second = server.requests
    assert "authorization" not in first.headers
    assert second.headers["authorization"] == (
        f"Negotiate {b64encode(_CLIENT_TOKEN).decode('ascii')}"
    )
    assert context.steps == [None, _SERVER_TOKEN]
    assert context.complete
    assert layer.calls == [
        {
            "principal": "svc@Test",
            "keytab": "",
            "cache": "FILE:test-cc",
            "service": "HTTP",
            "host": "127.0.0.1",
            "mutual": True,
        }
    ]


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R028.4.1")
def test_kerberos_helper_refuses_incomplete_configuration() -> None:
    with pytest.raises(KerberosConfigurationError) as no_principal:
        kerberos_auth(principal="", keytab_ref="env://KERBEROS_KEYTAB")
    assert no_principal.value.code == KERBEROS_CONFIG_INCOMPLETE
    with pytest.raises(KerberosConfigurationError) as no_source:
        kerberos_auth(principal="svc@Test")
    assert no_source.value.code == KERBEROS_CONFIG_INCOMPLETE
    with pytest.raises(KerberosConfigurationError) as both_sources:
        kerberos_auth(
            principal="svc@Test", keytab_ref="env://KERBEROS_KEYTAB", cache="FILE:cc"
        )
    assert both_sources.value.code == KERBEROS_CONFIG_INCOMPLETE
    with pytest.raises(KerberosConfigurationError) as no_service:
        kerberos_auth(principal="svc@Test", cache="FILE:cc", service="  ")
    assert no_service.value.code == KERBEROS_CONFIG_INCOMPLETE


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R028.4.1")
def test_failed_ticket_refuses_with_a_named_error() -> None:
    auth = kerberos_auth(principal="svc@Test", cache="FILE:cc", gss=_RefusingLayer())
    with (
        _serve(
            ScriptedResponse(status=401, headers=_CHALLENGE),
            ScriptedResponse(status=200, body=b"ok"),
        ) as server,
        httpx.Client(base_url=server.base_url, auth=auth) as client,
        pytest.raises(KerberosTicketError) as refused,
    ):
        client.get("/protected")
    assert refused.value.code == KERBEROS_TICKET_FAILED

    endless = _EndlessContext()
    bounded = _ScriptedLayer(endless)
    challenge = ScriptedResponse(
        status=401,
        headers={"WWW-Authenticate": f"Negotiate {b64encode(b'next').decode()}"},
    )
    with (
        ScriptedHttpServer(*([challenge] * 16)) as server,
        httpx.Client(
            base_url=server.base_url,
            auth=kerberos_auth(principal="svc@Test", cache="FILE:cc", gss=bounded),
        ) as client,
        pytest.raises(KerberosTicketError) as unverified,
    ):
        client.get("/protected")
    assert unverified.value.code == KERBEROS_TICKET_FAILED
    assert len(server.requests) == kerberos_module._MAX_STEPS + 1


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R028.4.1")
def test_missing_gssapi_runtime_refuses_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "gssapi", None)
    auth = kerberos_auth(principal="svc@Test", cache="FILE:cc")
    with (
        _serve(
            ScriptedResponse(status=401, headers=_CHALLENGE),
            ScriptedResponse(status=200, body=b"ok"),
        ) as server,
        httpx.Client(base_url=server.base_url, auth=auth) as client,
        pytest.raises(KerberosUnavailableError) as missing,
    ):
        client.get("/protected")
    assert missing.value.code == KERBEROS_UNAVAILABLE
    assert "scion-sdk[kerberos]" in str(missing.value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R028.4.1")
def test_keytab_reference_resolves_and_the_temporary_keytab_is_removed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    keytab = tmp_path / "service.keytab"
    keytab.write_bytes(b"keytab-material")
    monkeypatch.setenv("KERBEROS_KEYTAB", str(keytab))
    layer = _RecordingLayer()
    auth = kerberos_auth(
        principal="svc@Test", keytab_ref="env://KERBEROS_KEYTAB", gss=layer
    )
    with (
        _serve(
            ScriptedResponse(status=401, headers=_CHALLENGE),
            ScriptedResponse(status=200, body=b"ok", headers=_SUCCESS_HEADERS),
        ) as server,
        httpx.Client(base_url=server.base_url, auth=auth) as client,
    ):
        assert client.get("/protected").status_code == 200
    assert layer.seen["keytab"] == str(keytab)
    assert layer.seen["content"] == b"keytab-material"
    assert keytab.exists(), "an existing keytab file is used as is and never removed"

    monkeypatch.setenv("KERBEROS_KEYTAB", b64encode(b"generated-material").decode())
    generated = _RecordingLayer()
    auth = kerberos_auth(
        principal="svc@Test", keytab_ref="env://KERBEROS_KEYTAB", gss=generated
    )
    with (
        _serve(
            ScriptedResponse(status=401, headers=_CHALLENGE),
            ScriptedResponse(status=200, body=b"ok", headers=_SUCCESS_HEADERS),
        ) as server,
        httpx.Client(base_url=server.base_url, auth=auth) as client,
    ):
        assert client.get("/protected").status_code == 200
    temporary = Path(str(generated.seen["keytab"]))
    assert generated.seen["exists_during_acquire"]
    assert generated.seen["content"] == b"generated-material"
    assert generated.seen["mode"] == 0o600
    assert not temporary.exists(), "the helper removes the temporary keytab"


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R028.4.1")
def test_declaration_builds_a_governed_negotiate_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("KERBEROS_PRINCIPAL", "svc@Test")
    layer = _ScriptedLayer(_ScriptedContext([_CLIENT_TOKEN, None]))
    monkeypatch.setattr(kerberos_module, "_GssApiLayer", lambda: layer)
    with (
        _serve(
            ScriptedResponse(status=401, headers=_CHALLENGE),
            ScriptedResponse(status=200, body=b"ok", headers=_SUCCESS_HEADERS),
        ) as server,
        open_client(
            base_url=server.base_url,
            auth=Kerberos(principal_env="KERBEROS_PRINCIPAL", cache="FILE:test-cc"),
            tls="demo",
            allow_plaintext=True,
        ) as managed,
    ):
        assert managed.client.get("/protected").status_code == 200
    assert layer.calls[0]["principal"] == "svc@Test"
    assert layer.calls[0]["cache"] == "FILE:test-cc"
