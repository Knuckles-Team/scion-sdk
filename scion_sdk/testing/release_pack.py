"""Build the pack of a connector the way its release does: apart, and with nothing real.

The connector runs in a process of its own without network, credentials or a home
(SCION-CONNECTOR-CONTROL-R980), and its server is read as a host reads it. The pack holds
the whole surface: a tool that is served only with a setting is in it, and the document
names that setting (SCION-CONNECTOR-CONTROL-R650.1.6).
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from typing import Any

from scion_sdk.artifacts.delivered_pack import (
    DeliveredPack,
    pack_document,
    read_pack_document,
)
from scion_sdk.environment_census import census
from scion_sdk.ontology.retired_addresses import retired_in_pack
from scion_sdk.ports.sink import CapturedConnectorPack
from scion_sdk.testing._conformance_static import ConformanceFailure
from scion_sdk.testing.agent_coverage import coverage_faults
from scion_sdk.testing.conformance_run import package_folder, run_apart
from scion_sdk.testing.no_backend import no_backend
from scion_sdk.testing.resource_addresses import address_faults
from scion_sdk.testing.test_values import clean_environment, setting_value

__all__ = [
    "PackBuildError",
    "build_release_pack",
    "made_with",
    "require_agent_coverage",
    "require_current_addresses",
    "require_no_secret_answers",
    "require_safe_addresses",
    "whole_pack",
]

_START = (
    "import json,sys; run=json.loads(sys.stdin.readline()); sys.path[:]=run['path'];"
    "from scion_sdk.testing.release_pack import child; child(run)"
)
#: How many servers start side by side.
_AT_ONCE = 8
#: A setting that may add tools when it is on; without a value the default counts.
_SWITCH = re.compile(r"(^|_)(ALLOW|ENABLED?|WRITES?)(_|$)|TOOLS?$")


#: What decides how a pack is built.
_MAKERS = ("fastmcp", "medulla", "scion-sdk")


def made_with() -> dict[str, str]:
    """The versions that build a pack here."""
    return {name: version(name) for name in _MAKERS}


class PackBuildError(RuntimeError):
    """The connector gave no pack; the text says why."""


def build_release_pack(package: str) -> bytes:
    """The document of the pack of the installed connector ``package``.

    Raises:
        PackBuildError: the server did not start, serves an entry that no pack takes,
            names an address that the ontology has retired, holds a credential or a
            path of the host in an address, serves something that none of its
            agents has, or shows a secret in the answer of a tool that does not ask.
    """
    whole, chosen, given = _whole(package)
    require_current_addresses(whole.pack)
    require_safe_addresses(whole.pack)
    require_agent_coverage(whole.pack)
    require_no_secret_answers(package, chosen)
    conditions = _conditions(package, whole, chosen, given)
    return pack_document(DeliveredPack(whole.pack, conditions, made_with()))


def whole_pack(package: str) -> bytes:
    """The document of the same pack before a release judges it.

    Raises:
        PackBuildError: the server did not start, or serves an entry that no pack takes.
    """
    return pack_document(_whole(package)[0])


def _whole(package: str) -> tuple[DeliveredPack, dict[str, str], list[str]]:
    """The pack with every tool, the switches that it took and the settings given."""
    names = sorted(
        {r.name for r in census(package_folder(package)) if r.kind == "read" and r.name}
    )
    base = _built(package, {})
    if isinstance(base, str):
        raise PackBuildError(base)
    with tempfile.TemporaryDirectory() as folder:
        given = [n for n in names if setting_value(n, Path(folder)) is not None]
    switches = [n for n in names if n not in given and _SWITCH.search(n)]
    adds = _tried(package, switches, lambda name: {name: "true"})
    chosen = {
        name: "true"
        for name, pack in adds.items()
        if not isinstance(pack, str) and _tools(pack) > _tools(base)
    }
    whole = _built(package, chosen) if chosen else base
    if isinstance(whole, str):
        raise PackBuildError(whole)
    return whole, chosen, given


def require_current_addresses(pack: CapturedConnectorPack) -> None:
    """No pack is released with an address that the ontology has retired (R939.1)."""
    if found := [str(use) for use in retired_in_pack(pack)]:
        more = f"\nand {len(found) - 20} more" if len(found) > 20 else ""
        raise PackBuildError("RETIRED_ADDRESS: " + "\n".join(found[:20]) + more)


def require_safe_addresses(pack: CapturedConnectorPack) -> None:
    """No pack is released with a credential or a host path in an address (R074.10)."""
    if found := address_faults(str(entry.uri) for entry in pack.archive.entries):
        raise PackBuildError("RESOURCE_ADDRESS_UNSAFE:\n" + "\n".join(found))


def require_no_secret_answers(package: str, settings: Mapping[str, str]) -> None:
    """No pack is released whose tools show a secret unasked (R960.26).

    The connector is read in a process of its own, with each switch on that adds a tool.
    """
    with tempfile.TemporaryDirectory(
        prefix="release-answers-", ignore_cleanup_errors=True
    ) as folder:
        home, result = Path(folder), Path(folder) / "findings"
        environment = {
            **clean_environment(package_folder(package), home),
            **settings,
        }
        order = {"package": package, "result": str(result), "answers": True}
        ended, said = run_apart(_START, order, environment, home)
        if not result.is_file():
            raise PackBuildError(f"SECRET_ANSWERS_UNREAD: {ended}\n{said}")
        if found := result.read_text("utf-8"):
            raise PackBuildError(found)


def require_agent_coverage(pack: CapturedConnectorPack) -> None:
    """No pack is released with a tool, skill or resource that no agent has (R961.2)."""
    if found := coverage_faults(pack):
        raise PackBuildError(f"AGENT_COVERAGE:\n{found}")


async def whole_pack_here(package: str) -> CapturedConnectorPack:
    """The pack of ``package`` with each switch on that adds a tool, in this process.

    The conformance run asks for it, whose process may start no other.
    """
    names = {r.name for r in census(package_folder(package)) if r.kind == "read"}
    best = read_pack_document(await _served(package))
    for name in sorted(n for n in names if n and _SWITCH.search(n)):
        before = os.environ.get(name)
        os.environ[name] = "true"
        try:
            more = read_pack_document(await _served(package))
        except Exception:  # a switch without its settings starts no server
            more = best
        if _tools(more) > _tools(best):
            best = more
        elif before is None:
            del os.environ[name]
        else:
            os.environ[name] = before
    return best.pack


def _tools(delivered: DeliveredPack) -> set[str]:
    entries = delivered.pack.archive.entries
    return {str(entry.name) for entry in entries if str(entry.kind.value) == "tool"}


def _conditions(
    package: str,
    whole: DeliveredPack,
    chosen: Mapping[str, str],
    given: Iterable[str],
) -> dict[str, list[str]]:
    """The settings without which a tool is missing: each is left out once."""
    names = [*chosen, *given]
    bare = _built(package, dict.fromkeys(names)) if names else whole
    if not isinstance(bare, str) and _tools(bare) == _tools(whole):
        return {}
    found: dict[str, list[str]] = {}
    without = _tried(package, names, lambda name: {**chosen, name: None})
    for name, pack in without.items():
        # A server that does not start without it needs the setting as a whole.
        missing = set() if isinstance(pack, str) else _tools(whole) - _tools(pack)
        for tool in missing:
            found.setdefault(tool, []).append(name)
    return found


def _tried(
    package: str,
    names: Iterable[str],
    settings: Callable[[str], Mapping[str, str | None]],
) -> dict[str, DeliveredPack | str]:
    names = list(names)
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        packs = pool.map(lambda name: _built(package, settings(name)), names)
        return dict(zip(names, packs, strict=True))


def _built(package: str, settings: Mapping[str, str | None]) -> DeliveredPack | str:
    """The pack under these settings, ``None`` for one left out; or why there is none."""
    with tempfile.TemporaryDirectory(
        prefix="release-pack-", ignore_cleanup_errors=True
    ) as folder:
        home, result = Path(folder), Path(folder) / "pack"
        values: dict[str, str | None] = dict(
            clean_environment(package_folder(package), home)
        )
        values |= settings
        environment = {name: v for name, v in values.items() if v is not None}
        order = {"package": package, "result": str(result)}
        ended, said = run_apart(_START, order, environment, home)
        if not result.is_file():
            return f"{package} gave no pack: {ended}\n{said}"
        return read_pack_document(result.read_bytes())


def child(run: dict[str, Any]) -> None:
    """The program of the child: the guard first, the connector after it."""
    with no_backend():
        if run.get("answers"):
            document = _secret_answers(run["package"]).encode()
        else:
            document = asyncio.run(_served(run["package"]))
    target = Path(run["result"])
    target.with_suffix(".part").write_bytes(document)
    target.with_suffix(".part").replace(target)
    # A thread that the connector left behind does not hold the run up.
    os._exit(0)


def _secret_answers(package: str) -> str:
    """What the release check of secret answers finds; empty when it passes."""
    from scion_sdk.connector import resolve_connector
    from scion_sdk.testing.conformance import check_secret_answers

    try:
        check_secret_answers(resolve_connector(package))
    except ConformanceFailure as failure:
        return str(failure)
    return ""


async def _served(package: str) -> bytes:
    from scion_sdk.artifacts.served_pack import build_served_pack
    from scion_sdk.connector import build_server, resolve_connector
    from scion_sdk.ports.session import TransportEndpoint
    from scion_sdk.transports.mcp import McpTransport

    _, server = build_server(package, command_args=[])
    async with McpTransport().session(TransportEndpoint(in_process=server)) as session:
        name = resolve_connector(package).name
        return pack_document(
            DeliveredPack(await build_served_pack(session, connector=name))
        )
