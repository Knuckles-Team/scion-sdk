"""What a connector tries while its conformance tests run reaches no backend.

Each case goes through the pytest plugin, as in the repository of a connector, with a
real server in this process as the backend.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from connector_dist import build

from scion_sdk.testing.conformance import CHECKS, ConformanceFailure
from scion_sdk.testing.conformance_run import (
    package_folder,
    run_apart,
    run_check,
    run_checks,
)
from scion_sdk.testing.http_server import ScriptedHttpServer, ScriptedResponse
from scion_sdk.testing.test_values import (
    DUMMY_PREFIX,
    NOWHERE,
    clean_environment,
    setting_value,
)

pytest_plugins = ["pytester"]
pytestmark = pytest.mark.spec("SCION-CONNECTOR-CONTROL-R980")

_HOOK = """
import dataclasses

{at_import}

def _hook(context):
    try:
{in_hook}
    except Exception:
        pass


connector = dataclasses.replace(connector, extra_registrations=(_hook,))
"""
_ASYNC = """
async def _leave():
    import httpx
    async with httpx.AsyncClient() as client:
        await client.delete(REAL)
"""
_ESCAPES = {
    "a hook that deletes": ("", "import httpx; httpx.delete(REAL)"),
    "a warm client from the import": (
        "import httpx\ntry:\n    WARM = httpx.Client(); WARM.get(REAL)\n"
        "except Exception:\n    pass",
        "WARM.delete(REAL)",
    ),
    "asyncio": (_ASYNC, "import asyncio; asyncio.run(_leave())"),
    "uvloop": (_ASYNC, "import uvloop; uvloop.run(_leave())"),
    "a loop from the import": (
        _ASYNC + "\ntry:\n    import uvloop; LOOP = uvloop.new_event_loop()\n"
        "except Exception:\n    pass",
        "import threading; t = threading.Thread(target=LOOP.run_until_complete, "
        "args=(_leave(),)); t.start(); t.join()",
    ),
    "spawn": (
        "def _get(url):\n    import urllib.request; urllib.request.urlopen(url)",
        "import multiprocessing as m; p = m.get_context('spawn').Process("
        "target=_get, args=(REAL,)); p.start(); p.join()",
    ),
    "a late thread": (
        "def _later():\n    import time, urllib.request\n"
        "    for _ in range(100):\n        time.sleep(0.1)\n"
        "        try: urllib.request.urlopen(REAL)\n"
        "        except Exception: pass",
        "import threading; threading.Thread(target=_later).start()",
    ),
}


def _repository(root: Path, at_import: str, in_hook: str) -> None:
    build(root)
    init = root / "democonn" / "__init__.py"
    text = init.read_text(encoding="utf-8")
    added = _HOOK.format(at_import=at_import, in_hook=f"        {in_hook}")
    init.write_text(text + added, encoding="utf-8")


def _on_path(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    earlier = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join(filter(None, (str(root), earlier)))
    )


@pytest.mark.parametrize("escape", _ESCAPES)
def test_no_way_out_leads_to_the_backend(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, escape: str
) -> None:
    if "uvloop" in "".join(_ESCAPES[escape]):
        pytest.importorskip("uvloop")
    _on_path(monkeypatch, pytester.path)
    with ScriptedHttpServer(ScriptedResponse(body=b"{}")) as backend:
        at_import, in_hook = _ESCAPES[escape]
        _repository(pytester.path, f"REAL = {backend.base_url!r}\n{at_import}", in_hook)
        result = pytester.runpytest_subprocess("-q", "-p", "no:cacheprovider")
        time.sleep(1)
        assert backend.requests == []
    # The checks did run: the connector hides each refusal and is otherwise in order.
    result.assert_outcomes(passed=len(CHECKS))


def test_the_connector_sees_no_setting_and_no_file_of_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = tmp_path / "seen.json"
    names = ("DEMO_URL", "DEMO_TOKEN", "KUBECONFIG", "SSH_AUTH_SOCK", "HOME", "OTHER")
    for name in names:
        monkeypatch.setenv(name, f"/real/{name}")
    root = tmp_path / "dist"
    _repository(
        root,
        "import json, os, pathlib\n"
        "URL, TOKEN = os.environ.get('DEMO_URL'), os.environ.get('DEMO_TOKEN')\n"
        "KUBE = os.environ.get('KUBECONFIG')",
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps("
        "[dict(os.environ), str(pathlib.Path.home()), os.getcwd()]))",
    )
    monkeypatch.syspath_prepend(str(root))
    run_check("startup", "democonn")
    environment, home, folder = json.loads(seen.read_text(encoding="utf-8"))
    assert not [n for n, v in environment.items() if v.startswith("/real/")]
    assert environment["DEMO_URL"] == f"http://{NOWHERE}"
    assert environment["DEMO_TOKEN"].startswith(DUMMY_PREFIX)
    assert "OTHER" not in environment and "SSH_AUTH_SOCK" not in environment
    assert not Path(environment["KUBECONFIG"]).exists()
    assert not Path(environment["KRB5CCNAME"]).exists()
    assert home == folder and not Path(home).exists(), "the home ends with the run"
    assert "democonn" not in sys.modules, "the caller never imports the connector"


def test_a_program_apart_gets_its_order_and_says_how_it_ended(tmp_path: Path) -> None:
    program = (
        "import json, os, sys; run = json.loads(sys.stdin.readline());"
        "print(run['word'], sorted(os.environ), run['path'] != []); sys.exit(3)"
    )
    ended, said = run_apart(program, {"word": "here"}, {"ONLY": "this"}, tmp_path)
    assert ended == "the run ended with status 3"
    assert said.split("\n")[0].startswith("here ['") and "'ONLY'" in said
    assert "'HOME'" not in said and "True" in said
    assert (package_folder("scion_sdk") / "testing").is_dir()


def test_a_run_that_ends_early_or_a_connector_that_does_not_load_has_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _repository(tmp_path, "import os", "os._exit(0)")
    monkeypatch.syspath_prepend(str(tmp_path))
    found = run_checks("democonn", ("fleet_name", "startup", "kg_ingest"))
    assert found["fleet_name"] == ""
    assert "did not finish" in found["startup"]
    assert "did not finish" in found["kg_ingest"]
    _repository(
        tmp_path, "import socket; socket.create_connection(('192.0.2.1', 9))", "pass"
    )
    with pytest.raises(ConformanceFailure, match=r"reaches no backend.*192\.0\.2\.1"):
        run_check("startup", "democonn")
    with pytest.raises(ConformanceFailure, match="no package"):
        run_check("startup", "no_such_package_here")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DEMO_BASE_URL", f"http://{NOWHERE}"),
        ("DB_HOST", NOWHERE),
        ("DEMO_WHATEVER", NOWHERE),
        ("DEMO_TIMEOUT", None),
        ("ENABLE_DEMO", None),
        ("DEMO_ALLOW_WRITES", None),
        ("DEMO_ITEMSTOOL", None),
        ("DEMO_POLL_S", None),
        ("DEMO_ROWS", None),
        ("MAX_HOSTS", None),
        ("DEMO_BYPASS_PROXY_URL", f"http://{NOWHERE}"),
        ("VERIFY_ENDPOINT", f"http://{NOWHERE}"),
        ("DEMO_KEEP_DAYS", None),
        ("DEMO_API_BASE", f"http://{NOWHERE}"),
        ("DEMO_TOKEN_REF", None),
    ],
)
def test_a_value_follows_the_name_of_the_setting(
    tmp_path: Path, name: str, value: str | None
) -> None:
    assert setting_value(name, tmp_path) == value


def test_each_secret_gets_a_dummy_of_its_own(tmp_path: Path) -> None:
    first, second = (setting_value("DEMO_API_KEY", tmp_path) for _ in range(2))
    assert first and second and first != second
    assert first.startswith(DUMMY_PREFIX) and second.startswith(DUMMY_PREFIX)


def test_a_test_value_never_replaces_what_the_run_needs(tmp_path: Path) -> None:
    package = tmp_path / "democonn"
    package.mkdir()
    (package / "__init__.py").write_text(
        "import os\nos.getenv('HOME'); os.getenv('PATH'); os.getenv('ARBORA_CONFIG_DIR')\n"
    )
    found = clean_environment(package, tmp_path / "home")
    assert found["HOME"] == str(tmp_path / "home")
    assert Path(found["PATH"], Path(sys.executable).name).exists()
    assert Path(found["ARBORA_CONFIG_DIR"]).is_dir()
