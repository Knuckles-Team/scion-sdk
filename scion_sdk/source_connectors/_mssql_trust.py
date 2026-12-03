"""Profile trust for the SQL Server ODBC driver (SCION-SOURCE-INGEST-R910).

Rows: R910.1 turns the profile CA into driver trust, R910.2 wires the resolved
profile into the connect call and removes the temporary bundle afterwards, and
R910.3 proves the path through ``UniversalConnector.read``.

ODBC Driver 18 validates the server certificate through OpenSSL, which reads the
``SSL_CERT_FILE`` and ``SSL_CERT_DIR`` variables. The driver has no keyword for
a CA chain, so the profile CA is placed in those variables for the connect call
only, under one lock, and the previous values are restored afterwards.
"""

from __future__ import annotations

import contextlib
import os
import ssl
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from scion_sdk.tls.errors import TransportSecurityError

__all__ = ["_MSSQL_TLS_KEYWORDS", "mssql_trust_environment"]

_MSSQL_TLS_KEYWORDS = frozenset(
    {"servercertificate", "clientcertificate", "clientkey", "hostnameincertificate"}
)
_LOCK = threading.Lock()
_VARIABLES = ("SSL_CERT_FILE", "SSL_CERT_DIR")


def _readable_file(path: Path) -> bytes:
    try:
        if not path.is_file():
            raise TransportSecurityError("mssql_tls_file_unreadable")
        return path.read_bytes()
    except OSError as exc:
        raise TransportSecurityError("mssql_tls_file_unreadable") from exc


@contextlib.contextmanager
def mssql_trust_environment(trust: Any) -> Iterator[None]:
    """Expose the profile CA to the driver while it connects."""
    bundle: Path | None = trust.ca_bundle_path
    directory: Path | None = trust.ca_directory
    if bundle is None and directory is None:
        yield
        return
    if directory is not None and not directory.is_dir():
        raise TransportSecurityError("mssql_tls_file_unreadable")
    paths = ssl.get_default_verify_paths()
    pem = _readable_file(bundle) if bundle is not None else b""
    with tempfile.TemporaryDirectory(prefix="scion-mssql-") as scratch:
        values: dict[str, str] = {}
        if bundle is not None:
            if trust.system_trust and paths.cafile:
                pem = _readable_file(Path(paths.cafile)) + b"\n" + pem
            combined = Path(scratch) / "ca.pem"
            combined.write_bytes(pem)
            combined.chmod(0o600)
            values["SSL_CERT_FILE"] = str(combined)
        if directory is not None:
            dirs = [str(directory)]
            if trust.system_trust and paths.capath:
                dirs.append(paths.capath)
            values["SSL_CERT_DIR"] = os.pathsep.join(dirs)
        with _LOCK:
            saved = {name: os.environ.get(name) for name in _VARIABLES}
            os.environ.update(values)
            try:
                yield
            finally:
                for name, value in saved.items():
                    if value is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = value
