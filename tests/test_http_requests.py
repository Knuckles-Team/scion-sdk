"""Governed Requests-only compatibility session."""

import json
from pathlib import Path
from typing import Any

import pytest
import requests
from fastmcp import Client
from requests.adapters import BaseAdapter
from requests.models import Response

from scion_sdk.exceptions import RefusalError
from scion_sdk.http.client import AirgapViolation
from scion_sdk.http.requests import create_requests_session
from scion_sdk.mcp.server import create_mcp_server
from scion_sdk.tls import unverified
from scion_sdk.tls.resolve import resolve_tls_profile


class _Adapter(BaseAdapter):
    def __init__(self, *, redirect: bool = False) -> None:
        self.redirect = redirect
        self.calls: list[dict[str, Any]] = []

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> Response:
        self.calls.append({"url": request.url, **kwargs})
        response = Response()
        response.request = request
        response.url = request.url
        response.status_code = 302 if self.redirect else 200
        response._content = b""
        if self.redirect:
            response.headers["Location"] = "https://example.com/escaped"
        return response

    def close(self) -> None:
        pass


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.9")
def test_requests_session_default_timeout_verify_and_override() -> None:
    adapter = _Adapter()
    with create_requests_session(headers={"user-agent": "consumer/1"}) as session:
        session.mount("https://", adapter)
        assert session.trust_env is False
        assert session.get("https://example.com/").status_code == 200
        assert adapter.calls[0]["timeout"] == (5.0, 30.0)
        assert adapter.calls[0]["verify"] is True
        assert session.headers["User-Agent"] == "consumer/1"
        with pytest.raises(ValueError, match="TLS verification"):
            session.get("https://example.com/", verify=False)
        prepared = requests.Request("GET", "https://example.com/").prepare()
        with pytest.raises(ValueError, match="TLS verification"):
            session.send(prepared, verify=None)
        with pytest.raises(ValueError, match="timeout"):
            session.send(prepared, timeout=(1, None))
    assert len(adapter.calls) == 1
    with pytest.raises(ValueError, match="credential headers"):
        create_requests_session(headers={"Authorization": "synthetic"})


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.9")
def test_requests_session_airgap_blocks_redirect_and_proxy(monkeypatch: Any) -> None:
    monkeypatch.setenv("AIRGAP_MODE", "true")
    adapter = _Adapter(redirect=True)
    with create_requests_session() as session:
        session.mount("https://", adapter)
        with pytest.raises(AirgapViolation):
            session.get("https://127.0.0.1/start")
        assert [call["url"] for call in adapter.calls] == ["https://127.0.0.1/start"]
        session.proxies["https"] = "https://example.com:443"
        with pytest.raises(AirgapViolation):
            session.get("https://127.0.0.1/")
        session.proxies.clear()
        session.trust_env = True
        with pytest.raises(AirgapViolation):
            session.get("https://127.0.0.1/")
    assert len(adapter.calls) == 1


class _Redirect(_Adapter):
    """Answers the first request with a redirect to ``target``."""

    def __init__(self, status: int, target: str) -> None:
        super().__init__()
        self.status, self.target = status, target

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> Response:
        response = super().send(request, **kwargs)
        if len(self.calls) == 1:
            response.status_code = self.status
            response.headers["Location"] = self.target
        return response


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.14")
@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize(
    "target",
    [
        "https://other.example/landed",
        "https://api.example:8443/landed",
        "http://api.example/landed",
    ],
)
def test_a_redirect_to_another_origin_is_not_followed(status: int, target: str) -> None:
    adapter = _Redirect(status, target)
    with create_requests_session() as session:
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        session.headers["x-api-key"] = "made-up"
        with pytest.raises(RefusalError) as refused:
            session.post("https://api.example/start", data={"token": "made-up"})
    assert len(adapter.calls) == 1
    assert "landed" not in str(refused.value) and "made-up" not in str(refused.value)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.14")
def test_a_redirect_to_the_same_origin_is_followed_and_off_means_off() -> None:
    adapter = _Redirect(302, "https://api.example:443/landed")
    with create_requests_session() as session:
        session.mount("https://", adapter)
        assert session.get("https://api.example/start").status_code == 200
    assert [call["url"] for call in adapter.calls][1].endswith("/landed")
    adapter = _Redirect(302, "https://other.example/landed")
    with create_requests_session() as session:
        session.mount("https://", adapter)
        answer = session.get("https://api.example/start", allow_redirects=False)
    assert answer.status_code == 302 and len(adapter.calls) == 1


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.15")
def test_own_authority_key_headers_and_proxies_are_declared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    authority = tmp_path / "ca.pem"
    authority.write_text("made-up", encoding="utf-8")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    adapter = _Adapter()
    with create_requests_session(
        key_headers={"x-api-key": "made-up"}, ca_file=authority
    ) as session:
        session.mount("https://", adapter)
        session.get("https://api.example/")
        assert session.headers["x-api-key"] == "made-up"
        assert adapter.calls[0]["verify"] == str(authority)
        assert not adapter.calls[0]["proxies"]
    monkeypatch.setenv("NO_PROXY", "internal.example")
    adapter = _Adapter()
    with create_requests_session(environment_proxies=True) as session:
        session.mount("https://", adapter)
        session.get("https://api.example/")
        session.get("https://internal.example/")
    assert adapter.calls[0]["proxies"]["https"] == "http://proxy.example:3128"
    assert not adapter.calls[1]["proxies"]
    profile = resolve_tls_profile("demo", profile={"system_trust": True})
    for trust in ({"ca_file": authority}, {"unverified_setting": "DEMO_SSL_VERIFY"}):
        with pytest.raises(ValueError, match="states its own trust"):
            create_requests_session(tls=profile, **trust)
    for bad in (
        {"ca_file": tmp_path / "absent.pem"},
        {"ca_file": authority, "unverified_setting": "DEMO_SSL_VERIFY"},
        {"headers": {"x-api-key": "made-up"}},
    ):
        with pytest.raises(ValueError):
            create_requests_session(**bad)


@pytest.mark.spec("SCION-CONNECTOR-CONTROL-R780.15")
async def test_unverified_is_asked_for_by_name_and_shown_in_the_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(unverified, "_SETTINGS", set())
    unverified.note_unverified("OTHER_SSL_VERIFY")
    assert unverified.unverified_settings() == ["OTHER_SSL_VERIFY"]
    unverified._SETTINGS.clear()
    adapter = _Adapter()
    with create_requests_session(unverified_setting="DEMO_SSL_VERIFY") as session:
        session.mount("https://", adapter)
        session.get("https://api.example/")
    assert adapter.calls[0]["verify"] is False
    _, mcp, _ = create_mcp_server("demo-mcp", version="1.0.0", command_args=[])
    async with Client(mcp) as client:
        (status,) = await client.read_resource("connector://status")
    assert json.loads(status.text)["tls_unverified"] == "DEMO_SSL_VERIFY"
