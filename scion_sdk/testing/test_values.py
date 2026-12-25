"""The environment of a conformance run: nothing real, and a test value for each setting.

A guard hears what Python code opens. It does not hear a driver written in another
language. So the run has nothing real to reach (SCION-CONNECTOR-CONTROL-R980): its
environment starts empty, its home and its settings folder are new, and every setting
whose name the connector's source reads gets a value that leads nowhere. That also
covers a setting with a real address as its default. The names come from the source,
which is read and never run.
"""

from __future__ import annotations

import os
import re
import secrets
import sys
from pathlib import Path

from scion_sdk.environment_census import census

__all__ = ["DUMMY_PREFIX", "NOWHERE", "clean_environment", "setting_value"]

#: No resolver ever answers for a name below ``invalid`` (RFC 2606).
NOWHERE = "backend.invalid"
#: Each dummy secret is new and random behind this, so it can never be a real one.
DUMMY_PREFIX = "conformance-dummy-"

_ADDRESS = re.compile(r"(^|_)(URLS?|URIS?|ENDPOINTS?|ORIGIN|ISSUER|API_BASE)$")
_HOST = re.compile(r"(^|_)(HOSTS?|HOSTNAME|SERVERS?|DOMAIN|ADDR|ADDRESS)$")
_SECRET = re.compile(r"(^|_)(TOKEN|SECRET|PASSWORD|PASSWD|PASS|KEY|COOKIE|DSN)$")
_USER = re.compile(r"(^|_)(USER|USERNAME|LOGIN|EMAIL|ACCOUNT)$")
_FILE = re.compile(r"(^|_)(KUBECONFIG|PATH|FILE|DIR|DIRECTORY|HOME|SOCK|SOCKET)$")
#: What stays unset: a switch, a number or a choice, which is no address and no
#: secret. ``DEMO_ITEMSTOOL`` switches a group of tools; a text there hides them.
_PLAIN = re.compile(
    r"(^|_)(ALLOW|BYPASS|DISABLED?|ENABLED?|MAX|MIN|USE|VERIFY)(_|$)"
    r"|(^|_)(BYTES|COUNT|DAYS|DEBUG|DIALECT|FLOW|HOURS|INGEST|INTERVAL|LEVEL|LIMIT|METHOD|MINUTES|MODE|MS"
    r"|NUMBER|PERCENT|PORT|PROFILE|RECORDS|REF|RETRIES|ROWS|S|SCHEME|SCOPES?|SECONDS|SIZE|SSL|THREADS|TIMEOUT"
    r"|TRANSPORT|TTL|TYPE|VERBOSE|VERSION|WORKERS|WRITES?)$"
    r"|TOOLS?$"
)


def setting_value(name: str, home: Path) -> str | None:
    """A value that leads nowhere, by what the name says; ``None`` leaves it unset.

    A name that says nothing gets a host name that no resolver knows: as an address
    it leads nowhere, and as a secret it opens nothing.
    """
    # An address first: unset, BYPASS_PROXY_URL would leave the default of the code.
    if _ADDRESS.search(name):
        return f"http://{NOWHERE}"
    if _PLAIN.search(name):
        return None
    if _HOST.search(name):
        return NOWHERE
    if _SECRET.search(name):
        return DUMMY_PREFIX + secrets.token_hex(8)
    if _USER.search(name):
        return "conformance"
    if _FILE.search(name):
        return str(home / "none" / name.lower())
    return NOWHERE


def bare_environment(home: Path) -> dict[str, str]:
    """What the interpreter and the SDK need, with every folder under ``home``."""
    settings = home / "settings"
    for folder in (settings, home / "tmp"):
        folder.mkdir(parents=True, exist_ok=True)
    values = {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "TMPDIR": str(home / "tmp"),
        "LANG": "C.UTF-8",
        "PATH": str(Path(sys.executable).parent),
        "PYTHON_DOTENV_DISABLED": "1",
        "KRB5CCNAME": str(home / "none" / "tickets"),
        "ARBORA_CONFIG_DIR": str(settings),
        "XDG_CONFIG_HOME": str(settings),
        "XDG_CACHE_HOME": str(home / "cache"),
        "XDG_DATA_HOME": str(home / "data"),
        "XDG_STATE_HOME": str(home / "state"),
    }
    needed = {
        "LD_LIBRARY_PATH": os.environ.get("LD_LIBRARY_PATH"),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT"),
    }
    return values | {name: value for name, value in needed.items() if value}


def clean_environment(package_root: Path, home: Path) -> dict[str, str]:
    """The whole environment for a run of the connector at ``package_root``."""
    values = {}
    for read in census(package_root):
        if read.kind == "read" and read.name:
            value = setting_value(read.name, home)
            if value is not None:
                values[read.name] = value
    # What the interpreter and the SDK need goes last, so no test value replaces it.
    return values | bare_environment(home)
