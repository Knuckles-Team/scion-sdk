"""SQL Server transport honors a profile CA and refuses what the driver cannot do."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import pytest

from scion_sdk.source_connectors import _universal_connect
from scion_sdk.source_connectors._mssql_trust import (
    _MSSQL_TLS_KEYWORDS,
    mssql_trust_environment,
)
from scion_sdk.source_connectors.universal import UniversalConnector
from scion_sdk.tls.errors import TransportSecurityError

_DSN = "Driver={ODBC Driver 18 for SQL Server};Server=db.example.test;UID=u;PWD=p"


def _trust(**fields: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "proxy_url": None,
        "ca_bundle_path": None,
        "ca_directory": None,
        "client_cert_path": None,
        "client_bundle_path": None,
        "system_trust": False,
        "cleaned": [],
    }
    base.update(fields)
    trust = SimpleNamespace(**base)
    trust.cleanup = lambda: trust.cleaned.append(True)
    return trust


class _Cursor:
    description: ClassVar[list[Any]] = [("id",)]

    def __init__(self) -> None:
        self._rows: list[Any] = [(1,)]

    def execute(self, query: str, params: Any) -> None:
        self.query = query

    def fetchmany(self, size: int) -> list[Any]:
        rows, self._rows = self._rows, []
        return rows


class _Connection:
    def cursor(self) -> _Cursor:
        return _Cursor()

    def close(self) -> None:
        pass


def _connector(
    monkeypatch: pytest.MonkeyPatch, trust: SimpleNamespace, seen: dict[str, Any]
) -> UniversalConnector:
    def connect(connection: str) -> _Connection:
        seen["connection"] = connection
        seen["file"] = os.environ.get("SSL_CERT_FILE")
        seen["dir"] = os.environ.get("SSL_CERT_DIR")
        seen["pem"] = (
            Path(seen["file"]).read_text(encoding="utf-8") if seen["file"] else None
        )
        seen["cleaned_at_connect"] = list(trust.cleaned)
        return _Connection()

    monkeypatch.setattr(
        _universal_connect, "resolve_tls_profile", lambda *a, **k: trust
    )
    connector = UniversalConnector(_DSN, kind="mssql")
    monkeypatch.setattr(connector, "_driver", lambda: SimpleNamespace(connect=connect))
    return connector


@pytest.mark.spec("SCION-SOURCE-INGEST-R910")
@pytest.mark.spec("SCION-SOURCE-INGEST-R910.3")
def test_mssql_read_trusts_profile_ca_through_the_driver_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.setenv("SSL_CERT_DIR", "/ambient")
    bundle = tmp_path / "ca.pem"
    bundle.write_text("PEM-CA", encoding="utf-8")
    trust = _trust(ca_bundle_path=bundle, ca_directory=tmp_path)
    seen: dict[str, Any] = {}
    rows = _connector(monkeypatch, trust, seen).read("SELECT 1 AS id")
    assert rows == [{"id": 1}]
    assert seen["connection"].endswith(";Encrypt=yes;TrustServerCertificate=no")
    assert "ServerCertificate=" not in seen["connection"].replace(
        "TrustServerCertificate=", ""
    )
    assert seen["pem"] == "PEM-CA"
    assert seen["dir"] == str(tmp_path)
    # The environment is restored once the connect returns.
    assert "SSL_CERT_FILE" not in os.environ
    assert os.environ["SSL_CERT_DIR"] == "/ambient"
    assert str(bundle) not in seen["connection"]


@pytest.mark.spec("SCION-SOURCE-INGEST-R910.1")
def test_profile_ca_becomes_driver_trust_and_conflicts_refuse(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret_dir = tmp_path / "private-location"

    def refused(trust: SimpleNamespace, dsn: str = _DSN) -> str:
        connector = _connector(monkeypatch, trust, {})
        connector.dsn = dsn
        with pytest.raises(TransportSecurityError) as error:
            connector._connect()
        assert str(tmp_path) not in str(error.value)
        return str(error.value)

    assert refused(_trust(proxy_url="http://proxy.example.test")) == (
        "mssql_tls_profile_unsupported"
    )
    # The driver documents no general client certificate: refused, not faked.
    cert = tmp_path / "c.pem"
    cert.write_text("x", encoding="utf-8")
    assert refused(_trust(client_cert_path=cert)) == (
        "mssql_tls_client_certificate_unsupported"
    )
    for clause in (
        "TrustServerCertificate=yes",
        "ServerCertificate=/x.pem",
        "ClientCertificate=file:/x",
        "ClientKey=file:/y",
    ):
        assert refused(_trust(), f"{_DSN};{clause}") == "mssql_tls_profile_conflict"
    assert refused(_trust(ca_bundle_path=secret_dir / "missing.pem")) == (
        "mssql_tls_file_unreadable"
    )
    assert refused(_trust(ca_directory=secret_dir)) == "mssql_tls_file_unreadable"


@pytest.mark.spec("SCION-SOURCE-INGEST-R910.1")
def test_system_trust_is_kept_beside_the_profile_ca(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    system = tmp_path / "system.pem"
    system.write_text("SYSTEM", encoding="utf-8")
    monkeypatch.setattr(
        "scion_sdk.source_connectors._mssql_trust.ssl.get_default_verify_paths",
        lambda: SimpleNamespace(cafile=str(system), capath=None),
    )
    bundle = tmp_path / "ca.pem"
    bundle.write_text("PROFILE", encoding="utf-8")
    seen: dict[str, Any] = {}
    trust = _trust(ca_bundle_path=bundle, system_trust=True)
    _connector(monkeypatch, trust, seen)._connect()
    assert seen["pem"] == "SYSTEM\nPROFILE"


@pytest.mark.spec("SCION-SOURCE-INGEST-R910.2")
def test_trust_cleanup_runs_after_the_mssql_connect(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundle = tmp_path / "ca.pem"
    bundle.write_text("PEM", encoding="utf-8")
    trust = _trust(ca_bundle_path=bundle)
    seen: dict[str, Any] = {}
    _connector(monkeypatch, trust, seen)._connect()
    assert seen["cleaned_at_connect"] == []
    assert trust.cleaned == [True]
    # The combined bundle copy is gone once the connect returns.
    assert not Path(seen["file"]).exists()


@pytest.mark.spec("SCION-SOURCE-INGEST-R910.1")
def test_trust_environment_restores_the_variables_even_when_the_connect_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert {"servercertificate", "clientcertificate", "clientkey"} <= (
        _MSSQL_TLS_KEYWORDS
    )
    monkeypatch.setenv("SSL_CERT_FILE", "/ambient/file")
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    bundle = tmp_path / "ca.pem"
    bundle.write_text("PEM", encoding="utf-8")
    with (
        pytest.raises(RuntimeError),
        mssql_trust_environment(_trust(ca_bundle_path=bundle, ca_directory=tmp_path)),
    ):
        assert os.environ["SSL_CERT_FILE"] != "/ambient/file"
        raise RuntimeError("connect failed")
    assert os.environ["SSL_CERT_FILE"] == "/ambient/file"
    assert "SSL_CERT_DIR" not in os.environ
    # No profile CA leaves the environment untouched.
    with mssql_trust_environment(_trust()):
        assert os.environ["SSL_CERT_FILE"] == "/ambient/file"
