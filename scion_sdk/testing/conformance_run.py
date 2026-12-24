"""Run the conformance checks of one connector in a process of their own.

The one way in which a check runs (SCION-CONNECTOR-CONTROL-R980). The process that
asks never imports the connector for it. The child starts with
:func:`~scion_sdk.testing.test_values.clean_environment` and an empty home, switches
the guard on before it imports the connector, and writes one line of JSON for each
check. At the end its whole process group is ended, so no thread and no process of the
connector outlives the run. A check without a line has failed.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import signal
import subprocess  # nosec B404 - starts this interpreter with a fixed program
import sys
import tempfile
import traceback
from collections.abc import Collection
from pathlib import Path
from typing import Any

from scion_sdk.testing._conformance_static import ConformanceFailure
from scion_sdk.testing.no_backend import no_backend
from scion_sdk.testing.test_values import clean_environment

__all__ = ["package_folder", "run_apart", "run_check", "run_checks"]

_SECONDS = 300.0
_START = (
    "import json,sys; run=json.loads(sys.stdin.readline()); sys.path[:]=run['path'];"
    "from scion_sdk.testing.conformance_run import child; child(run)"
)


def run_check(name: str, package: str) -> None:
    """Run one check of the connector ``package``.

    Raises:
        ConformanceFailure: the check failed or did not finish; the text says why.
    """
    failure = run_checks(package, (name,))[name]
    if failure:
        raise ConformanceFailure(failure)


def run_checks(package: str, names: Collection[str]) -> dict[str, str]:
    """What each named check found: an empty text when it passed."""
    with tempfile.TemporaryDirectory(
        prefix="conformance-", ignore_cleanup_errors=True
    ) as folder:
        home = Path(folder)
        results = home / "results"
        order = {"package": package, "names": list(names), "results": str(results)}
        environment = clean_environment(package_folder(package), home)
        ended, tail = run_apart(_START, order, environment, home)
        found: dict[str, str] = {}
        if results.is_file():
            for line in results.read_text(encoding="utf-8").splitlines():
                name, failure = json.loads(line)
                found[name] = failure
    missing = f"the check did not finish: {ended}\n{tail}"
    return {name: found.get(name, missing) for name in names}


def run_apart(
    program: str, order: dict[str, Any], environment: dict[str, str], home: Path
) -> tuple[str, str]:
    """Run ``program`` in a process of its own; how it ended, and the end of its output.

    It reads ``order`` as one line of JSON, with the import path of this process as
    ``path``. Everything that it started ends with it.
    """
    # The tests of a repository put folders on the path; a relative one means theirs.
    order = {**order, "path": [os.path.abspath(each) for each in sys.path]}
    said = home / "said"
    with said.open("wb") as output:
        process = subprocess.Popen(  # nosec B603 - a program of the SDK
            [sys.executable, "-I", "-B", "-c", program],
            stdin=subprocess.PIPE,
            stdout=output,
            stderr=subprocess.STDOUT,
            env=environment,
            cwd=home,
            start_new_session=True,
        )
        try:
            process.communicate(json.dumps(order).encode() + b"\n", _SECONDS)
            ended = f"the run ended with status {process.returncode}"
        except subprocess.TimeoutExpired:
            ended = f"the run took more than {_SECONDS:.0f} seconds"
        finally:
            _end(process)
    return ended, said.read_text(encoding="utf-8", errors="replace")[-4000:]


def package_folder(package: str) -> Path:
    """The folder of ``package``, which is found and not imported."""
    spec = importlib.util.find_spec(package)
    for place in (spec.submodule_search_locations or ()) if spec else ():
        return Path(place)
    raise ConformanceFailure(f"there is no package {package}")


def _end(process: subprocess.Popen[bytes]) -> None:
    """End the child and everything that it started."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (AttributeError, ProcessLookupError, PermissionError):
        process.kill()
    process.wait()


def child(run: dict[str, Any]) -> None:
    """The program of the child: the guard first, the connector after it."""
    with (
        open(run["results"], "a", encoding="utf-8", buffering=1) as results,
        no_backend() as refused_at_import,
    ):
        from scion_sdk.connector import resolve_connector
        from scion_sdk.testing.conformance import CHECKS

        # The approval verifier refuses to exist outside of tests.
        importlib.import_module("pytest")
        checks = {check.name: check for check in CHECKS}
        try:
            resolved = resolve_connector(run["package"])
        except BaseException:
            said = _said(refused_at_import)
            for name in run["names"]:
                results.write(json.dumps([name, said]) + "\n")
            return
        for name in run["names"]:
            failure = ""
            with no_backend() as refused:
                try:
                    checks[name].run(resolved)
                except BaseException:
                    failure = _said(refused_at_import + refused)
            results.write(json.dumps([name, failure]) + "\n")
    sys.stdout.flush()
    # A thread that the connector left behind does not hold the run up.
    os._exit(0)


def _said(refused: list[str]) -> str:
    """The failure at hand, and what the guard refused before it."""
    text = traceback.format_exc()
    if refused:
        text += f"refused while the check ran: {'; '.join(refused)}\n"
    return text
